import json
import unittest

from agent_orchestration import AgentTask, Budget, Dependency, Orchestrator, OrchestrationError, SchedulerConfig
from agent_scheduler import Scheduler


def task(key, role="author", deps=(), cost=2):
    return AgentTask(key, role=role, taskKind="review", targetKey="T", inputDigest="D",
                     contextManifestRef="ctx", attemptPolicy={"maxAttempts": 2}, budgetRef="B",
                     dependencies=tuple(Dependency(d) for d in deps), cost=cost)


class SchedulerTests(unittest.TestCase):
    def test_pause_preserves_running_and_requires_current_inputs_to_resume(self):
        engine = Orchestrator()
        engine.add_tasks([task("A"), task("B")])
        scheduler = Scheduler(engine, Budget(10), SchedulerConfig(workers=1, priority_order="high_first"))
        lease = scheduler.dispatch(0)["leases"][0]
        self.assertEqual(scheduler.pause()["running"], ["A"])
        scheduler.finish("A", lease.revision, lease.leaseToken, 1, "fatal", actual_cost=0)
        restored, _, _ = Scheduler.restore(json.loads(json.dumps(scheduler.checkpoint({}, None))))
        self.assertEqual(restored.dispatch(2)["status"], "paused")
        with self.assertRaises(OrchestrationError):
            restored.resume({"B": "changed"})
        self.assertEqual(restored.dispatch(2)["status"], "paused")
        restored.resume({"B": "D"})
        self.assertEqual(restored.dispatch(2)["leases"][0].id, "B")

    def test_heartbeat_fences_old_revision_and_expired_workers(self):
        engine = Orchestrator()
        engine.add_tasks([task("A")])
        scheduler = Scheduler(engine, Budget(5), SchedulerConfig(priority_order="high_first", timeout_s=10))
        lease = scheduler.dispatch(0)["leases"][0]
        renewed = scheduler.heartbeat("A", lease.revision, lease.leaseToken, 5)
        self.assertEqual((renewed.leaseUntil, renewed.attempts), (15, 1))
        with self.assertRaises(OrchestrationError):
            scheduler.finish("A", lease.revision, lease.leaseToken, 6, "fatal", actual_cost=0)
        with self.assertRaises(OrchestrationError):
            scheduler.heartbeat("A", renewed.revision, "wrong", 6)
        with self.assertRaises(OrchestrationError):
            scheduler.heartbeat("A", renewed.revision, renewed.leaseToken, 16)
        with self.assertRaises(OrchestrationError):
            engine.renew_lease("A", renewed.revision, renewed.leaseToken, 6, float("inf"))
        self.assertEqual(scheduler.finish("A", renewed.revision, renewed.leaseToken, 14,
                                          "fatal", actual_cost=0).state, "failed")

    def test_context_rejects_peer_outputs_and_wrong_versions(self):
        engine = Orchestrator()
        engine.add_tasks([task("C", "counter_reviewer")])
        scheduler = Scheduler(engine, Budget(5), SchedulerConfig(priority_order="high_first"))
        manifest = dict(id="ctx", targetKey="T", inputDigest="D",
                        inputs={"source": ["S"], "target": ["T"]}, outputs=["independent_finding"])
        self.assertEqual(scheduler.materialize_context("C", manifest)["inputs"]["source"], ["S"])
        with self.assertRaises(OrchestrationError):
            scheduler.materialize_context("C", dict(manifest, inputDigest="other"))
        with self.assertRaises(OrchestrationError):
            scheduler.materialize_context("C", dict(manifest, inputs={"first_conclusion": ["G"]}))

    def test_indirect_peer_leak_is_rejected(self):
        engine = Orchestrator()
        with self.assertRaises(OrchestrationError):
            engine.add_tasks([task("A"), task("V", "validator", ["A"]),
                              task("C", "counter_reviewer", ["V"])])
        self.assertEqual(engine.ready(), ())

    def test_reserve_retry_backoff_and_resume(self):
        engine = Orchestrator()
        engine.add_tasks([task("A"), task("B", cost=10)])
        scheduler = Scheduler(engine, Budget(5), SchedulerConfig(priority_order="high_first",
                              backoff_base_s=2, backoff_cap_s=8))
        dispatched = scheduler.dispatch(0)
        self.assertEqual(dispatched["status"], "partial")
        lease = dispatched["leases"][0]
        result = scheduler.finish("A", lease.revision, lease.leaseToken, 1, "rate_limited", actual_cost=1)
        self.assertEqual(result.state, "queued")
        self.assertFalse(scheduler.dispatch(2)["leases"])
        state = json.loads(json.dumps(scheduler.checkpoint({"artifact": "ref"}, "cursor")))
        restored, artifacts, cursor = Scheduler.restore(state)
        self.assertEqual((artifacts, cursor), ({"artifact": "ref"}, "cursor"))
        self.assertEqual(restored.dispatch(3)["leases"][0].id, "A")

    def test_failed_dependency_blocks_only_downstream(self):
        engine = Orchestrator()
        engine.add_tasks([task("A"), task("B", deps=["A"]), task("C")])
        scheduler = Scheduler(engine, Budget(20), SchedulerConfig(workers=1, priority_order="high_first"))
        lease = scheduler.dispatch(0)["leases"][0]
        scheduler.finish("A", lease.revision, lease.leaseToken, 1, "fatal", actual_cost=2)
        self.assertEqual(scheduler.dispatch(2)["leases"][0].id, "C")
        self.assertEqual(engine.get("B").reason, "dependency_failed")
