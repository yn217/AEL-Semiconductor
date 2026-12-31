import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sael.verification import coverage_reprocessing as reprocessing


class ReprocessingTests(unittest.TestCase):
    def test_assignment_requires_current_preview_and_is_idempotent(self):
        scope = dict(coverageScopeId='C', snapshotId='S', profileId='P', generation=1, documents=[])
        preview = dict(family='COV-004', axis='PROCESSED', targets=[dict(id='M1')], skipped=[])
        with tempfile.TemporaryDirectory() as root, patch.object(reprocessing.resolution, 'preview', return_value=preview):
            Path(root, '.sael', 'coverage').mkdir(parents=True)
            p = reprocessing.plan(root, scope, 'metric', ['M1'], 'owner', 'review')
            with self.assertRaises(ValueError):
                reprocessing.assign(root, scope, 'metric', ['M1'], 'owner', 'changed', p['previewDigest'])
            args = (root, scope, 'metric', ['M1'], 'owner', 'review', p['previewDigest'])
            self.assertEqual(reprocessing.assign(*args), reprocessing.assign(*args))
            rows = reprocessing.requests(root, scope, 'metric')['items']
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['targets'], ['M1'])
            self.assertEqual(rows[0]['execution'], 'NOT_STARTED')


if __name__ == '__main__':
    unittest.main()
