from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification_pattern_detail import (validate_oracle_input, sync_fifo_expected_accept,
                                         judge_checkpoint, aggregate_results, is_gold_approved)

OI = {"fixtureId": "f", "sourceDigest": "d", "profileId": "p", "initialState": {}, "events": [
    {"domain": "clk", "edge": 1, "phase": "pre", "inputs": {}, "observedHandshake": {}}],
    "assumptions": [], "oracleVersion": "1"}


class T(unittest.TestCase):
    def test_input_ok_and_errors(self):
        self.assertEqual(validate_oracle_input(OI, "p", "d"), [])
        bad = dict(OI, profileId="q", sourceDigest="x")
        codes = {d["code"] for d in validate_oracle_input(bad, "p", "d")}
        self.assertEqual(codes, {"profile-mismatch", "digest-mismatch"})
        self.assertTrue(validate_oracle_input({}))
        ev = dict(OI, events=[{"phase": "mid"}])
        self.assertIn("bad-phase", {d["code"] for d in validate_oracle_input(ev)})

    def test_fifo_accept(self):
        self.assertEqual(sync_fifo_expected_accept(32, 32, True, True), {"wr": False, "rd": True})
        self.assertEqual(sync_fifo_expected_accept(0, 32, True, True), {"wr": True, "rd": False})
        self.assertEqual(sync_fifo_expected_accept(5, 32, True, True), {"wr": True, "rd": True})
        self.assertEqual(sync_fifo_expected_accept(5, 32, True, True, reset=True), {"wr": False, "rd": False})

    def test_judge(self):
        def j(e, a, **k):
            return judge_checkpoint("c", "k", ["R"], e, a, **k)["status"]
        self.assertEqual(j(1, 1), "pass")
        self.assertEqual(j(1, 0), "fail")
        self.assertEqual(j(1, None), "unknown")
        self.assertEqual(j("TBD", 1), "unknown")
        r = judge_checkpoint("c", "k", [], 1, 1, environment_violation="LEN")
        self.assertEqual((r["status"], r["environmentViolation"]), ("pass", "LEN"))

    def test_aggregate(self):
        rs = [{"checkpointId": "a", "status": "pass"}, {"checkpointId": "b", "status": "unknown"}]
        self.assertEqual(aggregate_results(rs, ["a", "b"]), "unknown")
        self.assertEqual(aggregate_results(rs, ["a"]), "pass")
        self.assertEqual(aggregate_results(rs, ["a", "c"]), "not_run")
        self.assertEqual(aggregate_results([], []), "unknown")
        rs.append({"checkpointId": "c", "status": "fail"})
        self.assertEqual(aggregate_results(rs, ["a", "c"]), "fail")

    def test_gold(self):
        self.assertFalse(is_gold_approved({"author": "a"}))
        self.assertFalse(is_gold_approved({"author": "a", "goldApproval": {"reviewer": "a"}}))
        self.assertTrue(is_gold_approved({"author": "a", "goldApproval": {"reviewer": "b"}}))


if __name__ == "__main__":
    unittest.main()
