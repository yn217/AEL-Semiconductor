import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ai_execution_plan import ExecutionPlan, PlanError

OK = lambda ids, snap="S": {"ids": ids, "schema_ok": True, "trailer_ok": True, "snapshot": snap}
E = [f"OB-{i}" for i in range(10)]


def plan(**kw):
    p = ExecutionPlan("S", E, **kw)
    p.add_task("T1", E[:5])
    p.add_task("T2", E[5:])
    return p


class Plan(unittest.TestCase):
    def test_task_attempt_separate_and_denominator_fixed(self):  # T25 T26
        p = plan()
        a = p.start_attempt("T1", "cli")
        p.finish_attempt(a.id, a.fence, 1, None)
        a2 = p.start_attempt("T1", "cli")
        m = p.metrics()
        self.assertEqual((m["tasks"], m["attempts"], m["expected"]), (2, 2, 10))

    def test_exit0_not_complete_and_missing_dup_unexpected(self):  # T38-T42
        p = plan()
        a = p.start_attempt("T1", "cli")
        r = p.finish_attempt(a.id, a.fence, 0, OK(["OB-0", "OB-1", "OB-1", "OB-9"]))
        self.assertEqual((r["missing"], r["duplicate"], r["unexpected"]), (["OB-2", "OB-3", "OB-4"], ["OB-1"], ["OB-9"]))
        self.assertEqual(p.tasks["T1"].state, "RETRY_REQUIRED")
        self.assertEqual(set(p.valid), {"OB-0"})
        self.assertEqual(p.remaining_for_retry("T1"), {"OB-1", "OB-2", "OB-3", "OB-4"})
        b = p.start_attempt("T2", "cli")
        p.finish_attempt(b.id, b.fence, 0, {"ids": E[5:], "schema_ok": True, "trailer_ok": False, "snapshot": "S"})
        self.assertEqual(p.tasks["T2"].state, "RETRY_REQUIRED")
        self.assertFalse(set(E[5:]) & set(p.valid))

    def test_complete_and_approval_separate(self):  # T42 T52
        p = plan()
        a = p.start_attempt("T1", "cli")
        p.finish_attempt(a.id, a.fence, 0, OK(E[:5]))
        self.assertEqual(p.tasks["T1"].state, "COMPLETED")
        self.assertEqual(p.metrics()["approved"], 0)
        with self.assertRaises(PlanError):
            p.approve(["OB-7"])
        p.approve(["OB-0"])
        self.assertEqual(p.metrics()["remaining"], 9)
        r = p.finish_attempt(a.id, a.fence, 0, OK(E[:5]))
        self.assertFalse(r["accepted"])

    def test_stale_lease_fencing_and_double_dispatch(self):  # T35
        p = plan()
        a = p.start_attempt("T1", "cli")
        with self.assertRaises(PlanError):
            p.start_attempt("T1", "cli")
        p.finish_attempt(a.id, a.fence, 1)
        b = p.start_attempt("T1", "cli")
        r = p.finish_attempt(a.id, a.fence, 0, OK(E[:5]))
        self.assertEqual(r["reason"], "stale_lease")
        self.assertEqual(p.valid, {})
        self.assertGreater(b.fence, a.fence)

    def test_wrong_fence_does_not_revoke_live_attempt(self):
        p = plan()
        a = p.start_attempt("T1", "cli")
        self.assertFalse(p.finish_attempt(a.id, a.fence + 1, 0, OK(E[:5]))["accepted"])
        self.assertEqual(p.attempts[a.id].state, "RUNNING")
        self.assertTrue(p.finish_attempt(a.id, a.fence, 0, OK(E[:5]))["accepted"])
        finished = p.attempts[a.id]
        self.assertFalse(p.finish_attempt(a.id, a.fence, 0, OK(E[:5]))["accepted"])
        self.assertEqual(p.attempts[a.id], finished)

    def test_split_union_and_token_budget(self):  # T27 T28
        p = plan(token_limit=2000)
        with self.assertRaises(PlanError):
            p.add_task("BIG", ["OB-0"], tokens=3000)
        with self.assertRaises(PlanError):
            p.split("T1", {"C1": E[:2], "C2": E[3:5]})
        with self.assertRaises(PlanError):
            p.split("T1", {"C1": E[:3], "C2": E[2:5]})
        p.split("T1", {"C1": E[:2], "C2": E[2:5]})
        self.assertEqual(p.metrics()["expected"], 10)

    def test_quota_pause_cancel_switch(self):  # T31 T32 T33 T34
        p = plan()
        p.quota_wait("cli")
        with self.assertRaises(PlanError):
            p.start_attempt("T1", "cli")
        self.assertEqual(p.tasks["T1"].state, "WAIT_RESOURCE")
        p.quota_resume("cli")
        a = p.start_attempt("T1", "cli")
        p.finish_attempt(a.id, a.fence, 1)
        with self.assertRaises(PlanError):
            p.start_attempt("T1", "other")
        self.assertTrue(p.start_attempt("T1", "other", explicit_switch=True))
        p.request_pause("T2")
        self.assertEqual(p.tasks["T2"].state, "PAUSED")
        p.request_cancel("T1")
        self.assertEqual(p.tasks["T1"].state, "CANCEL_REQUESTED")
        p.confirm_cancel("T1")
        self.assertEqual(p.tasks["T1"].state, "CANCELED")

    def test_retry_limit_and_stale_snapshot(self):  # T50 T45
        p = plan(max_attempts=2)
        for _ in range(2):
            a = p.start_attempt("T1", "cli")
            p.finish_attempt(a.id, a.fence, 1)
        with self.assertRaises(PlanError):
            p.start_attempt("T1", "cli")
        self.assertEqual(p.tasks["T1"].state, "BLOCKED")
        b = p.start_attempt("T2", "cli")
        r = p.finish_attempt(b.id, b.fence, 0, OK(E[5:], snap="OLD"))
        self.assertEqual((r["reason"], p.tasks["T2"].state, p.valid), ("stale_snapshot", "STALE", {}))

    def test_dependency_gating(self):  # T44
        p = plan()
        p.add_task("T3", ["OB-0"], deps=["T1"])
        with self.assertRaises(PlanError):
            p.start_attempt("T3", "cli")
        with self.assertRaises(PlanError):
            p.add_task("T4", ["OB-0"], deps=["T4"])


if __name__ == "__main__":
    unittest.main()
