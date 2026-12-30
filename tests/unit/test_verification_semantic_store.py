import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import verification_semantic_store as store


class VerificationSemanticStoreTest(unittest.TestCase):
    def test_role_restricts_judgments_and_preview(self):
        ctx = dict(snapshotId='s', profileId='p', traceId='T', traceDigest='d', reviewState='approved',
                   eligible=True, role='ASSERTION', expectationDefined=True)
        with patch.object(store, 'context', return_value=ctx):
            model = SimpleNamespace(snapshot_id='s')
            with self.assertRaisesRegex(ValueError, 'Role differs'):
                store.preview(model, 'T', 'd', 'SCOREBOARD', {}, {})
            payload = dict(snapshotId='s', profileId='p', traceId='T', traceDigest='d', aspect='timeout',
                           state='MATCH', reason='review', version=0, key='request_1234567890')
            with self.assertRaisesRegex(ValueError, 'registered role'):
                store.write(model, payload, 'reviewer')

    def test_explicit_role_preview_is_version_bound_and_never_approves(self):
        model = SimpleNamespace(snapshot_id="s1")
        with patch.object(store, "context", return_value={"traceDigest": "d"}):
            result = store.preview(model, "T", "d", "SCOREBOARD", {"oracle": "a"}, {"oracle": "b"})
            rows = {row["aspect"]: row["state"] for row in result["aspects"]}
            self.assertEqual(rows["oracle"], "MISMATCH_CANDIDATE")
            self.assertEqual(rows["latency"], "UNKNOWN")
            self.assertEqual(result["humanReview"], "UNREVIEWED")
            with self.assertRaisesRegex(ValueError, "changed"):
                store.preview(model, "T", "old", "SCOREBOARD", {}, {})
            with self.assertRaises(ValueError):
                store.preview(model, "T", "d", "SCOREBOARD", {"vacuity": 1}, {})

    def test_cas_idempotency_stale_and_approval_gate(self):
        ctx = dict(snapshotId="s1", profileId="p", traceId="T", traceDigest="d", reviewState="approved", eligible=True,
                   expectationDefined=False)
        with tempfile.TemporaryDirectory() as root, patch.object(store, "context", return_value=ctx):
            model = SimpleNamespace(root=Path(root))
            payload = dict(snapshotId="s1", profileId="p", traceId="T", traceDigest="d", aspect="oracle",
                           state="MATCH", reason="Independent expected value", version=0, key="request_1234567890")
            with self.assertRaisesRegex(ValueError, "unresolved"):
                store.write(model, payload, "reviewer")
            ctx["expectationDefined"] = True
            first = store.write(model, payload, "reviewer")
            self.assertEqual(store.write(model, payload, "reviewer"), first)
            with self.assertRaisesRegex(ValueError, "conflict"):
                store.write(model, dict(payload, key="request_2234567890"), "reviewer")
            self.assertEqual(store.read(model, "T")["judgments"]["oracle"]["state"], "MATCH")
            ctx["snapshotId"] = "s2"
            stale = store.read(model, "T")["judgments"]["oracle"]
            self.assertEqual((stale["state"], stale["freshness"]), ("UNKNOWN", "STALE"))
            ctx["reviewState"] = "proposed"
            with self.assertRaises(ValueError):
                store.write(model, dict(payload, snapshotId="s2"), "reviewer")
