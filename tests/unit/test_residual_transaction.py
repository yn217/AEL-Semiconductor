from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import residual_transaction as rt

OK = dict(initialPending=0, accepted=4, completed=4, aborted=0, cancelled=0, residual=0)


class ResidualTest(unittest.TestCase):
    def test_clean_pass(self):
        self.assertEqual(rt.check_ledger("s", 0, quiescence_observed=True, test_status="success", **OK)["status"], "pass")
        self.assertEqual(rt.check_ledger("s", 0, **OK)["status"], "unknown")

    def test_residual_fails_despite_clean_end(self):
        r = rt.check_ledger("s", 0, **dict(OK, completed=3, residual=1))
        self.assertEqual((r["status"], r["kind"]), ("fail", "pending_transaction"))

    def test_cancelled_is_not_pass_and_not_residual(self):
        r = rt.check_ledger("s", 0, quiescence_observed=True, **dict(OK, completed=3, cancelled=1))
        self.assertEqual(r["status"], "aborted")

    def test_mismatch(self):
        r = rt.check_ledger("s", 0, **dict(OK, completed=3))
        self.assertEqual((r["status"], r["kind"]), ("fail", "ledger_mismatch"))

    def test_unknown_missing_invalid_quiescence(self):
        self.assertEqual(rt.check_ledger("s", 0, **{k: v for k, v in OK.items() if k != "residual"})["status"], "unknown")
        self.assertEqual(rt.check_ledger("s", 0, **dict(OK, accepted=True))["status"], "unknown")
        self.assertEqual(rt.check_ledger("s", 0, quiescence_observed=False, **OK)["status"], "unknown")

    def test_initial_pending_counted(self):
        self.assertEqual(rt.check_ledger("s", 0, quiescence_observed=True,
                                         **dict(OK, initialPending=2, completed=6))["status"], "pass")

    def test_aggregate_fail_priority(self):
        f = lambda s: {"status": s}
        self.assertEqual(rt.aggregate([f("pass"), f("unknown"), f("fail")]), "fail")
        self.assertEqual(rt.aggregate([f("pass"), f("aborted")]), "aborted")
        self.assertEqual(rt.aggregate([f("pass")]), "pass")
        self.assertEqual(rt.aggregate([]), "not_run")
        self.assertEqual(rt.aggregate([f("pass"), f("timeout")]), "unknown")
        self.assertEqual(rt.check_ledger("s", 0, quiescence_observed=True, test_status="success",
                                         **dict(OK, completed=3, residual=1))["status"], "fail")


if __name__ == "__main__":
    unittest.main()
