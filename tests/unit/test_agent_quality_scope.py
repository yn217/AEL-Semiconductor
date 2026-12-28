import unittest
from dataclasses import replace

from sael.ai.agent_orchestration import AgentTask, Budget, Orchestrator, OrchestrationError, SchedulerConfig
from sael.ai.agent_scheduler import Scheduler
from sael.source import model_loader as ml
from sael.ai.ai_quality_experiment_contract import gold_digest, guarded_context


def task(**changes):
    base = AgentTask("C", role="counter_reviewer", taskKind="review", targetKey="T",
                     inputDigest="v1", contextManifestRef="ctx", budgetRef="budget",
                     attemptPolicy={"maxAttempts": 2}, cost=1)
    return replace(base, **changes)


def gold():
    result = dict(kind="GoldSet", id="gold-1", version="1", snapshotId="S", profileId="P",
                  split="evaluation", reviewerRefs=["reviewer"], digest="sha256:" + "a" * 64,
                  cases=[dict(id="case-1", targetKey="fifo/full", authorRef="author", sourceRefs=["src"],
                              label="defined", normalControl=False, requiredAnchors=[dict(anchorRef="anchor-1",
                              role="condition", expectation="full rejects")], alternatives=[],
                              forbiddenCandidates=[], faultInjection=None, disagreements=[])])
    result["digest"] = gold_digest(result)
    return result


class AgentQualityScope(unittest.TestCase):
    def test_task_policy_and_results_are_isolated(self):
        t = task()
        engine = Orchestrator()
        engine.add_tasks([t])
        t.attemptPolicy["maxAttempts"] = 99
        engine.get("C").attemptPolicy["maxAttempts"] = 99
        lease = engine.acquire("C", 0, "token", 0, 10)
        lease.attemptPolicy["maxAttempts"] = 99
        outputs = [{"id": "draft"}]
        result = engine.commit("C", lease.revision, "token", 1, "proposed", outputRefs=outputs)
        outputs[0]["id"] = "changed"
        result.outputRefs[0]["id"] = "changed again"
        self.assertEqual(engine.get("C").attemptPolicy["maxAttempts"], 2)
        self.assertEqual(engine.get("C").outputRefs[0]["id"], "draft")

    def test_invalid_scheduling_fields_rejected(self):
        for bad in (dict(cost=-1), dict(cost=True), dict(priority=True), dict(registered_at=float("nan")),
                    dict(leaseToken="forged"), dict(outputRefs=("forged",))):
            with self.assertRaises(OrchestrationError):
                Orchestrator().add_tasks([task(**bad)])

    def test_context_requires_current_resolvable_evidence(self):
        engine = Orchestrator()
        engine.add_tasks([task()])
        scheduler = Scheduler(engine, Budget(10), SchedulerConfig(priority_order="high_first"))
        manifest = dict(id="ctx", targetKey="T", inputDigest="v1", inputs={"source": ["src"]})
        self.assertEqual(scheduler.materialize_context("C", manifest)["referenceStatus"], "unknown")
        resolved = scheduler.materialize_context("C", manifest, resolve_ref=lambda ref: dict(id=ref, inputDigest="v1"))
        self.assertEqual(resolved["referenceStatus"], "resolved")
        for kwargs in (dict(resolve_ref=lambda ref: None), dict(current_digest="v0")):
            with self.assertRaises(OrchestrationError):
                scheduler.materialize_context("C", manifest, **kwargs)
        with self.assertRaises(OrchestrationError):
            scheduler.materialize_context("C", dict(manifest, inputs={"source": ["src"], "target": ["other"]}))
        engine.mark_stale("C", 0, "v2")
        with self.assertRaises(OrchestrationError):
            scheduler.materialize_context("C", manifest)

    def test_role_input_evidence_required(self):
        engine = Orchestrator()
        engine.add_tasks([task(role="author")])
        scheduler = Scheduler(engine, Budget(10), SchedulerConfig(priority_order="high_first"))
        manifest = dict(id="ctx", targetKey="T", inputDigest="v1", inputs={"evidence": ["src"]})
        with self.assertRaises(OrchestrationError):
            scheduler.materialize_context("C", manifest)
        scheduler.materialize_context("C", dict(manifest, inputs={"evidence": ["src"], "chapter_plan": ["plan"]}))

    def test_nested_gold_leak_and_seal(self):
        g = gold()
        safe = {"source": ["ordinary text"]}
        self.assertEqual(ml.build_model_context(g, iter([safe])), [safe])
        for leak in ({"nested": [{"value": "contains full rejects"}]}, {"anchor-1": "text"}):
            self.assertEqual(ml.gold_context_leaks(g, [leak]), [leak])
            with self.assertRaises(ValueError):
                ml.build_model_context(g, [leak])
        g["cases"][0]["requiredAnchors"][0]["expectation"] = "tampered"
        with self.assertRaises(ValueError):
            guarded_context(g, safe, purpose="generation")

    def test_trials_and_comparability(self):
        base = dict(baselineKind="A", goldDigest="g", modelVersion="m", templateDigest="t",
                    retrievalDigest="r", policyDigest="p", limits={}, repeatCount=3, seed=1, temperature=0.1)
        other = dict(base, baselineKind="B")
        self.assertEqual(ml.compare_experiments([base, other]), "comparable")
        for field, value in (("seed", 2), ("temperature", 0.2), ("repeatCount", 4)):
            self.assertEqual(ml.compare_experiments([base, dict(other, **{field: value})]), "unknown")
        self.assertEqual(ml.trial_report(base, iter(["completed"]))["distribution"]["not_run"], 2)
        for count in (0, -1, True):
            with self.assertRaises(ValueError):
                ml.trial_distribution([], count)
