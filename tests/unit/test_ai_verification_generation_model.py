"""docs/81 7.1 target splitting and 7.2 candidate contract tests."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import ai_verification_generation_model as m
from ai_verification_generation import validate_candidate, validate_request
from verification_plan import VIEWPOINT_ORDER


LITERAL = {"kind": "literal", "value": "full=1", "sourceAnchorRefs": ["ANC-1"]}


def ob(oid, **kw):
    base = dict(id=oid, requirementId="REQ-1", acceptanceId="AC-1", viewpoint="FUNC", viewpointVersion=1,
                profileId="P1", applicability="applicable", reviewId=None, reason="x",
                condition="c" + oid, sourceAnchorRefs=["ANC-1"])
    return dict(base, **kw)


class Targets(unittest.TestCase):
    def test_tbd_literal_is_not_generatable(self):
        for value in (None, '', 'TBD', 'unknown'):
            exp = dict(kind='literal', value=value, sourceAnchorRefs=['ANC-1'])
            self.assertEqual(m.classify(ob('OB1'), dict(expectation=exp))[0], 'spec_undecided')
        exp = dict(kind='literal', value=0, sourceAnchorRefs=['ANC-1'])
        self.assertEqual(m.classify(ob('OB1'), dict(expectation=exp))[0], 'generatable')

    def test_join_and_key(self):
        cases = [dict(id="C1", expectations=[dict(id="E1", obligationRefs=["OB1"], expectation=LITERAL),
                                             dict(id="E2", obligationRefs=["OB1"], expectation=None)])]
        r = m.split_targets([ob("OB1")], cases, "P1")
        keys = [t["key"] for t in r["targets"]]
        self.assertEqual(keys, [("OB1", "P1", None, None, 1), ("OB1", "P1", "C1", "E1", 1), ("OB1", "P1", "C1", "E2", 1)])
        self.assertEqual([t["state"] for t in r["targets"]], ["generatable", "generatable", "spec_undecided"])
        self.assertEqual(r["proposals"], [])

    def test_unregistered_case_becomes_proposal(self):
        cases = [dict(id="C9", expectations=[]),
                 dict(id="C8", expectations=[dict(id="E8", obligationRefs=["NOPE"], expectation=LITERAL)])]
        r = m.split_targets([ob("OB1")], cases, "P1")
        self.assertEqual([(p["caseId"], p.get("obligationRef")) for p in r["proposals"]], [("C9", None), ("C8", "NOPE")])
        self.assertEqual(len(r["targets"]), 1)

    def test_states_are_distinguished(self):
        self.assertEqual(m.classify(ob("A", applicability="NA", reviewId="REV-1"))[0], "not_applicable_candidate")
        self.assertEqual(m.classify(ob("A", applicability="NA"))[0], "spec_undecided")
        self.assertEqual(m.classify(ob("A", applicability="undecided"))[0], "spec_undecided")
        self.assertEqual(m.classify(ob("A", sourceAnchorRefs=[]))[0], "insufficient_material")
        self.assertEqual(m.classify(ob("A", viewpoint="ZZZ"))[0], "spec_undecided")

    def test_duplicates_are_merge_candidates_not_removed(self):
        r = m.split_targets([ob("OB1", condition="same"), ob("OB2", condition="same"), ob("OB3")], [], "P1")
        self.assertEqual(r["mergeCandidates"], [["OB1", "OB2"]])
        self.assertEqual(len(r["targets"]), 3)

    def test_profile_and_version_differences(self):
        r = m.split_targets([ob("OB1"), ob("OB2", profileId="P2"), ob("OB3", viewpointVersion=2)], [], "P1")
        self.assertEqual([t["key"][0] for t in r["targets"]], ["OB1", "OB3"])
        self.assertEqual(r["targets"][1]["key"][4], 2)
        other = m.split_targets([ob("OB1"), ob("OB2", profileId="P2")],
                                [dict(id="C", expectations=[dict(id="E", obligationRefs=["OB2"], expectation=LITERAL)])], "P1")
        self.assertEqual([t["key"][0] for t in other["targets"]], ["OB1"])
        self.assertEqual(other["proposals"], [])

    def test_invalid_keys_and_duplicates(self):
        with self.assertRaises(ValueError):
            m.target_key("OB1", "P1", None, "E1")
        with self.assertRaises(ValueError):
            m.target_key("", "P1")
        with self.assertRaises(ValueError):
            m.target_key("OB1", "P1", viewpoint_version=0)
        with self.assertRaises(ValueError):
            m.split_targets([ob("OB1"), ob("OB1")], [], "P1")

    def test_other_profile_or_deprecated_case_is_not_joined(self):
        cases = [dict(id="CP2", profileId="P2", expectations=[dict(id="E1", obligationRefs=["OB1"], expectation=LITERAL)]),
                 dict(id="CD", lifecycle="deprecated", expectations=[dict(id="E2", obligationRefs=["OB1"], expectation=LITERAL)])]
        r = m.split_targets([ob("OB1")], cases, "P1")
        self.assertEqual([t["key"] for t in r["targets"]], [("OB1", "P1", None, None, 1)])
        self.assertEqual(r["proposals"], [])

    def test_expectation_without_obligation_ref_becomes_proposal(self):
        cases = [dict(id="C1", expectations=[dict(id="E1", obligationRefs=[], expectation=LITERAL),
                                             dict(id="E2", obligationRefs=["OB1"], expectation=LITERAL)])]
        r = m.split_targets([ob("OB1")], cases, "P1")
        self.assertEqual(r["proposals"], [dict(caseId="C1", expectationId="E1", task="obligation_proposal")])
        self.assertEqual([t["key"] for t in r["targets"]], [("OB1", "P1", None, None, 1), ("OB1", "P1", "C1", "E2", 1)])

    def test_expectation_kinds_and_evidence(self):
        for kind in ("hold", "dont_care"):
            exp = dict(kind=kind, sourceAnchorRefs=["ANC-1"])
            self.assertEqual(m.classify(ob("A"), dict(expectation=exp)), ("generatable", ""))
        no_anchor = dict(kind="hold", sourceAnchorRefs=[])
        self.assertEqual(m.classify(ob("A"), dict(expectation=no_anchor))[0], "insufficient_material")
        self.assertEqual(m.classify(ob("A"), dict(expectation=dict(kind="guess", sourceAnchorRefs=["ANC-1"])))[0],
                         "spec_undecided")

    def test_missing_viewpoint_version_is_unresolved(self):
        bad = dict(ob("OB1"))
        del bad["viewpointVersion"]
        r = m.split_targets([bad], [], "P1")
        self.assertEqual(r["targets"], [])
        self.assertEqual(r["unresolved"], [dict(obligationId="OB1", code="viewpoint_version_missing")])

    def test_seventeen_viewpoints(self):
        scope = m.condition_viewpoints({"FUNC", "RDC"})
        self.assertEqual(len(scope), 17)
        self.assertEqual(scope["RDC"], "applicable")
        self.assertEqual(scope["CDC"], "not_assessed")
        with self.assertRaises(ValueError):
            m.condition_viewpoints({"CDC/RDC"})

    def test_leaf_chain_checked(self):
        reqs = [dict(id="REQ-1", verificationScope="leaf", acceptance=[dict(id="AC-1")]),
                dict(id="REQ-2", verificationScope="composite", acceptance=[dict(id="AC-1")])]
        obs = [ob("OB1"), ob("OB2", requirementId="REQ-2"), ob("OB3", acceptanceId="AC-9"), ob("OB4", requirementId="REQ-9")]
        cases = [dict(id="C1", expectations=[dict(id="E1", obligationRefs=["OB2"], expectation=LITERAL)]),
                 dict(id="C2", expectations=[dict(id="E2", obligationRefs=["OB1"], expectation=LITERAL)])]
        r = m.split_leaf_targets(reqs, obs, cases, "P1")
        self.assertEqual([t["key"] for t in r["targets"]], [("OB1", "P1", None, None, 1), ("OB1", "P1", "C2", "E2", 1)])
        self.assertEqual([(u["obligationId"], u["code"]) for u in r["unresolved"]],
                         [("OB2", "requirement_not_leaf"), ("OB3", "acceptance_missing"), ("OB4", "requirement_missing")])
        self.assertEqual(r["proposals"], [])
        self.assertEqual(r["targets"][0]["conditionScope"]["FUNC"], "applicable")
        self.assertEqual(r["targets"][0]["conditionScope"]["BND"], "not_assessed")
        with self.assertRaises(ValueError):
            m.split_leaf_targets(reqs + reqs[:1], obs, [], "P1")

    def test_loader_entry(self):
        from types import SimpleNamespace
        import model_loader
        model = SimpleNamespace(profile="P1", by_kind={
            "Requirement": [dict(id="REQ-1", verificationScope="leaf", acceptance=[dict(id="AC-1")])],
            "VerificationObligation": [ob("OB1"), ob("OB2", lifecycle="deprecated")]})
        r = model_loader.load_generation_targets(model)
        self.assertEqual([t["key"][0] for t in r["targets"]], ["OB1"])

    def test_product_path_joins_canonical_cases(self):
        from types import SimpleNamespace
        import model_loader
        from ai_generation_view import page
        req = dict(id="REQ-1", kind="Requirement", statement="s", verificationScope="leaf",
                   acceptance=[dict(id="AC-1")], sourceAnchors=["ANC-1"])
        cases = [dict(id="C1", profileId="P1", expectations=[dict(id="E1", obligationRefs=["OB1"], expectation=LITERAL)])]

        def model(records):
            return SimpleNamespace(profile="P1", records=records, resolved={"ANC-1"}, by_kind={
                "Requirement": [req], "VerificationObligation": [ob("OB1")], "InteractionCase": cases})
        linked = {"REQ-1": req, "ANC-1": dict(kind="Anchor", artifact="SPEC-1"), "SPEC-1": dict(kind="Artifact", artifactKind="spec")}
        keys = [("OB1", "P1", None, None, 1), ("OB1", "P1", "C1", "E1", 1)]
        r = model_loader.load_generation_targets(model(linked))
        self.assertEqual([t["key"] for t in r["targets"]], keys)
        self.assertEqual({t["state"] for t in r["targets"]}, {"generatable"})
        view = page(model(linked), "REQ-1")
        self.assertEqual([t["targetKey"]["caseId"] for t in view["targets"]], [None, "C1"])
        unanchored = model_loader.load_generation_targets(model({"REQ-1": req}))
        self.assertEqual({t["state"] for t in unanchored["targets"]}, {"insufficient_material"})
        rtl_only = {"REQ-1": req, "ANC-1": dict(kind="Anchor", artifact="RTL-1"), "RTL-1": dict(kind="Artifact", artifactKind="rtl")}
        rtl = model_loader.load_generation_targets(model(rtl_only))
        self.assertEqual({t["state"] for t in rtl["targets"]}, {"insufficient_material"})

    def test_schema_enums_match(self):
        schema = json.loads((ROOT / "contracts/schemas/ai-verification-generation-candidate.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(tuple(schema["properties"]["viewpoint"]["enum"]), VIEWPOINT_ORDER)
        self.assertEqual(tuple(schema["properties"]["state"]["enum"]), m.STATES)


REQUEST = {
    "targetKey": {"obligationId": "OBL-1", "profileId": "default-32x8", "caseId": "CASE-1",
                  "expectationId": "EXP-1", "viewpointVersion": "v1"},
    "requirementRefs": ["REQ-1"], "obligationRefs": ["OBL-1"], "caseRef": "CASE-1",
    "expectationRefs": ["EXP-1"], "approvedSpecAnchors": ["ANC-1"], "contextManifestRef": "CTX-1",
    "existingPatternRefs": [], "methodCandidates": ["simulation"],
}
CANDIDATE = {
    "title": "full write rejected", "kind": "VerificationPattern", "requirements": ["REQ-1"],
    "viewpoints": ["BND"], "profiles": ["default-32x8"], "method": "simulation",
    "preconditions": [{"id": "PRE-1", "text": "FIFO full"}],
    "stimulus": [{"id": "STM-1", "event": "wr_en", "repeat": 1, "action": "write while full"}],
    "expected": [{"id": "CHK-1", "stimulusRef": "STM-1", "timing": "same cycle", "expected": "count unchanged",
                  "observables": ["count"], "obligationRefs": ["OBL-1"]}],
    "observables": ["count"], "obligationRefs": ["OBL-1"], "limitations": [],
    "sourceAnchorRefs": ["ANC-1"], "expectedOrigin": "approved_spec",
    "detectionRationale": "detects overflow that increments count",
}


def mutated(base, **changes):
    value = copy.deepcopy(base)
    for key, new in changes.items():
        if new is None:
            value.pop(key, None)
        else:
            value[key] = new
    return value


class GenerationModelTests(unittest.TestCase):
    def test_queued_candidate_uses_canonical_shape(self):
        from ai_verification_generation import target_key, validate_structured_candidate
        key = target_key("OBL-1", "default-32x8", "v1")
        self.assertEqual(validate_structured_candidate(CANDIDATE, key, {"ANC-1"}), [])
        self.assertTrue(validate_structured_candidate(mutated(CANDIDATE, stimulus=["write"]), key, {"ANC-1"}))
        bad = mutated(CANDIDATE, expected=[dict(CANDIDATE["expected"][0], stimulusRef="STM-9")])
        self.assertTrue(validate_structured_candidate(bad, key, {"ANC-1"}))
        self.assertTrue(validate_structured_candidate(CANDIDATE, key, {"RTL-1"}))

    def status(self, candidate, request=REQUEST):
        return validate_candidate(candidate, request)

    def test_valid_request_and_candidate(self):
        self.assertEqual(validate_request(REQUEST), [])
        self.assertEqual(self.status(CANDIDATE), {"problems": [], "status": "candidate"})

    def test_request_without_case_is_valid(self):
        key = {k: v for k, v in REQUEST["targetKey"].items() if k not in ("caseId", "expectationId")}
        self.assertEqual(validate_request(mutated(REQUEST, targetKey=key, caseRef=None, expectationRefs=[])), [])
        self.assertTrue(validate_request(mutated(REQUEST, targetKey=key, caseRef=None)))
        key["expectationId"] = "EXP-1"
        self.assertTrue(validate_request(mutated(REQUEST, targetKey=key, caseRef=None, expectationRefs=[])))

    def test_request_rejections(self):
        for name in ("requirementRefs", "contextManifestRef", "methodCandidates", "approvedSpecAnchors"):
            self.assertTrue(validate_request(mutated(REQUEST, **{name: None})), name)
        self.assertTrue(validate_request(mutated(REQUEST, methodCandidates=[])))
        self.assertTrue(validate_request(mutated(REQUEST, extra=1)))
        self.assertTrue(validate_request(mutated(REQUEST, caseRef="CASE-2")))
        self.assertTrue(validate_request(mutated(REQUEST, obligationRefs=["OBL-2"])))
        self.assertTrue(validate_request(mutated(REQUEST, expectationRefs=[])))

    def test_required_pattern_fields(self):
        for name in ("preconditions", "stimulus", "expected", "observables", "obligationRefs",
                     "profiles", "method", "limitations", "sourceAnchorRefs", "expectedOrigin",
                     "detectionRationale"):
            self.assertEqual(self.status(mutated(CANDIDATE, **{name: None}))["status"], "rejected", name)

    def test_stimulus_only_pattern_rejected(self):
        self.assertEqual(self.status(mutated(CANDIDATE, expected=[]))["status"], "rejected")

    def test_tbd_is_never_executable(self):
        tbd = mutated(CANDIDATE, expectedOrigin="TBD", expected=[], limitations=["期待値は仕様未決"])
        self.assertEqual(self.status(tbd), {"problems": [], "status": "not_executable"})
        invented = mutated(tbd, expected=CANDIDATE["expected"])
        self.assertEqual(self.status(invented)["status"], "rejected")
        self.assertEqual(self.status(mutated(tbd, limitations=[]))["status"], "rejected")

    def test_origin_and_anchor_rules(self):
        self.assertEqual(self.status(mutated(CANDIDATE, expectedOrigin="rtl"))["status"], "rejected")
        self.assertEqual(self.status(mutated(CANDIDATE, sourceAnchorRefs=[]))["status"], "rejected")
        self.assertEqual(self.status(mutated(CANDIDATE, sourceAnchorRefs=["ANC-9"]))["status"], "rejected")
        derived = mutated(CANDIDATE, expectedOrigin="derived_candidate", sourceAnchorRefs=[])
        self.assertEqual(self.status(derived)["status"], "candidate")

    def test_blank_rationale_rejected(self):
        self.assertEqual(self.status(mutated(CANDIDATE, detectionRationale=""))["status"], "rejected")

    def test_profile_method_and_reference_mismatch(self):
        self.assertEqual(self.status(mutated(CANDIDATE, profiles=["other"]))["status"], "rejected")
        self.assertEqual(self.status(mutated(CANDIDATE, method="formal"))["status"], "rejected")
        self.assertEqual(self.status(mutated(CANDIDATE, obligationRefs=["OBL-2"]))["status"], "rejected")
        bad = copy.deepcopy(CANDIDATE)
        bad["expected"][0]["stimulusRef"] = "STM-9"
        self.assertEqual(self.status(bad)["status"], "rejected")

    def test_invalid_request_rejects_candidate(self):
        self.assertEqual(self.status(CANDIDATE, mutated(REQUEST, caseRef="CASE-2"))["status"], "rejected")


if __name__ == "__main__":
    unittest.main()
