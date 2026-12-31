"""Executable finite semantic controls for the 24 RED review cases.

These exercise the Python implementation using independently specified outcomes.
They do not execute RTL, approve gold, or establish solver completeness.
"""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
import pattern_reduction as pr
from sael.verification.pattern_detection_evidence import evaluate_detection


def pair():
    scope = dict(snapshotId="s", profileId="p", scopeDigest="d", signatureVersion="1",
                 assumptionDigest="a", checkerSemanticsVersion="1")
    check = dict(observable="x", domain="clk", edge="rise", phase="post", type="bit",
                 expected=0, condition="always", obligationId="O", quantifier="all")
    guard = dict(profileId="p", signatureVersion="1", resetAssumption="reset", transactionId="T",
                 resourceCoordinate="fifo", terminationCondition="done", costUnit="ms")
    cover = dict(key="O", basis="exact", sourceRefs=["spec#1"])
    left = dict(guard, id="L", scope=scope, stimulusSet=[0, 1], expectedChecks=[check], cost=2, covers=[cover])
    right = dict(left, id="R", expectedChecks=[dict(check)])
    return left, right, dict(scope, leftRef="L", rightRef="R")


class Semantics(unittest.TestCase):
    def test_cases(self):
        catalog = json.loads((ROOT / "tests/contracts/pattern-reduction-cases.json").read_text(encoding="utf8"))
        self.assertEqual([c["id"] for c in catalog["cases"]], [f"RED-{i:02}" for i in range(1, 25)])
        for number in range(1, 25):
            with self.subTest(case=f"RED-{number:02}"):
                self.check_case(number)

    def check_case(self, n):
        l, r, scope = pair()
        if n in (1, 4, 5, 6):
            if n == 1:
                r["expectedChecks"][0]["expected"] = 1
            elif n == 4:
                r["scope"] = dict(r["scope"], profileId="other")
            elif n == 5:
                r["expectedChecks"][0]["phase"] = "pre"
            else:
                r["stimulusSet"] = [0]
            self.assertNotIn(pr.compare_pattern_signatures(l, r, scope)["classification"],
                             ("equivalence_candidate", "left_included", "right_included"))
        elif n == 2:
            r["expectedChecks"][0]["condition"] = "x != 1"
            self.assertEqual(pr.compare_pattern_signatures(l, r, scope)["classification"], "partial_overlap")
        elif n == 3:
            self.assertEqual(pr.classify_stimulus([("A", "B")], [("B", "A")])["result"], "unknown")
            self.assertEqual(pr.classify_stimulus(["A→B"], ["B→A"])["result"], "disjoint")
        elif n == 7:
            self.assertEqual(pr.classify_stimulus([], [1])["result"], "empty")
        elif n in (8, 9):
            self.assertEqual(pr.classify_stimulus([1], [1], {"status": "timeout"} if n == 8 else [])["result"],
                             "unknown" if n == 8 else "empty")
        elif n == 10:
            r["covers"] = [dict(key="O", basis="approved_equivalence", approved=False)]
            self.assertEqual(pr.valid_covers(r), set())
        elif n == 11:
            self.assertEqual(pr.greedy_reduce(["O", "missing"], [l])["remaining"], ["missing"])
        elif n == 12:
            self.assertEqual(pr.greedy_reduce(["O"], [l, r], ["R"])["selected"], ["R"])
        elif n in (13, 14):
            proposal = pr.build_merge_proposal("M", ["L"], ["R"], [l, r], "d")
            store = {"L": l, "R": r}
            if n == 13:
                result, new = pr.apply_merge_proposal(proposal, dict(store, R=dict(r, cost=3)))
                self.assertFalse(result["applied"])
                self.assertIn("L", new)
            else:
                result, new = pr.apply_merge_proposal(proposal, store)
                self.assertTrue(result["applied"])
                self.assertIn("L", store)
                self.assertNotIn("L", new)
                self.assertEqual(result["aliases"][0]["oldId"], "L")
                self.assertEqual(proposal["executedEvidenceValidity"], "not_carried_over")
        elif n in (15, 16, 17, 18):
            case = dict(id="M", mutationKind="rtl", expectedDetectionRefs=["cp"])
            if n == 18:
                case["equivalentCandidate"] = True
                state = pr.classify_mutation(case, dict(status="PASS"), dict(status="PASS"))
                score = pr.mutation_score({"M": str(state)})
                self.assertEqual(score["unresolved"], ["M"])
                self.assertIsNone(score["score"])
                return
            baseline = dict(status="FAIL" if n == 15 else "PASS")
            mutant = dict(status="PASS" if n == 18 else "FAIL", failedCheckers=["cp"])
            expected = {15: "invalid", 16: "invalid", 17: "killed", 18: "survived"}[n]
            self.assertEqual(pr.classify_mutation(case, baseline, mutant, compiled=n != 16), expected)
        elif n == 19:
            proposal = pr.build_merge_proposal("M", ["L"], ["R"], [l, r], "d")
            self.assertFalse(pr.reduction_gate(proposal, {"M": "killed"}, {"M": "survived"})["approvable"])
        elif n == 20:
            self.assertIsNone(pr.mutation_score({})["score"])
        elif n == 21:
            self.assertIsNone(pr.quality_rates({"falseAlarm": None})["falseAlarmRate"])
        elif n == 22:
            self.assertEqual(pr.MUTATION_KINDS, ("rtl", "spec"))
            for kind in pr.MUTATION_KINDS:
                self.assertEqual(pr.classify_mutation(dict(mutationKind=kind, expectedDetectionRefs=["cp"]),
                                 dict(status="PASS"), dict(status="FAIL", failedCheckers=["cp"])), "killed")
            cases = [dict(id=kind, mutationKind=kind, scopeDigest="d", snapshotId="s", profileId="p")
                     for kind in pr.MUTATION_KINDS]
            report = evaluate_detection(cases, scope_digest="d", snapshot_id="s", profile_id="p",
                                        before_ids=["L"], after_ids=["R"])
            self.assertEqual(set(report["scores"]), {"rtl", "spec"})
        elif n == 23:
            case = dict(id="M", mutationKind="spec", baselineDigest="same", mutatedArtifactDigest="same",
                        scopeDigest="d", snapshotId="s", profileId="p", locationRef="spec#1",
                        expectedDetectionRefs=["cp"])
            result = evaluate_detection([case], scope_digest="d", snapshot_id="s", profile_id="p",
                                        before_ids=["L"], after_ids=["R"])
            self.assertFalse(result["complete"])
            self.assertTrue(any("identity" in reason for reason in result["reasons"]))
        elif n == 24:
            patterns = [dict(id=i, cost=1, covers=list(c)) for i, c in
                        [("A", "1234"), ("B", "125"), ("C", "346")]]
            self.assertEqual(pr.greedy_reduce(list("123456"), patterns)["selected"], ["A", "B", "C"])
            self.assertEqual(set(patterns[1]["covers"] + patterns[2]["covers"]), set("123456"))


if __name__ == "__main__":
    unittest.main()
