import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent_orchestration import *
from agent_orchestration import AgentTask as T


def cfg(**kw):
    return SchedulerConfig(priority_order="high_first", **kw)


class SchedulerTests(unittest.TestCase):
    def test_defaults_and_provider_adjustment(self):
        c = SchedulerConfig()
        self.assertEqual((c.workers, c.max_retries, c.timeout_s), (2, 3, 120))
        p = config_for_provider({"max_workers": 1, "timeout_s": 30})
        self.assertEqual((p.workers, p.max_retries, p.timeout_s), (1, 3, 30))
        self.assertEqual(config_for_provider({"max_workers": 8}).workers, 2)
        with self.assertRaises(ValueError):
            config_for_provider({"max_workers": 0})

    def test_stable_order_and_worker_limit(self):
        ts = [T("C", 1, 5), T("B", 1, 5), T("A", 1, 9), T("Z", 9, 9)]
        sel, _ = select_ready(ts, cfg(), running=0)
        self.assertEqual(sel, ["Z", "B"])
        sel, _ = select_ready(ts, cfg(), running=1)
        self.assertEqual(sel, ["Z"])
        self.assertEqual(select_ready(ts, cfg(), running=2)[0], [])
        low = select_ready(ts, SchedulerConfig(priority_order="low_first", workers=4), 0)[0]
        self.assertEqual(low, ["B", "C", "A", "Z"])

    def test_unknown_priority_order_not_guessed(self):
        sel, aging = select_ready([T("A", 1, 1)], SchedulerConfig(), 0, now=100)
        self.assertIsNone(sel)
        self.assertIsNone(aging)

    def test_aging_candidates(self):
        ts = [T("OLD", 1, 0), T("NEW", 1, 90)]
        _, aging = select_ready(ts, cfg(aging_after_s=50), 0, now=100)
        self.assertEqual(aging, ["OLD"])

    def test_dependencies_and_reviewed_requirement(self):
        ts = [T("A", 1, 1, state="proposed"), T("B", 1, 2, dependencies=("A",)),
              T("C", 1, 3, dependencies=("A",), reviewed_dependencies=frozenset({"A"})),
              T("D", 1, 4, state="stale"), T("E", 1, 5, dependencies=("D",))]
        sel, _ = select_ready(ts, cfg(workers=9), 0)
        self.assertEqual(sel, ["B"])

    def test_cycle_rejected(self):
        ts = [T("A", 1, 1, dependencies=("B",)), T("B", 1, 2, dependencies=("A",))]
        with self.assertRaises(ValueError):
            select_ready(ts, cfg(), 0)
        self.assertEqual(detect_cycle([T("A", 1, 1, dependencies=("A",))]), "A")
        self.assertEqual(detect_cycle([T("A", 1, 1, dependencies=("X",))]), "X")

    def test_failed_dependency_blocks_downstream_only(self):
        ts = [T("A", 1, 1, state="failed"), T("B", 1, 2, dependencies=("A",)),
              T("C", 1, 3, dependencies=("B",)), T("D", 1, 4)]
        out = {t.id: t for t in propagate_blocked(ts)}
        self.assertEqual((out["B"].state, out["C"].state), ("blocked", "blocked"))
        self.assertEqual(out["D"].state, "queued")
        self.assertEqual(select_ready(list(out.values()), cfg(), 0)[0], ["D"])

    def test_budget_reserve_then_partial(self):
        b = Budget(10)
        t, ok = start_task(T("A", 1, 1, cost=7), b)
        self.assertTrue(ok)
        self.assertEqual((t.state, t.attempts, b.remaining), ("running", 1, 3))
        t2, ok2 = start_task(T("B", 1, 2, cost=4), b)
        self.assertFalse(ok2)
        self.assertEqual((t2.state, t2.reason, b.remaining), ("partial", "budget_exhausted", 3))
        b.settle("A", 5)
        self.assertEqual(b.remaining, 5)
        _, ok3 = start_task(T("C", 1, 3, cost=5), b)
        self.assertTrue(ok3)
        with self.assertRaises(ValueError):
            Budget(-1)
        with self.assertRaises(ValueError):
            start_task(T("D", 1, 1, state="running"), b)

    def test_outcomes(self):
        c = cfg(backoff_base_s=1, backoff_cap_s=5)
        t = T("A", 1, 1, state="running", attempts=1)
        self.assertEqual(decide_outcome(t, "ok", c)[0].state, "proposed")
        n, d = decide_outcome(t, "rate_limited", c)
        self.assertEqual((n.state, d), ("queued", 1))
        self.assertEqual(decide_outcome(replace(t, attempts=4), "rate_limited", c)[1], None)
        self.assertEqual([backoff_delay(i, c) for i in (1, 2, 3, 4, 10)], [1, 2, 4, 5, 5])
        n, d = decide_outcome(t, "malformed", c)
        self.assertEqual((n.state, n.reason, d), ("queued", "repair_retry", 0))
        n, _ = decide_outcome(t, "insufficient_evidence", c)
        self.assertEqual((n.state, n.reason), ("blocked", "needs_input"))
        # retry limit: 3 retries allowed => failed after the 4th attempt
        self.assertEqual(decide_outcome(replace(t, attempts=3), "malformed", c)[0].state, "queued")
        n, _ = decide_outcome(replace(t, attempts=4), "malformed", c)
        self.assertEqual((n.state, n.reason), ("failed", "retry_limit"))
        n, _ = decide_outcome(t, "weird", c)
        self.assertEqual(n.reason, UNKNOWN)

    def test_backoff_unknown_without_config(self):
        self.assertIsNone(backoff_delay(1, SchedulerConfig()))

    def test_pause_resume_keeps_cursor_and_artifacts(self):
        ts = [T("A", 1, 1, state="proposed"), T("B", 1, 2, state="running", attempts=1,
              dependencies=("A",), reviewed_dependencies=frozenset({"A"})), T("C", 1, 3)]
        snap = snapshot(ts, {"A": "art-1"}, {"next": "C"})
        back, arts, cursor = resume(snap)
        self.assertEqual([t.id for t in back], ["A", "B", "C"])
        self.assertEqual(back[1].state, "queued")
        self.assertEqual(back[1].attempts, 1)
        self.assertEqual((arts, cursor), ({"A": "art-1"}, {"next": "C"}))
        self.assertEqual(back[0].state, "proposed")

    def test_model_gets_no_shell_or_canonical_write(self):
        self.assertEqual(authorize_model_request({"read_context"}), (True, []))
        self.assertEqual(authorize_model_request({"shell", "canonical_write", "read_context"}),
                         (False, ["canonical_write", "shell"]))


from dataclasses import replace  # noqa: E402

if __name__ == "__main__":
    unittest.main()
