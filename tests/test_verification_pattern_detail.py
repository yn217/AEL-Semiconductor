from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification_pattern_detail import (FULL_WRITE_ONLY, FULL_READ_WRITE, evaluate_pattern,
                                         evaluate_checkpoint)

HOLD = {"before": 2, "after": 2}
GOOD = {"CP1": {1: 0, 2: 0, 3: 0}, "CP2": {i: HOLD for i in (1, 2, 3)},
        "CP3": {1: 8, 2: 8, 3: 8}, "CP4": {i: {"before": "m", "after": "m"} for i in (1, 2, 3)}}


class FifoDetailTest(unittest.TestCase):
    def test_fixture_matches_spec(self):
        p = FULL_WRITE_ONLY
        self.assertEqual(p["pre"], dict(rst_n=1, occupancy=8, rd_en=0))
        self.assertEqual(p["stimulus"]["edges"], 3)
        self.assertEqual([(c["id"], c["phase"], c["expect"]) for c in p["checkpoints"]],
                         [("CP1", "sample", 0), ("CP2", "post", "hold"),
                          ("CP3", "post", 8), ("CP4", "post", "unchanged")])
        rw = FULL_READ_WRITE["checkpoints"]
        self.assertEqual([(c["signal"], c["expect"]) for c in rw],
                         [("wr_accept", 0), ("rd_accept", 1), ("occupancy", 7)])

    def test_all_pass(self):
        self.assertEqual(evaluate_pattern(FULL_WRITE_ONLY, GOOD, "all")["status"], "pass")

    def test_read_write_case_separate(self):
        obs = {"CP1": {1: 0}, "CP2": {1: 1}, "CP3": {1: 7}}
        self.assertEqual(evaluate_pattern(FULL_READ_WRITE, obs, "all")["status"], "pass")
        obs["CP3"] = {1: 8}
        self.assertEqual(evaluate_pattern(FULL_READ_WRITE, obs, "all")["status"], "fail")

    def test_one_unevaluated_is_incomplete_not_borrowed(self):
        obs = {k: v for k, v in GOOD.items() if k != "CP4"}
        r = evaluate_pattern(FULL_WRITE_ONLY, obs, "all")
        self.assertEqual(r["status"], "incomplete")
        self.assertEqual([c["status"] for c in r["checkpoints"]], ["pass"] * 3 + ["unknown"])

    def test_fail_dominates(self):
        obs = dict(GOOD, CP3={1: 8, 2: 7, 3: 8})
        self.assertEqual(evaluate_pattern(FULL_WRITE_ONLY, obs, "all")["status"], "fail")

    def test_partial_repeat_not_all_pass(self):
        obs = dict(GOOD, CP1={1: 0})
        self.assertEqual(evaluate_pattern(FULL_WRITE_ONLY, obs, "all")["checkpoints"][0]["status"],
                         "unknown")
        self.assertEqual(evaluate_pattern(FULL_WRITE_ONLY, obs, "first")["status"], "pass")

    def test_unspecified_repeat_policy_is_unknown(self):
        r = evaluate_pattern(FULL_WRITE_ONLY, GOOD)
        self.assertEqual(r["status"], "incomplete")
        self.assertTrue(r["repeatNote"])

    def test_malformed_and_invalid_repeat(self):
        cp = FULL_WRITE_ONLY["checkpoints"][0]
        self.assertEqual(evaluate_checkpoint(cp, dict(FULL_WRITE_ONLY, repeat=0), {}, "all")["status"],
                         "unknown")
        self.assertEqual(evaluate_checkpoint(cp, FULL_WRITE_ONLY, {1: True}, "first")["status"],
                         "unknown")
        self.assertEqual(evaluate_checkpoint(FULL_WRITE_ONLY["checkpoints"][1], FULL_WRITE_ONLY,
                                             {1: 2}, "first")["status"], "unknown")

    def test_na_only_when_approved_and_unobserved(self):
        self.assertEqual(evaluate_pattern(FULL_WRITE_ONLY, {}, "all", not_applicable=True)["status"], "NA")
        self.assertEqual(evaluate_pattern(FULL_WRITE_ONLY, {}, "all")["status"], "incomplete")
        self.assertEqual(evaluate_pattern(dict(FULL_WRITE_ONLY, checkpoints=[]), {}, "all")["status"],
                         "incomplete")


if __name__ == "__main__":
    unittest.main()
