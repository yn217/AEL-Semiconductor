import unittest
from types import SimpleNamespace

from sael.verification.pattern_detection_evidence import (
    evaluate_detection, pattern_set_digest, registered_plan_quality)
from pattern_reduction_run import evaluate


def mutation(kind="rtl"):
    def pair(ids, suffix):
        common = dict(scopeDigest="scope", snapshotId="S", profileId="P", conditionDigest="conditions",
                      patternSetDigest=pattern_set_digest(ids))
        return dict(control=dict(common, runRef="control-" + suffix, artifactDigest="base", status="PASS"),
                    mutant=dict(common, runRef="mutant-" + suffix, artifactDigest="mut", status="FAIL",
                                compiled=True, failedCheckers=["full"]))
    return dict(id="M", mutationKind=kind, scopeDigest="scope", snapshotId="S", profileId="P", baselineDigest="base",
                mutatedArtifactDigest="mut", locationRef="line", expectedDetectionRefs=["full"],
                authorId="author", review=dict(decision="approved", validity="valid",
                                               reviewerId="reviewer", reviewRef="review"),
                before=pair(["A", "B"], "before"), after=pair(["A"], "after"))


def detection(cases):
    return evaluate_detection(cases, scope_digest="scope", snapshot_id="S", profile_id="P",
                              before_ids=["A", "B"], after_ids=["A"])


class DetectionTest(unittest.TestCase):
    def test_scoped_control_and_regression(self):
        case = mutation()
        self.assertEqual(detection([case])["scores"]["rtl"]["after"]["score"], 1)
        case["after"]["mutant"]["failedCheckers"] = ["other"]
        result = detection([case])
        self.assertEqual(result["regressions"], ["M"])
        self.assertFalse(result["complete"])
        case["after"]["control"]["status"] = "FAIL"
        self.assertIsNone(detection([case])["scores"]["rtl"]["after"]["score"])

    def test_identity_review_and_compile_are_required(self):
        for change in ("scope", "conditions", "compile", "review", "pattern"):
            case = mutation()
            if change == "scope":
                case["scopeDigest"] = "other"
            elif change == "conditions":
                case["after"]["mutant"]["conditionDigest"] = "different"
            elif change == "compile":
                case["after"]["mutant"]["compiled"] = False
            elif change == "review":
                case["review"]["reviewerId"] = "author"
            else:
                case["after"]["control"]["patternSetDigest"] = "wrong"
            with self.subTest(change=change):
                self.assertFalse(detection([case])["complete"])
        self.assertFalse(detection([mutation(), mutation()])["complete"])

    def test_equivalence_and_kinds_are_separate(self):
        eq = mutation("spec")
        eq["id"] = "EQ"
        eq["review"]["validity"] = "equivalent"
        result = detection([mutation(), eq])
        self.assertTrue(result["complete"])
        self.assertEqual(result["scores"]["spec"]["denominator"], 0)
        self.assertIsNone(result["scores"]["spec"]["after"]["score"])

    def test_reduction_run_uses_bound_evidence(self):
        guard = dict(profileId="P", signatureVersion="1", resetAssumption="r", transactionId="t",
                     resourceCoordinate="q", terminationCondition="end", cost=1, costUnit="seconds",
                     covers=[dict(key="O", basis="exact", sourceRefs=["A1"])])
        case = mutation()
        case["after"]["mutant"]["failedCheckers"] = ["other"]
        job = dict(runId="run", scopeDigest="scope", snapshotId="S", profileId="P",
                   universe=["O"], patterns=[dict(guard, id="A"), dict(guard, id="B")],
                   mutation=dict(cases=[case]))
        result = evaluate(job)
        self.assertEqual(result["detectionEvidence"]["regressions"], ["M"])
        self.assertFalse(result["approvable"])

    def test_registered_links_are_planned_only(self):
        req = dict(id="R", verificationScope="leaf", applicability=dict(profiles=["P"]),
                   acceptance=[dict(id="AC")], sourceAnchors=["A", "missing"])
        ob = dict(id="O", requirementId="R", acceptanceId="AC", profileId="P",
                  viewpointVersion=1, applicability="applicable")
        pat = dict(id="PT", lifecycle="approved", profiles=["P"], stimulus=[dict(id="S")],
                   expected=[dict(stimulusRef="S", timing="post", expected="hold",
                                  observables=["full"], obligationRefs=["O"])])
        model = SimpleNamespace(profile="P", snapshot_id="S", records={"R": req, "A": dict(kind="Anchor")},
                                reviews={"PT": dict(decision="approved")},
                                by_kind={"Requirement": [req], "Anchor": [dict(id="A")], "VerificationObligation": [ob],
                                         "VerificationPattern": [pat]})
        result = registered_plan_quality(model)
        self.assertEqual(result["obligationMappingRate"], 1)
        self.assertEqual(result["evidenceResolutionRate"], 0.5)
        self.assertIsNone(result["mutationScore"])
        model.reviews.clear()
        self.assertEqual(registered_plan_quality(model)["obligationMappingRate"], 0)
