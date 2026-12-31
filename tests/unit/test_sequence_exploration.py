from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sequence_plan import prefix_digests
from sequence_exploration import (apply_expectation, compare_cycles, coverage, event_insertion_obligations,
                                  interval_boundaries, lazy_sequences, sequence_count)

STAGES = ["req", "aw", "w", "b", "done"]


class SequenceExplorationTest(unittest.TestCase):
    def test_prefix_identity_preserves_order_and_same_edge(self):
        def e(kind, cycle):
            return dict(kind=kind, cycle=cycle, clockDomain='clk')
        ab = prefix_digests([e('A', 0), e('B', 1)], 'plan')
        ba = prefix_digests([e('B', 0), e('A', 1)], 'plan')
        same = prefix_digests([e('A', 0), e('B', 0)], 'plan')
        self.assertNotEqual(ab[-1], ba[-1])
        self.assertNotEqual(ab[-1], same[-1])
        self.assertEqual(same, prefix_digests([e('B', 0), e('A', 0)], 'plan'))
        self.assertNotEqual(ab, prefix_digests([e('A', 0), e('B', 1)], 'other-plan'))

    def test_insertion_is_stages_x_events_x_positions(self):
        obs = event_insertion_obligations(STAGES, ["RESET", "ABORT"])
        self.assertEqual(len(obs), 30)
        self.assertEqual(len({o["id"] for o in obs}), 30)
        self.assertTrue(all(o["expectedValue"] is None and o["reachability"] == "UNTESTED" for o in obs))

    def test_invalid_and_duplicate_ids_rejected(self):
        with self.assertRaises(ValueError):
            event_insertion_obligations(["a", "a"], ["R"])
        with self.assertRaises(ValueError):
            event_insertion_obligations(["bad id"], ["R"])

    def test_interval_2_to_4_gives_0_to_5(self):
        rows = interval_boundaries(2, 4)
        self.assertEqual([r["offset"] for r in rows], [0, 1, 2, 3, 4, 5])
        self.assertEqual([r["role"] for r in rows], ["outside", "outside", "inside", "inside", "inside", "outside"])
        self.assertEqual([r["needsConfirmation"] for r in rows if r["edge"]], [True, True])
        self.assertFalse(any(r["needsConfirmation"] for r in interval_boundaries(2, 4, inclusive=True)))
        exclusive = interval_boundaries(2, 4, inclusive=False)
        self.assertEqual([r["offset"] for r in exclusive if r["role"] == "inside"], [3])
        self.assertTrue(all(r["representativeOnly"] for r in rows))
        with self.assertRaises(ValueError):
            interval_boundaries(4, 2)

    def test_large_interval_uses_bounded_representatives(self):
        rows = interval_boundaries(10**11, 10**12)
        offsets = [r["offset"] for r in rows]
        self.assertLessEqual(len(offsets), 7)
        self.assertIn(10**11 - 1, offsets)
        self.assertIn(10**12 + 1, offsets)
        self.assertTrue(all(r["representativeOnly"] for r in rows))

    def test_lazy_enumeration_resumes_and_is_bounded(self):
        self.assertEqual(sequence_count(list("abcdefgh"), 8), 16777216)
        first, f1 = lazy_sequences(["a", "b"], 3, 0, 5)
        rest, f2 = lazy_sequences(["a", "b"], 3, f1["nextCursor"], 100)
        self.assertEqual(first + rest, [list(s) for s in product("ab", repeat=3)])
        self.assertFalse(f1["exhaustiveWithinBound"])
        self.assertIsNone(f2["nextCursor"])
        big, f = lazy_sequences(list("abcdefgh"), 8, 0, 3)
        self.assertEqual((len(big), f["total"], f["nextCursor"]), (3, 16777216, 3))

    def test_cross_domain_cycles_not_compared(self):
        a, b = dict(clockDomain="A", cycle=1), dict(clockDomain="B", cycle=2)
        self.assertEqual(compare_cycles(a, b), "unknown")
        self.assertEqual(compare_cycles(a, dict(clockDomain="A", cycle=1)), "same")
        self.assertEqual(compare_cycles(a, b, [("B", "A")]), "unknown")
        calibrated = dict(unit="ns", evidenceRefs=["clock-spec"], domains={
            "A": dict(period=10, offset=0), "B": dict(period=2, offset=0)})
        self.assertEqual(compare_cycles(a, b, [calibrated]), "after")
        self.assertEqual(compare_cycles(dict(clockDomain=None, cycle=1), b), "unknown")
        self.assertEqual(compare_cycles(dict(clockDomain="B", cycle=None), b), "unknown")

    def test_coverage_separates_evaluated_from_defined(self):
        obs = event_insertion_obligations(STAGES, ["RESET", "ABORT"])
        c = coverage(obs, [o["id"] for o in obs[:24]])
        self.assertEqual((c["total"], c["evaluated"], c["unevaluated"], c["ratio"], c["specDefined"]),
                         (30, 24, 6, 0.8, 0))
        self.assertIsNone(coverage(obs, [], denominator_known=False)["ratio"])
        with self.assertRaises(ValueError):
            coverage(obs, ["ghost"])

    def test_expectation_needs_anchor(self):
        o = event_insertion_obligations(["req"], ["RESET"])[0]
        self.assertEqual(apply_expectation(o, 0, [])["definitionState"], "UNDEFINED_CANDIDATE")
        self.assertIsNone(apply_expectation(o, None, ["R1"])["expectedValue"])
        d = apply_expectation(o, 0, ["R1"])
        self.assertEqual((d["definitionState"], d["expectedValue"]), ("DEFINED", 0))


if __name__ == "__main__":
    unittest.main()
