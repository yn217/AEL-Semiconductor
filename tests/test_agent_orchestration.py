import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent_orchestration import AgentTask, Dependency, Orchestrator, OrchestrationError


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


if __name__ == "__main__":
    unittest.main()
