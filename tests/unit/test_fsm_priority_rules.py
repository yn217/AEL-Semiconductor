from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import fsm_contract as fsm


class PriorityRulesTests(unittest.TestCase):
    def setUp(self):
        self.model = dict(states=[dict(id='IDLE'), dict(id='RUN')], signals={'start': [False, True]},
                          transitions=[dict(id='start', **{'from': 'IDLE', 'to': 'RUN'}, guard={'start': True}),
                                       dict(id='reset', **{'from': 'IDLE', 'to': 'IDLE'}, guard={'start': True})])

    def overlap(self):
        return next(d for d in fsm.check_guards(self.model) if d['code'].startswith('guard_overlap'))

    def test_anchored_explicit_order_only(self):
        self.model['priorityRule'] = dict(order=['reset', 'start'], sourceAnchorRefs=['spec:1'])
        result = self.overlap()
        self.assertEqual(result['code'], 'guard_overlap_resolved')
        self.assertEqual(result['scope']['selectedTransition'], 'reset')
        self.assertEqual(result['sourceAnchorRefs'], ['spec:1'])

    def test_missing_or_incomplete_order_never_picks_a_winner(self):
        for rule in (dict(order=['reset', 'start']), dict(order=['reset'], sourceAnchorRefs=['A']),
                     dict(order=['reset', 'reset', 'start'], sourceAnchorRefs=['A'])):
            self.model['priorityRule'] = rule
            self.assertEqual(self.overlap()['code'], 'guard_overlap_unresolved')
