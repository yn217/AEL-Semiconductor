import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from unit.test_fsm_contract_model import common, good
from sael.analysis.fsm_analysis_preview import preview_fsm


class FsmAnalysisPreviewTests(unittest.TestCase):
    def test_instance_and_anchor_catalog_boundaries(self):
        records = good()
        options = dict(snapshot_id='SNAP1', profile_id='default')
        self.assertFalse(preview_fsm(records, 'FSM-A', **options)['anchorIdsResolved'])
        self.assertTrue(preview_fsm(records, 'FSM-A', anchor_ids={'ANC-1', 'ANC-3'}, **options)['anchorIdsResolved'])
        self.assertEqual(preview_fsm(records, 'FSM-A', anchor_ids={'ANC-1'}, **options)['status'], 'blocked')
        records[1]['instancePath'] = ['top', 'other']
        self.assertEqual(preview_fsm(records, 'FSM-A', **options)['status'], 'blocked')

    def test_guard_queries_and_separate_effects(self):
        records = good() + [dict(common('G-START', 'Guard'), label='start'),
                            dict(common('G-RESET', 'Guard'), label='reset')]
        records[3]['guardRef'] = 'G-START'
        records[4]['guardRef'] = 'G-RESET'
        result = preview_fsm(records, 'FSM-A', snapshot_id='SNAP1', profile_id='default',
                             signals=dict(start=[0, 1], reset=[0, 1]),
                             guard_bindings={'G-START': dict(start=1), 'G-RESET': dict(reset=1)},
                             effects={'T-RESET': dict(output=[], resource=['retain'])})
        self.assertEqual(result['status'], 'candidate')
        queries = {(q['state'], q['kind']): q['result'] for q in result['guardQueries']}
        self.assertEqual(queries['S-IDLE', 'overlap']['status'], 'sat')
        self.assertEqual(queries['S-IDLE', 'gap']['status'], 'sat')
        self.assertEqual(queries['S-RUN', 'gap']['status'], 'sat')
        self.assertIn('guard_overlap_unresolved', [d['code'] for d in result['analysis']['guards']])
        channels = {(e['transition'], e['channel']): e for e in result['expectations']}
        self.assertEqual(channels['T-RESET', 'output']['expected'], [])
        self.assertEqual(channels['T-START', 'resource']['status'], 'unknown')
        self.assertFalse(result['behaviorVerified'])

    def test_unknown_guard_and_scope_are_not_passed(self):
        records = good()
        result = preview_fsm(records, 'FSM-A', snapshot_id='SNAP1', profile_id='default', signals=dict(x=[0, 1]))
        self.assertEqual(next(q for q in result['guardQueries'] if q['state'] == 'S-IDLE')['status'], 'unknown')
        self.assertEqual(preview_fsm(records, 'FSM-A', snapshot_id='SNAP2', profile_id='default')['status'], 'stale')
        records[1]['snapshotId'] = 'SNAP2'
        self.assertEqual(preview_fsm(records, 'FSM-A', snapshot_id='SNAP1', profile_id='default')['status'], 'blocked')


if __name__ == '__main__':
    unittest.main()
