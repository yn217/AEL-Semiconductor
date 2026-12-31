import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sael.core import decision_record_drafts as drafts


class DecisionRecordRebaseTests(unittest.TestCase):
    def test_source_base_survives_source_change(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'draft.sqlite3'
            model = SimpleNamespace(root=Path(directory), profile='P', snapshot_id='S1')
            original = dict(id='T', title='old')
            with patch.object(drafts, '_path', return_value=path), \
                 patch.object(drafts, 'source', return_value=(original, 'D1')), \
                 patch.object(drafts, 'validate'):
                saved = drafts.save(model, 'T', snapshot='S1', base_digest='D1', revision=0,
                                    table=dict(original, title='local'), reason='edit')
                self.assertEqual(saved['sourceBase']['title'], 'old')
            model.snapshot_id = 'S2'
            with patch.object(drafts, '_path', return_value=path), \
                 patch.object(drafts, 'source', return_value=(dict(original, title='new'), 'D2')):
                loaded = drafts.load(model, 'T')
                self.assertTrue(loaded['stale'])
                self.assertEqual(loaded['sourceBase']['title'], 'old')
                self.assertEqual(loaded['currentSource']['title'], 'new')
                self.assertEqual(loaded['table']['title'], 'local')
                self.assertEqual(loaded['currentBaseDigest'], 'D2')


if __name__ == '__main__':
    unittest.main()
