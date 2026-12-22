from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from coverage_set_model import METRIC_IDS, combine, filtered, metric


def mk(E, V, A, X=(), state="FIXED", mid="Condition", profile="p", snap="s1", ver="1"):
    return metric(mid, ver, snap, profile, "ip", E, V, A, X, state)


class SetModelTest(unittest.TestCase):
    def test_issue_example(self):
        m = mk(range(1000), range(800), range(650), range(800, 850))
        self.assertAlmostEqual(m["processedRate"], 0.8)
        self.assertAlmostEqual(m["approvedRate"], 0.65)
        self.assertAlmostEqual(m["approvedOfProcessedRate"], 0.8125)
        self.assertEqual(len(m["unprocessed"]), 200)
        self.assertEqual(len(m["remaining"]), 300)
        self.assertEqual(m["expected"], 1000)

    def test_24_metrics(self):
        self.assertEqual(len(set(METRIC_IDS)), 24)
        with self.assertRaises(ValueError):
            mk([], [], [], mid="Total")

    def test_denominator_states_and_zero(self):
        for st in ("UNKNOWN", "SUPERSEDED"):
            self.assertIsNone(mk([1], [1], [1], state=st)["processedRate"])
        self.assertIsNone(mk([], [], [])["processedRate"])
        self.assertIsNotNone(mk([1], [1], [1], state="PROVISIONAL")["processedRate"])
        with self.assertRaises(ValueError):
            mk([1], [], [], state="BOGUS")

    def test_unexpected_duplicates_exclusion_keeps_denominator(self):
        m = mk([1, 2, 2], [1, 9], [1], [2])
        self.assertEqual(m["unexpected"], [9])
        self.assertEqual(m["duplicateIds"], [2])
        self.assertEqual(m["expected"], 2)
        self.assertEqual(m["valid"], 1)
        self.assertEqual(m["remaining"], [])
        self.assertAlmostEqual(m["approvedRate"], 0.5)

    def test_combine_unions_ids(self):
        c = combine([mk(["a", "b"], ["a"], ["a"]), mk(["b", "c"], ["b", "c"], [])])
        self.assertEqual(c["expected"], 3)
        self.assertEqual(c["valid"], 3)
        self.assertAlmostEqual(c["processedRate"], 1.0)

    def test_combine_refuses_mismatch(self):
        a = mk([1], [1], [])
        for other in (mk([2], [], [], profile="q"), mk([2], [], [], snap="s2"),
                      mk([2], [], [], ver="2"), mk([2], [], [], mid="Boundary")):
            with self.assertRaises(ValueError):
                combine([a, other])

    def test_combine_state_downgrade(self):
        c = combine([mk([1], [1], []), mk([2], [], [], state="UNKNOWN")])
        self.assertEqual(c["denominatorState"], "UNKNOWN")
        self.assertIsNone(c["processedRate"])

    def test_filter_reports_whole_too(self):
        r = filtered(mk([1, 2, 3, 4], [1, 2], [1]), lambda i: i % 2 == 0)
        self.assertEqual(r["whole"]["expected"], 4)
        self.assertEqual(r["filtered"]["expected"], 2)


if __name__ == "__main__":
    unittest.main()
