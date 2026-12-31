import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sael.analysis.performance_exploration import AXES
from sael.analysis.performance_exploration_preview import preview_performance


class PerformancePreviewTests(unittest.TestCase):
    def setUp(self):
        self.scope = dict(snapshotId='S1', profileId='P1', specVersion='V1', instanceScope='U0')
        self.model = SimpleNamespace(profile='P1', snapshot_id='S1', by_kind={'VerificationObligation': [
            dict(self.scope, id='OB1'), dict(self.scope, id='OLD', snapshotId='S0')]})
        self.cases = [dict(self.scope, id='C1'), dict(self.scope, id='C2'), dict(self.scope, id='COLD', profileId='P0')]
        self.entries = [dict(axis='burst', status='registered', caseRef='C1', anchorRef='ANC-1', obligationRefs=['OB1']),
                        dict(axis='warmup', status='not_applicable', reason='no warmup', anchorRef='ANC-2')]
        self.pairs = [dict(pair=['burst', 'stall'], status='registered', caseRef='C2',
                           anchorRef='ANC-3', obligationRefs=['OB1'])]

    def preview(self, **kw):
        return preview_performance(self.entries, self.pairs, self.cases, self.model,
                                   table_id='T', snapshot='S1', profile='P1', spec_version='V1',
                                   instance_scope='U0', **kw)

    def test_axes_pairs_and_scoped_obligations(self):
        result = self.preview()
        self.assertEqual([a['axis'] for a in result['axes']], list(AXES))
        self.assertEqual(len(result['pairs']), 55)
        self.assertEqual(result['mapping']['mapped']['C1'], ['OB1'])
        self.assertEqual(result['mapping']['mapped']['C2'], ['OB1'])
        self.assertIn('PERF-warmup', result['mapping']['outOfScope'])
        self.assertTrue(result['decisionRows'])
        self.assertEqual(result['interactions'][0]['candidateId'], 'C2')
        self.assertFalse(result['behaviorVerified'])

    def test_foreign_cases_obligations_and_cursor(self):
        self.entries[0]['caseRef'] = 'COLD'
        with self.assertRaises(ValueError):
            self.preview()
        self.entries[0]['caseRef'] = 'C1'
        self.entries[0]['obligationRefs'] = ['OLD']
        with self.assertRaises(ValueError):
            self.preview()
        self.entries[0]['obligationRefs'] = ['OB1']
        first = self.preview(page_size=1)
        second = self.preview(page_size=1, cursor=first['cursor'])
        self.assertNotEqual(first['queue'][0]['ordinal'], second['queue'][0]['ordinal'])
        with self.assertRaises(ValueError):
            self.preview(cursor=dict(first['cursor'], revision='old'))

    def test_snapshot_instance_and_unregistered_changes_are_scoped(self):
        first = self.preview(page_size=1)
        self.entries.append(dict(axis='stall', status='unknown', reason='not specified'))
        with self.assertRaises(ValueError):
            self.preview(cursor=first['cursor'])
        self.model.snapshot_id = 'S0'
        self.assertEqual(self.preview()['reason'], 'snapshot_mismatch')
        self.model.snapshot_id = 'S1'
        self.model.by_kind['VerificationObligation'][0]['instanceScope'] = 'other'
        with self.assertRaises(ValueError):
            self.preview()


if __name__ == '__main__':
    unittest.main()
