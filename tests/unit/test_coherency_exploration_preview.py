from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from sael.analysis.coherency_exploration_preview import preview_coherency
from sael.analysis.coherency_exploration import OPERATIONS


class CoherencyPreviewTests(unittest.TestCase):
    def setUp(self):
        self.spec = dict(snapshot='S', profile='P', operations=list(OPERATIONS))
        self.ob = [dict(id='OB', kind='VerificationObligation', snapshotId='S', profileId='P')]
        self.args = dict(table_id='T', snapshot='S', profile='P')
        self.scope = dict(snapshot='S', profile='P')

    def test_axes_mapping_and_exclusion(self):
        rule = dict(self.scope, id='OB', match=dict(modifier='barrier'))
        exclusion = dict(self.scope, match=dict(modifier='agent_reset'), reason='not supported', anchors=['A'])
        r = preview_coherency(self.spec, self.ob, **self.args, obligation_rules=[rule], exclusions=[exclusion], page_size=2)
        self.assertEqual(len(r['registered']), 180)
        self.assertEqual(len(r['rows']), 150)
        self.assertEqual(len(r['queue']), 2)
        barrier = next(c for c in r['registered'] if c['scope'] == dict(ops=['read', 'write'], relation='different_line', modifier='barrier'))
        self.assertEqual(barrier['obligationRefs'], ['OB'])
        self.assertEqual(barrier['unknownChannels'], ['expected'])
        self.assertFalse(r['behaviorVerified'])

    def test_stale_rules_and_unsourced_exclusion(self):
        old = dict(snapshot='old', profile='P', id='OB', match=dict(modifier='dirty'))
        bad = dict(self.scope, match=dict(modifier='clean'), reason='excluded')
        r = preview_coherency(self.spec, self.ob, **self.args, obligation_rules=[old], exclusions=[bad], page_size=1)
        self.assertEqual(r['exploration']['summary']['outOfScope'], 0)
        self.assertEqual(len(r['rejected']), 2)
        self.assertEqual(preview_coherency(self.spec, self.ob, **dict(self.args, profile='other'))['status'], 'stale')
        with self.assertRaisesRegex(ValueError, 'another plan revision'):
            preview_coherency(self.spec, self.ob, **self.args, cursor=r['cursor'])

    def test_evidence_is_scoped_and_does_not_approve_candidates(self):
        first = preview_coherency(self.spec, self.ob, **self.args)
        ident = first['exploration']['items'][0]['id']
        evidence = [dict(combinationId=ident, result='pass', snapshot='old', profile='P')]
        result = preview_coherency(self.spec, self.ob, **self.args, evidence=evidence)
        item = result['exploration']['items'][0]
        self.assertEqual(item['evidence'], 'stale')
        self.assertEqual(item['evidenceResults'], [])
        self.assertFalse(result['behaviorVerified'])
        evidence[0]['snapshot'] = 'S'
        result = preview_coherency(self.spec, self.ob, **self.args, evidence=evidence)
        self.assertEqual(result['exploration']['items'][0]['evidenceResults'], ['pass'])
        self.assertFalse(result['behaviorVerified'])
