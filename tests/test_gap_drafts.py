from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gap_drafts


class GapDraftTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.model = SimpleNamespace(root=Path(self.temp.name).resolve(), snapshot_id='S', profile='default')
        self.ctx = dict(snapshotId='S', profileId='default', previewDigest='D',
                        anchors={'A': dict(text='original', textDigest='hash')})
        self.patch = patch.object(gap_drafts, 'context', return_value=self.ctx)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.body = dict(expectedSnapshotId='S', profileId='default', previewDigest='D', caseId='C',
                         expectationId='E', anchorId='A', draftId=None, expectedRevision=0,
                         requestId='a'*32, replacement='new text', reason='reason')

    def test_revision_replay_and_conflict(self):
        first = gap_drafts.save(self.model, self.body)
        self.assertEqual(gap_drafts.save(self.model, self.body), first)
        with self.assertRaises(gap_drafts.DraftConflict):
            gap_drafts.save(self.model, dict(self.body, reason='different'))
        update = dict(self.body, draftId=first['draftId'], expectedRevision=1, requestId='b'*32)
        second = gap_drafts.save(self.model, update)
        self.assertEqual(second['revision'], 2)
        with self.assertRaises(gap_drafts.DraftConflict):
            gap_drafts.save(self.model, dict(update, requestId='c'*32))
        drafts, count = gap_drafts.list_drafts(self.model, 'C', 'E')
        self.assertEqual((count, drafts[0]['revision']), (1, 2))
        self.assertEqual(list(self.model.root.glob('*.md')), [])

    def test_stale_or_unresolved_never_creates_workspace(self):
        with self.assertRaises(gap_drafts.DraftConflict):
            gap_drafts.save(self.model, dict(self.body, expectedSnapshotId='old'))
        with self.assertRaises(ValueError):
            gap_drafts.save(self.model, dict(self.body, anchorId='missing'))
        self.assertFalse((self.model.root / '.sael-workbench').exists())

    def test_concurrent_revision_has_one_winner(self):
        first = gap_drafts.save(self.model, self.body)
        def update(token):
            try:
                return gap_drafts.save(self.model, dict(self.body, draftId=first['draftId'],
                    expectedRevision=1, requestId=token))['revision']
            except gap_drafts.DraftConflict:
                return 'conflict'
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(update, ['b'*32, 'c'*32]), [2, 'conflict'])


if __name__ == '__main__':
    unittest.main()
