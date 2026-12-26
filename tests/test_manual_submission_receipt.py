import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import reviews
import manual_submission_receipt as receipt


class ManualSubmissionReceipt(unittest.TestCase):
    def test_replay_after_snapshot_changes_does_not_publish_twice(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = shutil.copytree(ROOT / 'examples/sync_fifo', Path(tmp) / 'project',
                                   ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
            model = model_loader.load(root)
            body = dict(expectedSnapshotId=model.snapshot_id, profileId=model.profile, artifactId='ART-SPEC',
                        contentHash=model.sources['ART-SPEC'].hash,
                        span=dict(startLine=1, startColumn=1, endLine=1, endColumn=5),
                        id='REQ-RECEIPT-TEST', title='Receipt', statement='Source statement', scope='leaf',
                        parent=None, condition='default', reason='test', requestId='request-1234567890',
                        acceptance=[dict(id='AC-01', condition='c', expected='e', timing='t',
                                         observables=['o'], exceptions=[])])
            self.assertEqual(reviews.write_manual_requirement(model, body), body['id'])
            current = model_loader.load(root)
            self.assertNotEqual(current.snapshot_id, model.snapshot_id)
            self.assertEqual(reviews.write_manual_requirement(current, body), body['id'])
            self.assertEqual(receipt.read(current, body['id'], body['requestId']),
                             dict(state='committed', baseSnapshotId=model.snapshot_id))
            self.assertEqual(receipt.read(current, body['id'], 'request-0000000000')['state'], 'conflict')
            self.assertEqual(receipt.read(current, 'REQ-MISSING', body['requestId'])['state'], 'not-found')
            with self.assertRaises(reviews.Conflict):
                reviews.write_manual_requirement(current, dict(body, title='different'))
