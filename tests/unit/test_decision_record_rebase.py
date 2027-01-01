import tempfile
import unittest
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sael.core import decision_record_drafts as drafts


class DecisionRecordRebaseTests(unittest.TestCase):
    def test_axis_change_marks_approved_table_for_review(self):
        root = Path(__file__).resolve().parents[2]
        cases = json.loads((root / 'tests/contracts/combination-schema-cases.json').read_text('utf8'))['cases']
        original = next(c['record'] for c in cases if c['valid'] and c['record']['kind'] == 'DecisionTable')
        original = dict(original, lifecycle='approved')
        changed = deepcopy(original)
        changed['axes'][0]['partitions'].append(dict(changed['axes'][0]['partitions'][0], id='EXTRA'))
        model = SimpleNamespace(reviews={original['id']: {'decision': 'approved'}})
        with patch.object(drafts, 'source', return_value=(original, 'D')), \
             patch.object(drafts, 'load', return_value=dict(table=changed, revision=1, stale=False)):
            result = drafts.diff(model, original['id'], 1)
        self.assertTrue(result['tableApprovalImpact']['requiresReview'])
        self.assertIn('axes', result['tableApprovalImpact']['changedFields'])
        self.assertGreater(int(result['newCoordinates']['count']), 0)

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
