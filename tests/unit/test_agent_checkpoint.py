import json
import unittest

from sael.ai.agent_orchestration import AgentTask, Dependency, Orchestrator, OrchestrationError


def task(name, **kw):
    return AgentTask(id=name, role="author", taskKind="draft", targetKey="T",
                     inputDigest="D", contextManifestRef="M", budgetRef="B",
                     attemptPolicy={"maxAttempts": 2}, **kw)


class AgentCheckpointTests(unittest.TestCase):
    def test_restore_preserves_log_and_rejects_old_lease(self):
        o = Orchestrator()
        o.add_tasks([task("A"), task("B", dependencies=(Dependency("A", "reviewed"),))])
        running = o.acquire("A", 0, "old", 0, 10)
        restored = Orchestrator.restore(json.loads(json.dumps(o.checkpoint())))
        self.assertEqual(restored.get("A").state, "queued")
        self.assertEqual(restored.attempt_log()[0]["event"], "acquired")
        self.assertEqual(restored.attempt_log()[-1]["event"], "lease_lost")
        with self.assertRaises(OrchestrationError):
            restored.commit("A", running.revision, "old", 1, "proposed", outputRefs=["x"])
        self.assertFalse(restored.dependency_satisfied("B"))

    def test_reviewed_dependency_requires_output(self):
        o = Orchestrator()
        o.add_tasks([task("A"), task("B", dependencies=(Dependency("A", "reviewed"),))])
        running = o.acquire("A", 0, "lease", 0, 10)
        result = o.commit("A", running.revision, "lease", 1, "proposed", outputRefs=["artifact"])
        self.assertFalse(o.dependency_satisfied("B"))
        o.review("A", result.revision, "human")
        self.assertTrue(o.dependency_satisfied("B"))
        checkpoint = o.checkpoint()
        checkpoint["tasks"][0]["outputRefs"] = []
        self.assertFalse(Orchestrator.restore(checkpoint).dependency_satisfied("B"))
