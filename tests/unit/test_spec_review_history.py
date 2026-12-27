import tempfile
import unittest
import uuid
from pathlib import Path

from sael.review import spec_review_store as store
from sael.source.model_loader import load


class SpecReviewHistoryTest(unittest.TestCase):
    def test_correction_appends_and_requires_reason_and_current_version(self):
        model = load("examples/sync_fifo")
        with tempfile.TemporaryDirectory() as directory:
            model.root = Path(directory)
            ob = store.page(model, "source_quality")["items"][0]["obligation"]
            payload = dict(snapshotId=model.snapshot_id, profileId=model.profile,
                targetId=ob["targetId"], targetDigest=ob["targetDigest"],
                kind=ob["reviewKind"], version=0, action="hold", reason="Check source",
                approvedScope=None, key=str(uuid.uuid4()), confirmed=True)
            store.write(model, payload, "reviewer")
            correction = dict(payload, version=1, correctionOf=1, action="reject",
                              reason="Source contradicts extraction", key=str(uuid.uuid4()))
            with self.assertRaises(ValueError):
                store.write(model, dict(correction, reason=""), "reviewer")
            result = store.write(model, correction, "reviewer")
            self.assertEqual(result["correctionOf"], 1)
            self.assertEqual(store.write(model, correction, "reviewer"), result)
            with self.assertRaises(ValueError):
                store.write(model, dict(correction, key=str(uuid.uuid4())), "reviewer")
            history = store.history(model, ob["targetId"], ob["reviewKind"], ob["targetDigest"])
            self.assertEqual([item["version"] for item in history["items"]], [2, 1])
            older = store.history(model, ob["targetId"], ob["reviewKind"], ob["targetDigest"], before=2)
            self.assertEqual(older["items"][0]["reason"], "Check source")
            with self.assertRaises(ValueError):
                store.history(model, ob["targetId"], ob["reviewKind"], "wrong")
