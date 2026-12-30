"""docs/85 §5 and §7.4 acceptance: paired cases against the actual scheduler."""
import tests  # checkout bootstrap
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from sael.ai.agent_orchestration import AgentTask, Budget, Dependency, Orchestrator, OrchestrationError, SchedulerConfig
from sael.ai.agent_scheduler import Scheduler


def task(key, role="author", deps=()):
    return AgentTask(id=key, role=role, taskKind="draft", targetKey="T", inputDigest="v1",
                     contextManifestRef="ctx", budgetRef="budget", cost=1,
                     attemptPolicy={"maxAttempts": 2}, dependencies=tuple(Dependency(d) for d in deps))


def scheduler(tasks, budget=10):
    engine = Orchestrator()
    engine.add_tasks(tasks)
    return Scheduler(engine, Budget(budget), SchedulerConfig(workers=1, priority_order="high_first"))


def dispatch(s, now=0):
    return s.dispatch(now)["leases"][0]


def finish(s, lease, outcome="ok", now=1):
    return s.finish(lease.id, lease.revision, lease.leaseToken, now, outcome,
                    actual_cost=1, outputs=["draft"] if outcome == "ok" else [])


def manifest():
    return dict(id="ctx", targetKey="T", inputDigest="v1",
                inputs={"source": ["SPEC-1"], "target": ["T"]}, outputs=["independent_finding"])


class OrchestrationAcceptance527(unittest.TestCase):
    def test_ai85_01_blocked_independent_and_expired_lease(self):
        s = scheduler([task("A"), task("B", deps=["A"]), task("C")])
        finish(s, dispatch(s), "insufficient_evidence")
        self.assertEqual(dispatch(s, 2).id, "C")
        self.assertEqual(s.engine.get("B").state, "blocked")
        s = scheduler([task("A")])
        old = dispatch(s)
        self.assertEqual(s.expire(121), ("A",))
        new = dispatch(s, 122)
        with self.assertRaises(OrchestrationError):
            finish(s, old, now=123)
        self.assertEqual(finish(s, new, now=123).state, "proposed")
        self.assertEqual(len(s.engine.checkpoint()["tasks"]), 1)

    def test_ai85_02_restart_keeps_targets_and_cursor(self):
        s = scheduler([task("A"), task("B")])
        old = dispatch(s)
        checkpoint = json.loads(json.dumps(s.checkpoint({"draft": "ref"}, "cursor-2")))
        restored, artifacts, cursor = Scheduler.restore(checkpoint)
        self.assertEqual((artifacts, cursor), ({"draft": "ref"}, "cursor-2"))
        self.assertEqual(set(restored.engine.ready()), {"A", "B"})
        with self.assertRaises(OrchestrationError):
            restored.engine.commit(old.id, old.revision, old.leaseToken, 1, "proposed", outputRefs=["late"])
        self.assertEqual(finish(restored, dispatch(restored, 2), now=3).state, "proposed")

    def test_ai85_03_missing_or_stale_evidence_rejected(self):
        s = scheduler([task("C", "counter_reviewer")])
        self.assertEqual(s.materialize_context("C", manifest())["inputs"]["source"], ["SPEC-1"])
        for bad in (dict(manifest(), inputs={"source": [], "target": ["T"]}),
                    dict(manifest(), inputDigest="v0"), dict(manifest(), targetKey="other")):
            with self.assertRaises(OrchestrationError):
                s.materialize_context("C", bad)

    def test_ai85_04_candidate_requires_human_approval(self):
        s = scheduler([task("A")])
        proposed = finish(s, dispatch(s))
        self.assertEqual(proposed.state, "proposed")
        with self.assertRaises(OrchestrationError):
            s.engine.review("A", proposed.revision, "ai")
        self.assertEqual(s.engine.review("A", proposed.revision, "human").state, "reviewed")

    def test_orch_d01_cycle_rejected_atomically(self):
        self.assertEqual(set(scheduler([task("A"), task("B", deps=["A"])]).engine.ready()), {"A"})
        engine = Orchestrator()
        with self.assertRaises(OrchestrationError):
            engine.add_tasks([task("A", deps=["B"]), task("B", deps=["A"])])
        self.assertEqual(engine.ready(), ())

    def test_orch_d02_only_dependent_is_blocked(self):
        s = scheduler([task("A"), task("B", deps=["A"]), task("C")])
        finish(s, dispatch(s), "fatal")
        self.assertEqual([t.id for t in s.dispatch(2)["leases"]], ["C"])
        self.assertEqual(s.engine.get("B").state, "blocked")

    def test_orch_d03_only_current_lease_commits(self):
        s = scheduler([task("A")])
        old = dispatch(s)
        s.expire(121)
        new = dispatch(s, 122)
        with self.assertRaises(OrchestrationError):
            finish(s, old, now=123)
        self.assertEqual(finish(s, new, now=123).state, "proposed")

    def test_orch_d04_retry_limit_preserves_failure(self):
        s = scheduler([task("A")])
        self.assertEqual(finish(s, dispatch(s), "malformed").state, "queued")
        self.assertEqual(finish(s, dispatch(s, 2), "malformed", now=3).state, "failed")
        self.assertEqual(s.dispatch(4)["leases"], [])

    def test_orch_d05_budget_stops_partial_without_losing_work(self):
        self.assertEqual(len(scheduler([task("A")], budget=1).dispatch(0)["leases"]), 1)
        s = scheduler([task("A")], budget=0)
        self.assertEqual(s.dispatch(0)["status"], "partial")
        self.assertEqual(s.engine.get("A").state, "queued")

    def test_orch_d06_counter_review_excludes_first_conclusion(self):
        s = scheduler([task("A"), task("C", "counter_reviewer")])
        self.assertEqual(s.materialize_context("C", manifest())["inputs"]["source"], ["SPEC-1"])
        bad = manifest()
        bad["inputs"]["first_conclusion"] = ["A-output"]
        with self.assertRaises(OrchestrationError):
            s.materialize_context("C", bad)
        with self.assertRaises(OrchestrationError):
            scheduler([task("A"), task("C", "counter_reviewer", ["A"])])

    def test_orch_d07_nonhuman_cannot_review(self):
        s = scheduler([task("A")])
        p = finish(s, dispatch(s))
        with self.assertRaises(OrchestrationError):
            s.engine.review("A", p.revision, "validator")
        self.assertEqual(s.engine.review("A", p.revision, "human").state, "reviewed")

    def test_orch_d08_version_change_invalidates_old_worker(self):
        s = scheduler([task("A")])
        old = dispatch(s)
        with self.assertRaises(OrchestrationError):
            s.engine.mark_stale("A", old.revision, "v1")
        self.assertEqual(s.engine.mark_stale("A", old.revision, "v2").state, "stale")
        with self.assertRaises(OrchestrationError):
            s.engine.commit("A", s.engine.get("A").revision, old.leaseToken, 1, "proposed", outputRefs=["late"])
        self.assertEqual(s.dispatch(2)["leases"], [])


if __name__ == "__main__":
    unittest.main()
