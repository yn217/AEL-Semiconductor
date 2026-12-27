"""Independent normal/fault pairs for docs/85, using isolated in-memory tasks."""
import unittest
from dataclasses import replace

from agent_orchestration import AgentTask, Budget, Dependency, Orchestrator, OrchestrationError, SchedulerConfig
from agent_scheduler import Scheduler


def task(key, role="author", deps=()):
    return AgentTask(key, role=role, taskKind="candidate", targetKey="T", inputDigest="v1",
                     contextManifestRef="ctx", budgetRef="budget", cost=1,
                     attemptPolicy={"maxAttempts": 2}, dependencies=tuple(Dependency(d) for d in deps))


class RuntimeAcceptance(unittest.TestCase):
    def scheduler(self, tasks, budget=10):
        engine = Orchestrator()
        engine.add_tasks(tasks)
        return Scheduler(engine, Budget(budget), SchedulerConfig(workers=1, priority_order="high_first"))

    def test_ai85_01_blocked_and_expired_lease(self):
        s = self.scheduler([task("A"), task("B", deps=["A"]), task("C")])
        a = s.dispatch(0)["leases"][0]
        s.finish("A", a.revision, a.leaseToken, 1, "insufficient_evidence", actual_cost=1)
        self.assertEqual([t.id for t in s.dispatch(2)["leases"]], ["C"])
        self.assertEqual(s.engine.get("B").state, "blocked")
        with self.assertRaises(OrchestrationError):
            s.engine.commit("A", a.revision, a.leaseToken, 2, "proposed", outputRefs=["late"])

    def test_ai85_02_resume_preserves_targets(self):
        s = self.scheduler([task("A"), task("B")])
        s.dispatch(0)
        back, arts, cursor = Scheduler.restore(s.checkpoint({"a": "ref"}, "next"))
        self.assertEqual(set(back.engine._tasks), {"A", "B"})
        self.assertEqual((arts, cursor), ({"a": "ref"}, "next"))
        self.assertTrue(all(t.state == "queued" for t in back.engine._tasks.values()))

    def test_ai85_03_context_evidence_and_version(self):
        s = self.scheduler([task("C", "counter_reviewer")])
        m = dict(id="ctx", targetKey="T", inputDigest="v1", inputs={"source": ["S"]})
        self.assertEqual(s.materialize_context("C", m)["inputs"], {"source": ["S"]})
        for bad in (dict(m, inputDigest="v0"), dict(m, id="missing"), dict(m, targetKey="other")):
            with self.assertRaises(OrchestrationError):
                s.materialize_context("C", bad)

    def test_ai85_04_no_automatic_review(self):
        s = self.scheduler([task("A")])
        a = s.dispatch(0)["leases"][0]
        proposed = s.finish("A", a.revision, a.leaseToken, 1, "ok", actual_cost=1, outputs=["draft"])
        self.assertEqual(proposed.state, "proposed")
        with self.assertRaises(OrchestrationError):
            s.engine.review("A", proposed.revision, "ai")

    def test_orch_d01_cycle(self):
        self.scheduler([task("A"), task("B", deps=["A"])])
        with self.assertRaises(OrchestrationError):
            self.scheduler([task("A", deps=["B"]), task("B", deps=["A"])])

    def test_orch_d02_independent(self):
        s = self.scheduler([task("A"), task("B", deps=["A"]), task("C")])
        a = s.dispatch(0)["leases"][0]
        s.finish("A", a.revision, a.leaseToken, 1, "fatal", actual_cost=1)
        self.assertEqual([x.id for x in s.dispatch(2)["leases"]], ["C"])

    def test_orch_d03_expired_lease_rejected(self):
        s = self.scheduler([task("A")])
        a = s.dispatch(0)["leases"][0]
        with self.assertRaises(OrchestrationError):
            s.finish("A", a.revision, a.leaseToken, 121, "ok", actual_cost=1, outputs=["late"])
        self.assertEqual(s.expire(121), ("A",))

    def test_orch_d04_retry_limit(self):
        s = self.scheduler([replace(task("A"), attemptPolicy={"maxAttempts": 1})])
        a = s.dispatch(0)["leases"][0]
        done = s.finish("A", a.revision, a.leaseToken, 1, "malformed", actual_cost=1)
        self.assertEqual(done.state, "failed")
        self.assertFalse(s.dispatch(2)["leases"])

    def test_orch_d05_budget_partial(self):
        s = self.scheduler([task("A")], budget=0)
        self.assertEqual(s.dispatch(0)["status"], "partial")
        self.assertEqual(s.engine.get("A").state, "queued")

    def test_orch_d06_independent_context(self):
        self.scheduler([task("A"), task("C", "counter_reviewer")])
        with self.assertRaises(OrchestrationError):
            self.scheduler([task("A"), task("V", "validator", ["A"]), task("C", "counter_reviewer", ["V"])])

    def test_orch_d07_human_authority(self):
        s = self.scheduler([task("A")])
        a = s.dispatch(0)["leases"][0]
        p = s.finish("A", a.revision, a.leaseToken, 1, "ok", actual_cost=1, outputs=["draft"])
        with self.assertRaises(OrchestrationError):
            s.engine.review("A", p.revision, "ai")
        self.assertEqual(s.engine.review("A", p.revision, "human").state, "reviewed")

    def test_orch_d08_stale(self):
        s = self.scheduler([task("A")])
        a = s.engine.get("A")
        self.assertEqual(s.engine.mark_stale("A", a.revision, "v2").state, "stale")
        self.assertFalse(s.dispatch(0)["leases"])
