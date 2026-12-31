import hashlib
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sael.ai.task_router import ContextSlice, TaskRequest, TaskRouter, ProviderSpec
from sael.ai.ai_policy_gate import policy_digest, PolicyApprovalAuthority
from sael.ai.ai_task_dispatch_recovery import RtlRecoveryJournal


class FakeProvider:
    provider_id, model_id, is_local = "FAKE", "model-v1", True

    def __init__(self):
        self.calls = 0
        self.fail = False

    def generate(self, task, materialized):
        self.calls += 1
        if self.fail:
            raise RuntimeError("simulated lost response")
        return {"candidate": self.calls}


class RtlRecoveryCandidateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "journal.sqlite"
        digest = hashlib.sha256(b"x").hexdigest()
        refs = tuple(ContextSlice("ART-RTL", f"RANGE-{i}", i, i + 1, digest) for i in range(3))
        self.task = TaskRequest("TASK-R", "propose_rtl_links", "IP-FIFO", "snap", "default", refs)
        spec = ProviderSpec("FAKE", "model-v1", frozenset({"propose_rtl_links"}), 1, frozenset({"internal"}), is_local=True)
        self.plan = TaskRouter(large_context_threshold=100, envelope_reserve=0).plan(self.task, [spec])
        self.versions = {"FAKE": "v1"}
        self.model = SimpleNamespace(snapshot_id="snap", profile="default")
        self.provider = FakeProvider()
        self.policy = dict(approved=True, approvedBy="reviewer", projectRef="IP-FIFO", revision=1,
                           requiredObligationIds=[], obligations=[], noRequiredChecks=True)
        self.policy["policyDigest"] = policy_digest(self.policy)
        self.provider.policy_approval_authority = PolicyApprovalAuthority([dict(
            approved=True, authorityRef="fixture-host", approvalRef="fixture-approval", reviewer="reviewer",
            projectRef="IP-FIFO", revision=1, policyDigest=self.policy["policyDigest"])])

    def journal(self, versions=None):
        return RtlRecoveryJournal(self.path, self.task, self.plan, versions or self.versions)

    def run_job(self, journal, **kwargs):
        # Exercise real routing, materialization and policy; candidate validation is isolated here.
        with patch("sael.ai.task_router.validate_rtl_response", side_effect=lambda *args: args[-1]):
            return journal.run_pending(self.model, self.task, {"FAKE": self.provider}, lambda _: b"x",
                                       provider_versions=self.versions, ai_policy=self.policy, **kwargs)

    def test_restart_runs_only_remaining_and_rejects_changed_version(self):
        journal = self.journal()
        self.assertEqual(len(self.plan.assignments), 3)
        result = self.run_job(journal, cancelled=lambda: len(journal.progress()["committed"]) >= 1)
        self.assertEqual((len(result["committed"]), len(result["pending"])), (1, 2))
        with self.assertRaisesRegex(ValueError, "stale"):
            self.journal({"FAKE": "v2"})
        result = self.run_job(self.journal())
        self.assertEqual((len(result["committed"]), self.provider.calls), (3, 3))
        self.run_job(self.journal())
        self.assertEqual(self.provider.calls, 3)

    def test_uncertain_dispatch_needs_explicit_retry_and_old_token_cannot_commit(self):
        journal = self.journal()
        self.provider.fail = True
        with self.assertRaises(RuntimeError):
            self.run_job(journal)
        self.assertEqual(self.journal().progress()["uncertain"], [0])
        with sqlite3.connect(self.path) as db:
            old_token = db.execute("SELECT token FROM recovery_routes WHERE idx=0").fetchone()[0]
        with self.assertRaises(ValueError):
            journal.retry_uncertain(0)
        journal.retry_uncertain(0, authorized=True, reason="operator accepted repeat-call risk")
        token = journal.claim(0)
        with self.assertRaises(ValueError):
            journal.commit(0, old_token, {"candidate": 1})
        self.assertEqual(journal.commit(0, token, {"candidate": 1}), "committed")
        self.assertEqual(journal.commit(0, token, {"candidate": 1}), "duplicate_ack")
        with self.assertRaises(ValueError):
            journal.commit(0, token, {"candidate": 2})

    def test_stale_snapshot_and_unapproved_policy_do_not_dispatch(self):
        journal = self.journal()
        self.model.snapshot_id = "new"
        with self.assertRaisesRegex(ValueError, "stale"):
            self.run_job(journal)
        self.model.snapshot_id = "snap"
        self.policy = None
        with self.assertRaises(Exception):
            self.run_job(journal)
        self.assertEqual(self.provider.calls, 0)
        self.assertEqual(journal.progress()["uncertain"], [])

    def test_partial_receipt_is_not_reported_as_completed_search(self):
        journal = self.journal()
        token = journal.claim(0)
        journal.commit(0, token, dict(status="proposed", proposals=[{"id": "candidate"}],
                                     unresolved=[{"reason": "missing evidence"}],
                                     unprocessedRanges=[], diagnostics=[]))
        token = journal.claim(1)
        journal.commit(1, token, dict(status="proposed", proposals=[{"id": "candidate-2"}],
                                     unresolved=[], unprocessedRanges=[], diagnostics=[]))
        progress = self.journal().progress()
        self.assertEqual(progress["needsReview"], [0])
        self.assertEqual(progress["pending"], [2])
        self.assertEqual(set(progress["committed"]), {0, 1})


if __name__ == "__main__":
    unittest.main()

