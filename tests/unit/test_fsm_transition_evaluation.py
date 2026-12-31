import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from sael.core.fsm_contract import evaluate_transition
from sael.analysis.fsm_analysis_preview import preview_fsm
from unit.test_fsm_contract_model import common, good


class FsmTransitionEvaluationTest(unittest.TestCase):
    def setUp(self):
        self.fsm = dict(states=[dict(id='IDLE'), dict(id='RUN')], signals=dict(start=[0, 1], reset=[0, 1]),
            transitions=[dict(id='start', **{'from': 'IDLE'}, to='RUN', guard=dict(start=1), sourceAnchors=['S']),
                         dict(id='reset', **{'from': 'IDLE'}, to='IDLE', guard=dict(reset=1),
                              sourceAnchors=['R'], outputs=['clear'], resources=['release'])])

    def test_overlap_and_anchored_priority(self):
        inputs = dict(start=1, reset=1)
        self.assertEqual(evaluate_transition(self.fsm, 'IDLE', inputs)['reason'], 'priority_undefined')
        self.fsm['priorityRule'] = dict(order=['reset', 'start'], sourceAnchorRefs=['P'])
        result = evaluate_transition(self.fsm, 'IDLE', inputs)
        self.assertEqual((result['state'], result['transition'], result['output'], result['resource']),
                         ('IDLE', 'reset', ['clear'], ['release']))

    def test_invalid_encoding_or_reference_cannot_produce_a_transition(self):
        self.fsm.update(stateWidth=1, states=[dict(id='IDLE', encoding=0), dict(id='RUN', encoding=0)])
        result = evaluate_transition(self.fsm, 'IDLE', dict(start=1, reset=0))
        self.assertEqual(result['reason'], 'invalid_fsm_structure')
        self.assertIn('encoding_duplicate', result['diagnostics'])
        self.fsm['states'][1]['encoding'] = 1
        self.fsm['transitions'][0]['to'] = 'MISSING'
        self.assertEqual(evaluate_transition(self.fsm, 'IDLE', dict(start=1, reset=0))['status'], 'unknown')

    def test_partial_inputs_and_hold_do_not_invent_effects(self):
        self.assertEqual(evaluate_transition(self.fsm, 'IDLE', dict(start=1))['reason'], 'guard_or_input_unknown')
        self.assertEqual(evaluate_transition(self.fsm, 'IDLE', dict(start=0, reset=0))['reason'], 'hold_undefined')
        self.fsm.update(holdPolicy='implicit_hold', holdPolicyAnchors=['H'])
        result = evaluate_transition(self.fsm, 'IDLE', dict(start=0, reset=0))
        self.assertEqual((result['status'], result['state'], result['output'], result['resource']),
                         ('held', 'IDLE', None, None))
        self.assertEqual(evaluate_transition(self.fsm, 'IDLE', dict(start=True, reset=0))['status'], 'unknown')

    def test_preview_evaluates_scoped_cases(self):
        records = good() + [dict(common('G-START', 'Guard'), label='start'),
                            dict(common('G-RESET', 'Guard'), label='reset')]
        records[3]['guardRef'], records[4]['guardRef'] = 'G-START', 'G-RESET'
        result = preview_fsm(records, 'FSM-A', snapshot_id='SNAP1', profile_id='default',
            signals=dict(start=[0, 1], reset=[0, 1]),
            guard_bindings={'G-START': dict(start=1), 'G-RESET': dict(reset=1)},
            transition_cases=[dict(id='A', state='S-IDLE', signals=dict(start=1, reset=1)),
                              dict(id='B', state='S-IDLE', signals=dict(start=1, reset=0)),
                              dict(id='C', snapshotId='OLD', state='S-IDLE', signals={})])
        self.assertEqual([r['status'] for r in result['transitionEvaluations']], ['unknown', 'transition', 'stale'])
        self.assertEqual(result['transitionEvaluations'][1]['state'], 'S-RUN')


if __name__ == '__main__':
    unittest.main()
