import tempfile
import unittest
import uuid
from pathlib import Path

from sael.review import spec_review_store as store


class SpecReviewStoreTest(unittest.TestCase):
    def test_review_is_scoped_and_idempotent(self):
        from sael.source.model_loader import load
        model = load("examples/sync_fifo")
        with tempfile.TemporaryDirectory() as directory:
            model.root = Path(directory)
            page = store.page(model, "source_quality")
            obligation = page["items"][0]["obligation"]
            payload = dict(snapshotId=model.snapshot_id, profileId=model.profile,
                targetId=obligation["targetId"], targetDigest=obligation["targetDigest"],
                kind=obligation["reviewKind"], version=0, action="hold", reason="Clarify source",
                approvedScope=None, key=str(uuid.uuid4()), confirmed=True)
            result = store.write(model, payload, "test")
            self.assertEqual(result["state"], "on_hold")
            self.assertEqual(store.write(model, payload, "test"), result)
            with self.assertRaises(ValueError):
                store.write(model, dict(payload, key=str(uuid.uuid4())), "test")
            self.assertEqual(store.page(model, "source_quality")["items"][0]["obligation"]["version"], 1)
