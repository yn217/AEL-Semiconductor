import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pattern_reduction import (classify_stimulus, scope_mismatch, checkpoint_matches, greedy_reduce,
                               build_merge_proposal, detection_regressions)


class ReductionTest(unittest.TestCase):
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
        pats = [dict(id="OLD", profileId="p", cost=3, covers=["o1", "o2"]),
                dict(id="NEW", profileId="p", cost=2, covers=["o1", dict(key="o2", basis="approved_equivalence")]),
                dict(id="NEW2", profileId="p", cost=2,
                     covers=["o1", dict(key="o2", basis="approved_equivalence", approved=True)]),
                dict(id="OTHER", profileId="q", cost=1, covers=["o1", "o2"])]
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


if __name__ == "__main__":
    unittest.main()
