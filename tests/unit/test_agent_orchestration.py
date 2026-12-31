import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent_orchestration import *
from agent_orchestration import AgentTask, Dependency, Orchestrator, OrchestrationError
from agent_orchestration import AgentTask as T


def mk(tid, role="author", deps=(), digest="d1", max_attempts=2):
    return AgentTask(id=tid, role=role, taskKind="k", targetKey="T1", inputDigest=digest,
                     contextManifestRef="ctx", attemptPolicy={"maxAttempts": max_attempts}, budgetRef="b",
                     dependencies=tuple(deps))


def code(case, fn, *a, **k):
    with case.assertRaises(OrchestrationError) as cm:
        fn(*a, **k)
    return cm.exception.code


def run(o, tid, token="t", until=100, now=0):
    t = o.acquire(tid, o.get(tid).revision, token, now, until)
    return t


class OrchestrationTest(unittest.TestCase):
    def test_cycle_rejected_and_batch_atomic(self):
        o = Orchestrator()
        self.assertEqual(code(self, o.add_tasks, [mk("A", deps=[Dependency("B")]), mk("B", deps=[Dependency("A")])]),
                         "dependency_cycle")
        self.assertEqual(code(self, o.add_tasks, [mk("S", deps=["x"])]), "invalid_dependency")
        self.assertEqual(o.ready(), ())
        o.add_tasks([mk("A")])
        self.assertEqual(code(self, o.add_tasks, [mk("A")]), "duplicate_task")

    def test_unknown_self_and_field_validation(self):
        o = Orchestrator()
        self.assertEqual(code(self, o.add_tasks, [mk("A", deps=[Dependency("Z")])]), "unknown_dependency")
        self.assertEqual(code(self, o.add_tasks, [mk("A", deps=[Dependency("A")])]), "invalid_dependency")
        self.assertEqual(code(self, o.add_tasks, [mk("A", role="x")]), "invalid_role")
        self.assertEqual(code(self, o.add_tasks, [mk("A", max_attempts=0)]), "invalid_attempt_policy")
        self.assertEqual(code(self, o.add_tasks, [mk("A", deps=[Dependency("B", "bogus")])]), "invalid_dependency")

    def test_generation_and_counter_review_parallel_same_digest(self):
        o = Orchestrator()
        o.add_tasks([mk("G"), mk("C", role="counter_reviewer")])
        self.assertEqual(set(o.ready()), {"G", "C"})
        self.assertEqual(o.get("G").inputDigest, o.get("C").inputDigest)

    def test_counter_reviewer_cannot_depend_on_generation(self):
        o = Orchestrator()
        o.add_tasks([mk("G")])
        self.assertEqual(code(self, o.add_tasks, [mk("C", role="counter_reviewer", deps=[Dependency("G")])]),
                         "independence_violation")

    def test_dependency_requires_valid_output_and_reviewed_is_explicit(self):
        o = Orchestrator()
        o.add_tasks([mk("G"), mk("V", role="validator", deps=[Dependency("G")]),
                     mk("R", role="human", deps=[Dependency("G", "reviewed")])])
        self.assertEqual(o.ready(), ("G",))
        t = run(o, "G")
        o.commit("G", t.revision, "t", 1, "proposed", outputRefs=["o1"])
        self.assertEqual(set(o.ready()), {"V"})
        g = o.get("G")
        o.review("G", g.revision, "human")
        self.assertEqual(set(o.ready()), {"V", "R"})
        o.mark_stale("G", o.get("G").revision, "d2")
        self.assertEqual(o.ready(), ())

    def test_failed_or_blocked_upstream_is_not_valid(self):
        o = Orchestrator()
        o.add_tasks([mk("G"), mk("V", deps=[Dependency("G")]), mk("X")])
        t = run(o, "G")
        o.commit("G", t.revision, "t", 1, "failed")
        self.assertEqual(o.ready(), ("X",))
        self.assertFalse(o.dependency_satisfied("V"))

    def test_integrator_accepts_results_or_explicit_blocked_diagnostic(self):
        o = Orchestrator()
        deps = [Dependency("G", "valid_or_blocked"), Dependency("C", "valid_or_blocked")]
        o.add_tasks([mk("G"), mk("C", role="counter_reviewer"), mk("I", role="integrator", deps=deps)])
        t = run(o, "G", "g")
        o.commit("G", t.revision, "g", 1, "proposed", outputRefs=["g1"])
        self.assertNotIn("I", o.ready())
        t = run(o, "C", "c")
        self.assertEqual(code(self, o.commit, "C", t.revision, "c", 1, "blocked"), "missing_diagnostics")
        o.commit("C", t.revision, "c", 1, "blocked", diagnostics=["no_evidence"])
        self.assertIn("I", o.ready())

    def test_needs_input_normalised(self):
        o = Orchestrator()
        o.add_tasks([mk("A"), mk("B")])
        t = run(o, "A")
        a = o.commit("A", t.revision, "t", 1, "needs_input", diagnostics=["why"])
        self.assertEqual((a.status, a.reason), ("blocked", "needs_input"))
        t = run(o, "B")
        b = o.commit("B", t.revision, "t", 1, "needs_input", outputRefs=["o"], needs_input_as="needs_review")
        self.assertEqual((b.status, b.reason), ("needs_review", "needs_input"))
        t = o.get("B")
        self.assertEqual(code(self, o.review, "B", t.revision, "ai"), "approval_denied")

    def test_cas_and_lease_token(self):
        o = Orchestrator()
        o.add_tasks([mk("A")])
        self.assertEqual(code(self, o.acquire, "A", 5, "t", 0, 10), "revision_conflict")
        t = run(o, "A", "t", 10)
        self.assertEqual(t.attempts, 1)
        self.assertEqual(code(self, o.commit, "A", t.revision, "other", 1, "failed"), "lease_rejected")
        self.assertEqual(code(self, o.commit, "A", t.revision, "t", 11, "failed"), "lease_rejected")
        self.assertEqual(code(self, o.commit, "A", t.revision + 1, "t", 1, "failed"), "revision_conflict")
        self.assertEqual(code(self, o.commit, "A", t.revision, "t", 1, "proposed"), "missing_output")

    def test_lease_expiry_requeues_and_late_commit_rejected(self):
        o = Orchestrator()
        o.add_tasks([mk("A")])
        t = run(o, "A", "t1", 10)
        self.assertEqual(o.expire_leases(5), ())
        self.assertEqual(o.expire_leases(11), ("A",))
        self.assertEqual(o.get("A").status, "queued")
        self.assertEqual(code(self, o.commit, "A", o.get("A").revision, "t1", 12, "failed"), "lease_rejected")
        self.assertEqual(code(self, o.commit, "A", t.revision, "t1", 5, "failed"), "revision_conflict")
        run(o, "A", "t2", 50, now=12)
        self.assertEqual(o.get("A").attempts, 2)

    def test_retry_limit_leaves_failed(self):
        o = Orchestrator()
        o.add_tasks([mk("A", max_attempts=1)])
        t = run(o, "A")
        o.commit("A", t.revision, "t", 1, "failed")
        self.assertEqual(code(self, o.retry, "A", o.get("A").revision), "retry_exhausted")
        self.assertEqual(o.get("A").status, "failed")
        o2 = Orchestrator()
        o2.add_tasks([mk("A", max_attempts=1)])
        run(o2, "A", "t", 10)
        o2.expire_leases(11)
        self.assertEqual(o2.get("A").status, "failed")

    def test_retry_from_blocked_and_invalid_transitions(self):
        o = Orchestrator()
        o.add_tasks([mk("A", max_attempts=3)])
        self.assertEqual(code(self, o.review, "A", 0, "human"), "invalid_transition")
        self.assertEqual(code(self, o.retry, "A", 0), "invalid_transition")
        t = run(o, "A")
        o.commit("A", t.revision, "t", 1, "canceled")
        self.assertEqual(o.retry("A", o.get("A").revision).status, "queued")

    def test_stale_keeps_output_and_rejects_same_digest(self):
        o = Orchestrator()
        o.add_tasks([mk("A")])
        t = run(o, "A")
        o.commit("A", t.revision, "t", 1, "proposed", outputRefs=["o"])
        r = o.get("A").revision
        self.assertEqual(code(self, o.mark_stale, "A", r, "d1"), "not_stale")
        s = o.mark_stale("A", r, "d2")
        self.assertEqual((s.status, s.outputRefs), ("stale", ("o",)))
        self.assertEqual(code(self, o.mark_stale, "A", s.revision), "invalid_transition")

    def test_attempt_log_append_only(self):
        o = Orchestrator()
        o.add_tasks([mk("A")])
        t = run(o, "A")
        o.commit("A", t.revision, "t", 1, "failed")
        log = o.attempt_log("A")
        self.assertEqual([e["event"] for e in log], ["acquired", "committed"])
        log[0]["event"] = "tampered"
        self.assertEqual(o.attempt_log("A")[0]["event"], "acquired")
        try:
            o.commit("A", 99, "t", 1, "failed")
        except OrchestrationError:
            pass
        self.assertEqual(len(o.attempt_log()), 2)

    def test_blocked_task_does_not_stop_independent(self):
        o = Orchestrator()
        o.add_tasks([mk("A"), mk("B"), mk("D", deps=[Dependency("A")])])
        t = run(o, "A")
        o.commit("A", t.revision, "t", 1, "blocked", diagnostics=["x"])
        self.assertEqual(o.ready(), ("B",))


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
        ts = [T("A", 1, 1, state="proposed", outputRefs=("artifact-A",)), T("B", 1, 2, dependencies=("A",)),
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

    def test_dependency_requires_artifact_or_explicit_blocked_diagnostic(self):
        upstream = T("A", 1, 1, state="proposed")
        downstream = T("B", 1, 2, dependencies=(Dependency("A", "valid_or_blocked"),))
        self.assertEqual(select_ready([upstream, downstream], cfg())[0], [])
        upstream = T("A", 1, 1, state="blocked", diagnostics=("missing evidence",))
        self.assertEqual(select_ready([upstream, downstream], cfg())[0], ["B"])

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


if __name__ == "__main__":
    unittest.main()
