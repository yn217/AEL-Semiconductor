import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from sael.combination import interaction_record_drafts as drafts


class InteractionRebaseTests(unittest.TestCase):
    def test_rebase_requires_review_of_every_retained_override(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'draft.sqlite3'
            model = SimpleNamespace(root=Path(directory), profile='P', snapshot_id='S1')
            originals = {'A': {'id': 'A'}, 'B': {'id': 'B'}}
            with patch.object(drafts, '_path', return_value=path), \
                 patch.object(drafts, 'source', return_value=({}, originals, 'D')), \
                 patch.object(drafts, 'validate'):
                def save(case, revision, rebase=False, reviewed=None):
                    return drafts.save(model, snapshot=model.snapshot_id, base_digest='D',
                                       revision=revision, case={'id': case}, reason='edit',
                                       rebase=rebase, reviewed=reviewed)
                first = save('A', 0)
                self.assertEqual(save('A', 0), first)
                with self.assertRaises(drafts.DecisionDraftConflict):
                    save('B', 0)
                saved = save('B', 1)
                self.assertEqual(set(saved['sourceBases']), {'A', 'B'})
                model.snapshot_id = 'S2'
                with self.assertRaises(drafts.DecisionDraftConflict):
                    save('A', 2, True, ['A'])
                rebased = save('A', 2, True, ['A', 'B'])
                self.assertEqual(rebased['records']['B']['baseSnapshotId'], 'S2')


if __name__ == '__main__':
    unittest.main()
