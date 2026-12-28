import copy
import json
import unittest

from sael.ai.agent_orchestration import AgentTask, Budget, Dependency, Orchestrator, OrchestrationError, SchedulerConfig
from sael.ai.agent_scheduler import Scheduler


def task(key, *, priority=0, registered=0, deps=(), attempts=5):
    return AgentTask(key, role="author", taskKind="draft", targetKey="T", inputDigest="D",
                     contextManifestRef="ctx", attemptPolicy={"maxAttempts": attempts}, budgetRef="B",
                     priority=priority, registered_at=registered, cost=2,
                     dependencies=tuple(Dependency(d) for d in deps))


def scheduler(tasks, budget=20, **config):
    engine = Orchestrator()
    engine.add_tasks(tasks)
    return Scheduler(engine, Budget(budget), SchedulerConfig(**config))


class SchedulerBoundaryTests(unittest.TestCase):
    def test_order_aging_budget_and_unknown_priority(self):
        tasks = [task("B", priority=2, registered=1), task("A", priority=2, registered=1),
                 task("C", priority=1, registered=0), task("D", priority=3, deps=("A",))]
        s = scheduler(tasks, budget=2, workers=2, priority_order="high_first", aging_after_s=5)
        result = s.dispatch(10)
        self.assertEqual([t.id for t in result["leases"]], ["A"])
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["agingCandidates"], ["A", "B", "C"])
        self.assertEqual(result["budgetBlocked"], ["B", "C"])
        unknown = scheduler([task("A")]).dispatch(0)
        self.assertEqual((unknown["status"], unknown["leases"]), ("unknown", []))

    def test_expiration_charges_reservation_and_respects_retry_limit(self):
        s = scheduler([task("A", attempts=5), task("B")], budget=10, workers=1,
                      timeout_s=2, max_retries=0, priority_order="high_first")
        first = s.dispatch(0)["leases"][0]
        second = s.dispatch(3)["leases"][0]
        self.assertEqual((first.id, second.id), ("A", "B"))
        self.assertEqual(s.engine.get("A").reason, "retry_limit")
        self.assertEqual(s.budget.remaining, 6)
        with self.assertRaises(OrchestrationError):
            s.finish("A", first.revision, first.leaseToken, 3, "ok", actual_cost=1, outputs=["old"])

    def test_rate_limit_backoff_and_malformed_retry_are_bounded(self):
        s = scheduler([task("A")], budget=20, workers=1, max_retries=2, priority_order="high_first",
                      backoff_base_s=3, backoff_cap_s=4)
        lease = s.dispatch(0)["leases"][0]
        s.finish("A", lease.revision, lease.leaseToken, 1, "rate_limited", actual_cost=1)
        self.assertEqual(s.dispatch(3)["leases"], [])
        lease = s.dispatch(4)["leases"][0]
        s.finish("A", lease.revision, lease.leaseToken, 5, "malformed", actual_cost=1)
        lease = s.dispatch(5)["leases"][0]
        result = s.finish("A", lease.revision, lease.leaseToken, 6, "malformed", actual_cost=1)
        self.assertEqual((result.state, result.reason), ("failed", "retry_limit"))
        self.assertEqual(s.dispatch(10)["leases"], [])

    def test_checkpoint_revokes_leases_and_rejects_bad_reservations(self):
        s = scheduler([task("A"), task("B")], budget=10, workers=1, priority_order="high_first")
        lease = s.dispatch(0)["leases"][0]
        data = json.loads(json.dumps(s.checkpoint({"A": "artifact"}, "cursor")))
        restored, artifacts, cursor = Scheduler.restore(data)
        self.assertEqual((artifacts, cursor, restored.budget.remaining), ({"A": "artifact"}, "cursor", 8))
        self.assertEqual(restored.engine.get("A").state, "queued")
        with self.assertRaises(OrchestrationError):
            restored.engine.commit("A", lease.revision, lease.leaseToken, 1, "proposed", outputRefs=["bad"])
        bad = copy.deepcopy(data)
        bad["held"] = {}
        with self.assertRaises(ValueError):
            Scheduler.restore(bad)

    def test_context_never_grants_model_tools_and_bad_configuration_fails(self):
        s = scheduler([task("A")], priority_order="high_first")
        manifest = dict(id="ctx", targetKey="T", inputDigest="D", inputs={"evidence": ["S"], "chapter_plan": ["P"]},
                        outputs=["requirement_draft"])
        self.assertEqual(s.materialize_context("A", manifest)["targetKey"], "T")
        for cap in ("shell", "canonical_write", "external_exec", "unknown"):
            with self.assertRaises(OrchestrationError):
                s.materialize_context("A", manifest, capabilities=[cap])
        for cfg in (dict(workers=0), dict(max_retries=-1), dict(timeout_s=0), dict(backoff_base_s=float("nan"))):
            with self.assertRaises(ValueError):
                scheduler([], **cfg)
        with self.assertRaises(ValueError):
            s.dispatch(float("inf"))


if __name__ == "__main__":
    unittest.main()
