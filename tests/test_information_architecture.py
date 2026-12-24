from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from information_architecture import filtered_coverage, relation_view, search_summary, state_board


class InformationArchitectureTest(unittest.TestCase):
    def test_zero_hits_only_absent_when_complete(self):
        self.assertTrue(search_summary("all", "id", [], True)["zeroHitsMeansAbsent"])
        s = search_summary("current-ip", "text", [], False, unindexed=3)
        self.assertFalse(s["zeroHitsMeansAbsent"])
        self.assertEqual(s["caveats"], ["incomplete", "unindexed-range"])

    def test_limit_and_bad_input(self):
        s = search_summary("all", "signal", ["a", "b"], True, limit=2)
        self.assertIn("limit-reached", s["caveats"])
        with self.assertRaises(ValueError):
            search_summary("nowhere", "id", [], True)
        with self.assertRaises(ValueError):
            search_summary("all", "id", ["a"], True, total_hits=0)

    def test_relations_count_hidden_and_candidates(self):
        rel = [dict(id="R1", **{"from": "A", "to": "B"}, approval="approved"),
               dict(id="R2", **{"from": "A", "to": "C"}, approval="candidate"),
               dict(id="R3", **{"from": "D", "to": "A"}, approval="candidate"),
               dict(id="R4", **{"from": "X", "to": "Y"}, approval="approved")]
        v = relation_view("A", rel, 2)
        self.assertEqual([r["id"] for r in v["visible"]], ["R1", "R2"])
        self.assertEqual((v["hiddenCount"], v["candidateCount"]), (1, 2))

    def test_states_stay_independent(self):
        b = state_board({"spec": "undefined", "run": "not-run", "result": "fail"})
        by = {x["axis"]: x for x in b}
        self.assertEqual(len(b), 9)
        self.assertNotEqual(by["spec"]["symbol"], by["run"]["symbol"])
        self.assertEqual(by["rtl"]["value"], "undefined")
        with self.assertRaises(ValueError):
            state_board({"spec": "grey"})
        with self.assertRaises(ValueError):
            state_board({"overall": "pass"})

    def test_coverage_denominators(self):
        c = filtered_coverage(3, 10, 1, 2, provisional=True)
        self.assertEqual((c["remaining"], c["filtered"]["denominator"]), (7, 2))
        with self.assertRaises(ValueError):
            filtered_coverage(3, 10, 1, 11)
        with self.assertRaises(ValueError):
            filtered_coverage(11, 10, 0, 0)


if __name__ == "__main__":
    unittest.main()
