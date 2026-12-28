"""#531: docs/88 v0.33 mutation / quality rules in pattern_reduction."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import pattern_reduction as pr

CASE = dict(id="M1", mutationKind="rtl", baselineDigest="d0", mutatedArtifactDigest="d1",
            expectedDetectionRefs=["chk_full"])
PASS = dict(status="PASS")


def mut():
    return dict(status="FAIL", failedCheckers=["chk_full"])


class T(unittest.TestCase):
    def test_killed(self):
        self.assertEqual(pr.classify_mutation(CASE, PASS, mut())["state"], "killed")

    def test_wrong_checker_survives(self):
        r = pr.classify_mutation(CASE, PASS, dict(status="FAIL", failedCheckers=["other"]))
        self.assertEqual(r["state"], "survived")

    def test_compile_error_invalid(self):
        self.assertEqual(pr.classify_mutation(CASE, PASS, dict(status="compile_error"))["state"], "invalid")

    def test_baseline_fail_invalid(self):
        self.assertEqual(pr.classify_mutation(CASE, dict(status="FAIL"), mut())["state"], "invalid")

    def test_timeout_not_run_survive_equiv(self):
        self.assertEqual(pr.classify_mutation(CASE, PASS, dict(status="timeout"))["state"], "timeout")
        self.assertEqual(pr.classify_mutation(CASE, PASS, None)["state"], "not_run")
        self.assertEqual(pr.classify_mutation(CASE, PASS, PASS)["state"], "survived")
        eq = dict(CASE, equivalentCandidate=True)
        self.assertEqual(pr.classify_mutation(eq, PASS, PASS)["state"], "equivalent_candidate")

    def test_invalid_case(self):
        self.assertEqual(pr.classify_mutation(dict(CASE, mutationKind="x"), PASS, mut())["state"], "invalid")

    def test_score(self):
        rs = [dict(id="a", state="killed"), dict(id="b", state="survived"), dict(id="c", state="killed")]
        s = pr.mutation_score(rs)
        self.assertAlmostEqual(s["score"], 2 / 3)
        self.assertTrue(s["complete"])

    def test_score_null_and_unjudged(self):
        self.assertIsNone(pr.mutation_score([])["score"])
        s = pr.mutation_score([dict(id="a", state="killed"), dict(id="b", state="equivalent_candidate"),
                               dict(id="c", state="not_run")])
        self.assertFalse(s["complete"])
        self.assertEqual(s["unjudged"], 2)
        s2 = pr.mutation_score([dict(id="a", state="killed"), dict(id="b", state="equivalent_candidate")], ["b"])
        self.assertTrue(s2["complete"])
        self.assertEqual(s2["score"], 1.0)

    def test_quality_metrics_null(self):
        q = pr.quality_metrics({"obligationMappingRate": 0.5})
        self.assertIsNone(q["mutationScore"])
        self.assertIsNone(q["combinedScore"])
        self.assertEqual(q["obligationMappingRate"], 0.5)

    def test_gate(self):
        guard = dict(cost=1, costUnit="seconds", profileId="P", signatureVersion="v1",
                     resetAssumption="reset", transactionId="tx", resourceCoordinate="fifo",
                     terminationCondition="done", covers=[dict(key="o1", basis="exact", sourceRefs=["S1"])])
        patterns = [dict(guard, id="A"), dict(guard, id="B")]
        prop = pr.build_merge_proposal("MP", ["A"], ["B"], patterns, "s")
        self.assertTrue(pr.reduction_gate(prop, {"m": "killed"}, {"m": "killed"})["approvable"])
        self.assertFalse(pr.reduction_gate(prop, {"m": "killed"}, {"m": "survived"})["approvable"])
        self.assertFalse(pr.reduction_gate(prop, {"m": "killed"}, {})["approvable"])
        bad = pr.build_merge_proposal("MP", ["A"], ["B"], [patterns[0], dict(guard, id="B", covers=[])], "s")
        self.assertFalse(pr.reduction_gate(bad, {}, {})["approvable"])


if __name__ == "__main__":
    unittest.main()
