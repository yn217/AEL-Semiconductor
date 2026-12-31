import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from pattern_reduction import (classify_stimulus, scope_mismatch, checkpoint_matches, greedy_reduce,
                               build_merge_proposal, detection_regressions,
                               classify_mutation, mutation_score, quality_metrics)


class ReductionTest(unittest.TestCase):
    def test_duplicate_checkpoints_are_not_many_to_one(self):
        from pattern_reduction import compare_pattern_signatures, INPUT_FIELDS
        comparison = {k: 'v' for k in INPUT_FIELDS}
        comparison.update(leftRef='L', rightRef='R')
        checkpoint = dict(observable='x', domain='clk', edge=1, phase='post', type='bit', expected=1,
                          condition='always', obligationId='O', quantifier='all')
        base = dict(scope=comparison, resetAssumption='r', transactionId='t', resourceCoordinate='r',
                    terminationCondition='end', stimulusSet=[1])
        left = dict(base, id='L', expectedChecks=[checkpoint, checkpoint])
        right = dict(base, id='R', expectedChecks=[checkpoint])
        result = compare_pattern_signatures(left, right, comparison)
        self.assertEqual(result['unmatchedLeft'], [1])
        self.assertNotEqual(result['classification'], 'equivalence_candidate')

    def test_reference_vectors(self):
        data = json.loads((ROOT / "tests/contracts/pattern-reduction-vectors.json").read_text(encoding="utf-8"))
        for v in data["vectors"]:
            self.assertEqual(greedy_reduce(v["u"], v["p"], v["m"]), v["expected"])

    def test_stimulus_relations(self):
        def r(a, b, **k):
            return classify_stimulus(a, b, **k)["result"]
        self.assertEqual(r({1, 2}, [2, 1]), "equivalent_candidate")
        self.assertEqual(r({1}, {1, 2}), "left_included_in_right_candidate")
        self.assertEqual(r({1, 2}, {1}), "right_included_in_left_candidate")
        self.assertEqual(r({1, 2}, {2, 3}), "partial_overlap")
        self.assertEqual(r({1}, {2}), "disjoint")
        self.assertEqual(r({1}, {2}, legal={3}), "empty")
        self.assertEqual(r({1}, None), "unknown")
        self.assertEqual(r({1, 5}, {1, 6}, legal={1}), "equivalent_candidate")
        self.assertEqual(r([True], [1]), "disjoint")
        self.assertEqual(r([False, 0], [False]), "right_included_in_left_candidate")
        self.assertEqual(r([{"value": 1}], [1]), "unknown")

    def test_scope_and_checkpoint(self):
        a = dict(snapshotId="s", profileId="p", scopeDigest="d", signatureVersion="1",
                 assumptionDigest="a", checkerSemanticsVersion="1")
        self.assertEqual(scope_mismatch(a, dict(a)), [])
        self.assertEqual(scope_mismatch(a, dict(a, profileId="q")), ["profileId"])
        self.assertIn("scopeDigest", scope_mismatch(a, {k: v for k, v in a.items() if k != "scopeDigest"}))
        c = dict(observable="x", domain="clk", edge="pos", phase="post", type="int",
                 expected="x==0", condition="c", obligationId="O", quantifier="all")
        self.assertEqual(checkpoint_matches(c, dict(c)), "match")
        self.assertEqual(checkpoint_matches(c, dict(c, expected="x!=1")), "mismatch")
        self.assertEqual(checkpoint_matches(c, dict(c, phase="pre")), "mismatch")
        self.assertEqual(checkpoint_matches(c, {"observable": "x"}), "unknown")
        self.assertEqual(checkpoint_matches(dict(c, expected={"value": True}),
                                            dict(c, expected={"value": 1})), "mismatch")

    def test_unapproved_covers_ignored(self):
        pats = [dict(id="A", cost=1, covers=["k1"]),
                dict(id="B", cost=1, covers=[dict(key="k2", basis="approved_equivalence")]),
                dict(id="C", cost=1, covers=[dict(key="k2", basis="approved_equivalence", approved=True, stale=True)]),
                dict(id="D", cost=1, covers=[dict(key="k2", basis="approved_inclusion", approved=True)]),
                dict(id="E", cost=2, covers=[dict(key="k2", basis="approved_inclusion", approved=True,
                                                  executionGuaranteed=True)])]
        self.assertEqual(greedy_reduce(["k1", "k2"], pats), dict(selected=["A", "E"], remaining=[]))
        self.assertEqual(greedy_reduce(["k2"], pats[1:4]), dict(selected=[], remaining=["k2"]))
        with self.assertRaises(ValueError):
            greedy_reduce(["k"], [dict(id="Z", cost=0, covers=["k"])])
        with self.assertRaises(ValueError):
            greedy_reduce(["k"], [], mandatory=["nope"])

    def test_merge_proposal(self):
        def ex(k, **kw):
            return dict(key=k, basis="exact", sourceRefs=["spec#1"], **kw)
        guard = dict(signatureVersion="1", resetAssumption="r", transactionId="t", resourceCoordinate="c",
                     terminationCondition="e", costUnit="case")
        pats = [dict(guard, id="OLD", profileId="p", cost=3, covers=[ex("o1"), ex("o2")]),
                dict(guard, id="NEW", profileId="p", cost=2,
                     covers=[ex("o1"), dict(key="o2", basis="approved_equivalence", sourceRefs=["spec#1"])]),
                dict(guard, id="NEW2", profileId="p", cost=2,
                     covers=[ex("o1"), dict(key="o2", basis="approved_equivalence", approved=True,
                                            sourceRefs=["spec#1"])]),
                dict(guard, id="OTHER", profileId="q", cost=1, covers=[ex("o1"), ex("o2")])]
        m = build_merge_proposal("M1", ["OLD"], ["NEW"], pats, "dg")
        self.assertEqual((m["unmatchedTargets"], m["approvable"]), (["o2"], False))
        m = build_merge_proposal("M2", ["OLD"], ["NEW2"], pats, "dg")
        self.assertEqual((m["unmatchedTargets"], m["approvable"], m["estimatedCostBefore"], m["estimatedCostAfter"]),
                         ([], True, 5, 2))
        m = build_merge_proposal("M3", ["OLD"], ["OTHER"], pats, "dg")
        self.assertFalse(m["approvable"])
        self.assertEqual(build_merge_proposal("M4", ["GONE"], ["NEW"], pats, "dg")["status"], "unknown")

    def test_detection_regression(self):
        self.assertEqual(detection_regressions(dict(m1="killed", m2="killed", m3="survived"),
                                               dict(m1="killed", m2="unknown", m3="killed")), ["m2"])

    def test_mutation_classification(self):
        case = dict(mutationKind="rtl", expectedDetectionRefs=["c1"])
        ok = dict(result="PASS")

        def fail(*c):
            return dict(result="FAIL", failedCheckers=list(c))
        self.assertEqual(classify_mutation(case, ok, fail("c1")), "killed")
        self.assertEqual(classify_mutation(case, ok, fail("c9")), "survived")
        self.assertEqual(classify_mutation(case, ok, fail("c1"), compiled=False), "invalid")
        self.assertEqual(classify_mutation(case, fail("c1"), fail("c1")), "invalid")
        self.assertEqual(classify_mutation(case, ok, None), "not_run")
        self.assertEqual(classify_mutation(case, ok, dict(result="timeout")), "timeout")
        self.assertEqual(classify_mutation(case, ok, ok), "survived")
        self.assertEqual(classify_mutation(case, ok, ok, equivalent_reviewed=True), "equivalent_candidate")
        self.assertEqual(classify_mutation(dict(mutationKind="x"), ok, fail("c1")), "invalid")

    def test_mutation_score(self):
        s = mutation_score(dict(a="killed", b="survived", c="timeout", d="invalid", e="equivalent_candidate"))
        self.assertEqual((s["score"], s["unresolved"], s["complete"]), (0.5, ["c", "e"], False))
        s = mutation_score(dict(a="killed", e="equivalent_candidate"), approved_equivalent=["e"])
        self.assertEqual((s["score"], s["complete"]), (1.0, True))
        self.assertIsNone(mutation_score({})["score"])
        self.assertIsNone(mutation_score(dict(a="not_run"))["score"])

    def test_quality_metrics(self):
        pats = [dict(id="A", covers=["o1", dict(key="o2", basis="unapproved")], cost=2, costUnit="s"),
                dict(id="B", covers=["o3"], cost=3, costUnit="s")]
        m = quality_metrics(["o1", "o2", "o3"], pats)
        self.assertEqual((m["unhandledCount"], m["unhandled"], m["mutationScore"]), (1, ["o2"], None))
        self.assertAlmostEqual(m["obligationCoverage"], 2 / 3)
        self.assertEqual(m["executionCost"], dict(total=5, unit="s"))
        pats[1]["costUnit"] = "cycles"
        self.assertIsNone(quality_metrics(["o1"], pats)["executionCost"])
        self.assertIsNone(quality_metrics([], pats)["obligationCoverage"])


if __name__ == "__main__":
    unittest.main()
