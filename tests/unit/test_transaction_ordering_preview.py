from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from sael.analysis.transaction_ordering_preview import preview_ordering
from sael.analysis.transaction_ordering import CATEGORIES


class OrderingPreviewTests(unittest.TestCase):
    def setUp(self):
        self.contract = dict(id='TC', kind='TransactionContract', baseSnapshotId='S', profileId='P')
        self.obligations = [dict(id='OB', kind='VerificationObligation', snapshotId='S', profileId='P',
                                 orderingCategories=['timeout']),
                            dict(id='OLD', kind='VerificationObligation', snapshotId='old', profileId='P',
                                 orderingCategories=['timeout'])]
        self.args = dict(table_id='T', snapshot='S', profile='P')

    def test_categories_mapping_and_exclusion(self):
        decl = {'timeout.response_before_timeout': dict(applicability='applicable'),
                'reset_x_stall.reset_during_stall': dict(applicability='not_applicable', sourceAnchors=['A'])}
        r = preview_ordering(self.contract, self.obligations, **self.args, declarations=decl, page_size=2)
        self.assertEqual({c['category'] for c in r['candidates']}, set(CATEGORIES))
        by_id = {c['id']: c for c in r['candidates']}
        self.assertEqual(by_id['TC:timeout.response_before_timeout']['obligationIds'], ['OB'])
        self.assertEqual(by_id['TC:timeout.response_before_timeout']['progress'], 'unexplored')
        self.assertEqual(by_id['TC:reset_x_stall.reset_during_stall']['progress'], 'excluded')
        self.assertNotIn('TC:reset_x_stall.reset_during_stall', r['registrations'])
        self.assertEqual(len(r['queue']), 2)
        self.assertFalse(r['behaviorVerified'])

    def test_stale_evidence_scope_and_cursor(self):
        condition = 'timeout.response_before_timeout'
        decl = {condition: dict(applicability='applicable')}
        old = {condition: dict(contractId='TC', snapshotId='old', profileId='P', ref='RUN')}
        r = preview_ordering(self.contract, self.obligations, **self.args, declarations=decl, evidence=old, page_size=1)
        self.assertEqual(r['rejected'][0]['reason'], 'scope_mismatch')
        self.assertEqual(next(c for c in r['candidates'] if c['id'] == 'TC:' + condition)['progress'], 'unexplored')
        self.assertEqual(preview_ordering(self.contract, [], **dict(self.args, profile='other'))['status'], 'stale')
        with self.assertRaisesRegex(ValueError, 'another plan revision'):
            preview_ordering(self.contract, self.obligations, **self.args, cursor=r['cursor'])
        with self.assertRaises(ValueError):
            preview_ordering(self.contract, [], **self.args, declarations={condition: dict(applicability='not_applicable')})
