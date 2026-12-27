"""Pattern AI task: route, validate, review explicitly, and save draft only."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import time
import unittest
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import model_loader
import reviews
import serve
import task_router
from task_router import ProviderSpec
from ai_policy_gate import policy_digest
from source_index import Changed


def approved_offline_policy():
    body = dict(approved=True, approvedBy="offline-fixture", policyDigest="sha256:offline-fixture",
                requiredObligationIds=[], noRequiredChecks=True, obligations=[])
    body["policyDigest"] = policy_digest(body)
    return body


class LocalPatternProvider:
    provider_id = "MODEL-B"
    model_id = "Local-Pattern-Fixture"
    is_local = True

    def generate(self, task, assignment):
        context = json.loads(assignment.contexts[0][1].decode("utf-8"))
        requirement = context["requirements"][0]
        obligation = requirement["obligations"][0]
        return {"taskId": task.task_id, "snapshotId": task.snapshot_id,
                "profileId": task.profile_id, "templateVersion": "local-pattern-test-v1",
                "generatedAt": "2026-12-16T10:00:00Z", "unresolved": [],
                "candidates": [{
                    "title": "Accepted transaction sequence",
                    "description": "Exercise one accepted transaction and observe the response.",
                    "requirements": [requirement["requirementId"]],
                    "viewpoints": [obligation["viewpoint"]], "method": "simulation",
                    "preconditions": [],
                    "stimulus": [{"id": "ST-AI-01", "event": "posedge clk", "repeat": 1,
                                  "action": "Issue one legal transaction and observe its response."}],
                    "expected": [{"id": "CP-AI-01", "stimulusRef": "ST-AI-01",
                                  "timing": "After the accepted transaction", "expected": "The specified response is observed.",
                                  "observables": ["rd_valid"],
                                  "obligationRefs": [obligation["obligationId"]]}]}]}


class PatternTaskTests(unittest.TestCase):
    def test_shared_index_survives_owner_cancellation(self):
        entered, release, cancel = Event(), Event(), Event()

        class Obligations:
            def __iter__(self):
                if not entered.is_set():
                    entered.set()
                    if not release.wait(5):
                        raise RuntimeError('test timeout')
                return iter([dict(profileId='default', applicability='applicable', requirementId='REQ-1')])

        model = SimpleNamespace(profile='default', by_kind={'VerificationObligation': Obligations()})
        with ThreadPoolExecutor(max_workers=2) as pool:
            owner = pool.submit(task_router._pattern_context_index, model, cancel)
            self.assertTrue(entered.wait(5))
            waiter = pool.submit(task_router._pattern_context_index, model)
            cancel.set()
            release.set()
            with self.assertRaises(task_router.source_index.IndexCancelled):
                owner.result(timeout=5)
            obligations, patterns = waiter.result(timeout=5)
        self.assertEqual(len(obligations['REQ-1']), 1)
        self.assertEqual(patterns, {})
        self.assertIs(task_router._pattern_context_index(model)[0], obligations)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = shutil.copytree(ROOT / "examples/sync_fifo", Path(self.tmp.name) / "fixture",
                                       ignore=shutil.ignore_patterns(".sael-cache"))
        self.provider = LocalPatternProvider()
        self.server = SimpleNamespace(project=self.project, profile=None,
            task_providers=(ProviderSpec("MODEL-B", self.provider.model_id,
                frozenset({"propose_pattern"}), 500_000, frozenset({"internal"}), is_local=True),),
            task_adapters={"MODEL-B": self.provider}, external_send_enabled=False,
            ai_work_policy=approved_offline_policy())
        self.state = serve.State(self.server)
        self.model = model_loader.load(self.project)
        self.state.versions = (self.model,)

    def test_candidate_requires_reason_and_explicit_confirmation_then_stays_draft(self):
        plan = self.state.plan_pattern_task({"snapshotId": self.model.snapshot_id,
            "requirementIds": ["REQ-FIFO-001"], "externalAllowed": False})
        self.assertEqual(plan["status"], "queued")
        self.assertEqual(plan["assignments"][0]["providerId"], "MODEL-B")
        accepted = self.state.execute_pattern_task({"taskId": plan["taskId"],
                                                     "snapshotId": plan["snapshotId"]})
        for _ in range(200):
            job = self.state.task_job(accepted["jobId"], plan["snapshotId"])
            if job["state"] in {"completed", "failed"}:
                break
            time.sleep(0.01)
        self.assertEqual(job["state"], "completed", job["diagnostics"])
        candidate = job["data"]["proposals"][0]
        self.assertEqual(candidate["lifecycle"], "draft")
        self.assertFalse((self.project / ".sael/patterns" / (candidate["id"] + ".json")).exists())
        # A fresh write envelope must not make an old embedded candidate current.
        for field in ("snapshotId", "profileId"):
            stale = deepcopy(candidate)
            stale["extensions"]["aiProposal"][field] = "old-version"
            with self.assertRaises(reviews.Conflict):
                reviews.write(self.project, self.model, "/api/v1/pattern-proposals", dict(
                    expectedSnapshotId=self.model.snapshot_id, profileId=self.model.profile,
                    record=stale, reason="Review candidate"))
        incomplete = deepcopy(candidate)
        del incomplete["extensions"]["aiProposal"]["inputDigest"]
        with self.assertRaises(ValueError):
            reviews.write(self.project, self.model, "/api/v1/pattern-proposals", dict(
                expectedSnapshotId=self.model.snapshot_id, profileId=self.model.profile,
                record=incomplete, reason="Review candidate"))
        self.assertFalse((self.project / ".saelp/patterns" / (candidate["id"] + ".json")).exists())
        with self.assertRaises(ValueError):
            self.state.save_pattern_candidate({"taskId": plan["taskId"],
                "snapshotId": plan["snapshotId"], "patternId": candidate["id"], "reason": " "})
        saved = self.state.save_pattern_candidate({"taskId": plan["taskId"],
            "snapshotId": plan["snapshotId"], "patternId": candidate["id"],
            "reason": "確認したcheckpointと要求条件が整合することを確認した"})
        self.assertEqual(saved["data"]["recordId"], candidate["id"])
        reloaded = model_loader.load(self.project)
        stored = reloaded.records[candidate["id"]]
        self.assertEqual(stored["lifecycle"], "draft")
        self.assertEqual(stored["extensions"]["candidateReview"]["reason"],
                         "確認したcheckpointと要求条件が整合することを確認した")
        window = serve.BrowseIndex(list(serve.display_records(reloaded))).window("REQ-FIFO-001")
        self.assertIn(candidate["id"], {item["id"] for item in window["records"]})
        self.assertFalse(reloaded.by_kind["Review"][-1:] and
                         reloaded.by_kind["Review"][-1]["targetId"] == candidate["id"])

    def wait_for_job(self, job_id, snapshot_id, wanted):
        for _ in range(1000):
            job = self.state.task_job(job_id, snapshot_id)
            if job["state"] in wanted:
                return job
            time.sleep(0.01)
        self.fail(job["state"])

    def test_candidate_cannot_be_approved_twice_after_cancel_and_resume(self):
        directory = self.project / ".sael/obligations"
        template = json.loads((directory / "OB-001-01-01.json").read_text(encoding="utf8"))
        for index in range(120):
            item = dict(template, id=f"OB-SYN-{index:03}", condition=f"Synthetic recovery case {index}")
            (directory / (item["id"] + ".json")).write_text(json.dumps(item, ensure_ascii=False), encoding="utf8")
        self.model = self.state.publish(model_loader.load(self.project))
        plan = self.state.plan_pattern_task({"snapshotId": self.model.snapshot_id,
            "requirementIds": ["REQ-FIFO-001"], "externalAllowed": False})
        self.assertGreater(len(plan["assignments"]), 1)
        entered, release = Event(), Event()
        generate = self.provider.generate
        def held(task, assignment):
            if not entered.is_set():
                entered.set()
                release.wait(5)
            return generate(task, assignment)
        self.provider.generate = held
        self.addCleanup(delattr, self.provider, "generate")
        accepted = self.state.execute_pattern_task({"taskId": plan["taskId"], "snapshotId": plan["snapshotId"]})
        job_id = accepted["jobId"]
        self.assertTrue(entered.wait(5))
        self.state.cancel_pattern_job(job_id, plan["snapshotId"])
        release.set()
        canceled = self.wait_for_job(job_id, plan["snapshotId"], {"canceled", "completed", "failed"})
        self.assertEqual(canceled["state"], "canceled")
        self.state.resume_pattern_job(job_id, plan["snapshotId"])
        job = self.wait_for_job(job_id, plan["snapshotId"], {"completed", "failed"})
        self.assertEqual(job["state"], "completed", job["diagnostics"])
        self.assertEqual(job["data"]["remainingAssignmentCount"], 0)
        candidate = job["data"]["proposals"][0]
        body = {"taskId": plan["taskId"], "snapshotId": plan["snapshotId"], "patternId": candidate["id"],
                "reason": "中断と再開を経ても同じ候補を一度だけ承認する"}
        self.state.save_pattern_candidate(body)
        approved = model_loader.load(self.project)
        reviews_before = len(approved.by_kind["Review"])
        with self.assertRaises(Changed):
            self.state.save_pattern_candidate(body)
        self.assertEqual(len(model_loader.load(self.project).by_kind["Review"]), reviews_before)


if __name__ == "__main__":
    unittest.main()
