import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from sael.combination import interaction_drafts as drafts


class InteractionReceiptTests(unittest.TestCase):
    def test_identical_retry_returns_existing_revision(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'draft.sqlite3'
            model = SimpleNamespace(root=Path(directory), profile='P', snapshot_id='S')
            with patch.object(drafts, '_path', return_value=path), \
                 patch.object(drafts, 'load_interaction', return_value=({}, None, None, 'D')), \
                 patch.object(drafts, 'validate'):
                def save(table, revision=0):
                    return drafts.save(model, snapshot='S', digest='D', revision=revision,
                                       table=table, reason='edit')
                first = save({'id': 'A'})
                self.assertEqual(save({'id': 'A'}), first)
                with self.assertRaises(drafts.InteractionDraftConflict):
                    save({'id': 'B'})
                save({'id': 'B'}, 1)
                with self.assertRaises(drafts.InteractionDraftConflict):
                    save({'id': 'A'})


if __name__ == '__main__':
    unittest.main()
