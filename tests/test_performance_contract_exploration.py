from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from performance_exploration import AXES, explore, summary

OBS = {"OB1", "OB2"}


class PerformanceExplorationTest(unittest.TestCase):
    def test_empty_is_all_unexplored(self):
        axes = explore([], OBS)
        self.assertEqual([a["axis"] for a in axes], list(AXES))
        self.assertTrue(all(a["status"] == "unexplored" for a in axes))
        self.assertFalse(summary(axes)["complete"])

    def test_registered_and_not_applicable_are_distinct(self):
        axes = explore([dict(axis="burst", status="registered", caseRef="C1", obligationRefs=["OB1"]),
                        dict(axis="warmup", status="not_applicable", reason="no cache")], OBS, {"C1"})
        d = {a["axis"]: a for a in axes}
        self.assertEqual(d["burst"]["mapping"], "mapped")
        self.assertFalse(d["burst"]["behaviorVerified"])
        self.assertEqual(d["warmup"]["status"], "not_applicable")
        self.assertEqual(d["stall"]["status"], "unexplored")

    def test_unmapped_and_unknown_registration(self):
        a = {x["axis"]: x for x in explore([dict(axis="stall", status="registered", caseRef="C1")], OBS)}["stall"]
        self.assertEqual(a["mapping"], "unmapped")
        self.assertEqual(a["caseRegistration"], "unknown")

    def test_errors(self):
        bad = [dict(axis="nope", status="registered", caseRef="C1"),
               dict(axis="burst", status="maybe"),
               dict(axis="burst", status="not_applicable", reason=" "),
               dict(axis="burst", status="registered", caseRef="bad id"),
               dict(axis="burst", status="registered", caseRef="C1", obligationRefs=["OB9"]),
               dict(axis="burst", status="registered", caseRef="C1", obligationRefs=["OB1", "OB1"])]
        for e in bad:
            with self.assertRaises(ValueError, msg=e):
                explore([e], OBS)
        with self.assertRaises(ValueError):
            explore([dict(axis="burst", status="registered", caseRef="C9")], OBS, {"C1"})
        ok = dict(axis="burst", status="registered", caseRef="C1")
        with self.assertRaises(ValueError):
            explore([ok, ok], OBS)

    def test_complete(self):
        es = [dict(axis=a, status="not_applicable", reason="r") for a in AXES]
        self.assertTrue(summary(explore(es, OBS))["complete"])


if __name__ == "__main__":
    unittest.main()
