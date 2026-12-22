"""#331: arbitration analysis rules (docs/43 §9.2, ARB-D01..D05). Candidate contract, provisional fixtures."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import arbitration_contract as arb


class Arbitration(unittest.TestCase):
    def test_eligible_is_request_and_permit(self):
        self.assertIs(arb.eligible(True, True), True)
        self.assertIs(arb.eligible(True, False), False)
        self.assertIs(arb.eligible(False, None), False)
        self.assertIsNone(arb.eligible(True, None))
        with self.assertRaises(ValueError):
            arb.eligible(1, True)

    def test_d01_three_simultaneous_requests_follow_pointer_with_wrap(self):
        self.assertEqual(arb.rr_select([True] * 3, 0)["winner"], 0)
        self.assertEqual(arb.rr_select([True] * 3, 2)["winner"], 2)
        result = arb.rr_select([True, False, False], 1)
        self.assertEqual((result["winner"], result["order"]), (0, [1, 2, 0]))
        self.assertEqual(arb.rr_select([False] * 3, 1)["status"], "none")

    def test_rr_unknown_and_invalid(self):
        self.assertEqual(arb.rr_select([True, True], None)["status"], "unknown")
        self.assertEqual(arb.rr_select([None, True], 0)["status"], "unknown")
        self.assertEqual(arb.rr_select([None, True], 1)["winner"], 1)
        for args in (([], 0), ([True], 1), ([True], -1), ([True], "0")):
            with self.assertRaises(ValueError):
                arb.rr_select(*args)

    def test_present_and_accept_are_distinct(self):
        self.assertEqual(arb.grant_status(True, False), "presented_not_accepted")
        self.assertEqual(arb.grant_status(True, True), "accepted")
        self.assertEqual(arb.grant_status(False, False), "not_presented")
        self.assertEqual(arb.grant_status(False, True), "inconsistent")
        self.assertEqual(arb.grant_status(None, False), "unknown")

    def test_d02_pointer_updates_only_at_declared_event(self):
        kw = dict(winner=1, n=3, pointer=1)
        self.assertEqual(arb.pointer_next("accept", present=True, accept=False, **kw), dict(status="held", pointer=1))
        self.assertEqual(arb.pointer_next("accept", present=True, accept=True, **kw), dict(status="updated", pointer=2))
        self.assertEqual(arb.pointer_next("present", present=True, **kw)["pointer"], 2)
        self.assertEqual(arb.pointer_next("accept", winner=2, n=3, pointer=2, accept=True)["pointer"], 0)
        self.assertEqual(arb.pointer_next(None, accept=True, **kw)["status"], "unknown")
        self.assertEqual(arb.pointer_next("accept", **kw)["status"], "unknown")
        with self.assertRaises(ValueError):
            arb.pointer_next("accept", winner=3, n=3, pointer=0, accept=True)

    def test_d03_stall_grant_hold(self):
        self.assertEqual(arb.stall_hold(True, True, False, True)["status"], "hold")
        self.assertEqual(arb.stall_hold(False, True, False, True)["status"], "may_change")
        self.assertEqual(arb.stall_hold(False, True, False, False)["status"], "hold")
        self.assertEqual(arb.stall_hold(None, True, False, True)["status"], "unknown")
        self.assertEqual(arb.stall_hold(True, True, True, True)["status"], "not_applicable")
        with self.assertRaises(ValueError):
            arb.stall_hold("yes", True, False, True)

    def test_d04_lock_boundaries(self):
        self.assertEqual(arb.lock_state(True, True, False, True, None)["status"], "locked")
        self.assertEqual(arb.lock_state(True, True, True, True, None)["status"], "released")
        self.assertEqual(arb.lock_state(False, False, False, True, None)["status"], "unlocked")
        self.assertEqual(arb.lock_state(True, True, False, False, None)["status"], "unknown")
        self.assertEqual(arb.lock_state(True, True, False, False, "release")["status"], "released")
        self.assertEqual(arb.lock_state(True, True, False, False, "hold")["status"], "held_without_owner")
        self.assertEqual(arb.lock_state(False, False, True, True, None)["status"], "inconsistent")
        self.assertEqual(arb.lock_state(True, True, False, None, None)["status"], "unknown")
        with self.assertRaises(ValueError):
            arb.lock_state(True, True, False, True, "drop")

    def test_d05_fairness_needs_assumptions_and_is_never_proven_by_a_trace(self):
        req = ["continuous_request", "downstream_progress"]
        short = arb.fairness_verdict(4, req, ["continuous_request"])
        self.assertEqual((short["status"], short["missing"]), ("unknown", ["downstream_progress"]))
        self.assertEqual(arb.fairness_verdict(None, req, req)["status"], "unknown")
        self.assertEqual(arb.fairness_verdict(4, [], [])["status"], "unknown")
        ok = arb.fairness_verdict(4, req, req, observed_max_wait=3)
        self.assertEqual(ok["status"], "not_refuted_in_trace")
        self.assertEqual(arb.fairness_verdict(4, req, req, observed_max_wait=5)["status"], "violated")
        self.assertEqual(arb.fairness_verdict(4, req, ["continuous_request"], observed_max_wait=5)["status"], "unknown")
        with self.assertRaises(ValueError):
            arb.fairness_verdict(-1, req, req)


if __name__ == "__main__":
    unittest.main()
