from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fsm_contract_exploration import explore_fsm

FSM = dict(
    states=[dict(id='IDLE'), dict(id='RUN'), dict(id='DONE')], events=['start', 'abort', 'reset'],
    concurrentEvents=[['start', 'reset']],
    roles=dict(start=['start'], abort=['abort'], reset=['reset'], done=['DONE']),
    transitions=[dict(id='T1', event='start', to='RUN', sourceAnchors=['A1'], **{'from': 'IDLE'}),
                 dict(id='T2', event='reset', to='IDLE', sourceAnchors=['A2'], **{'from': 'IDLE'}),
                 dict(id='T3', event='abort', to='IDLE', outputs='busy=0', sourceAnchors=['A3'], **{'from': 'RUN'}),
                 dict(id='T4', event='start', to='RUN', sourceAnchors=['A4'], **{'from': 'DONE'})])


def of(result, kind):
    return [t for t in result['targets'] if t['kind'] == kind]


class ExploreTests(unittest.TestCase):
    def test_per_state_guards_are_handed_over_and_gaps_stay_unknown(self):
        r = explore_fsm(FSM)
        self.assertEqual([e['transition'] for e in r['guardPayloads']['IDLE']], ['T1', 'T2'])
        self.assertEqual([d['code'] for d in r['guardDiagnostics']], ['guard_domain_unknown'])
        f = deepcopy(FSM)
        f['signals'] = dict(start=[0, 1], reset=[0, 1])
        for t, g in zip(f['transitions'], (dict(start=1), dict(reset=1), dict(reset=1), dict(start=1))):
            t['guard'] = g
        diags = explore_fsm(f)['guardDiagnostics']
        self.assertIn('guard_overlap_unresolved', [d['code'] for d in diags])
        self.assertIn('guard_hole', [d['code'] for d in diags])

    def test_pairs_restart_and_self_loops_are_enumerated(self):
        r = explore_fsm(FSM)
        self.assertEqual(len(of(r, 'state_event')), 9)
        self.assertEqual(len(of(r, 'start_x_abort_reset')), 6)
        self.assertEqual([t['scope']['state'] for t in of(r, 'done_x_restart')], ['DONE'])
        self.assertEqual([t['scope']['transition'] for t in of(r, 'self_loop')], ['T2'])
        self.assertEqual(len({t['id'] for t in r['targets']}), len(r['targets']))

    def test_aspects_are_separate_and_unstated_ones_are_unknown(self):
        r = explore_fsm(FSM)
        t = next(t for t in of(r, 'state_event') if t['scope'] == dict(state='RUN', event='abort'))
        self.assertEqual(t['aspects']['state']['expected'], 'IDLE')
        self.assertEqual(t['aspects']['output']['expected'], 'busy=0')
        self.assertEqual(t['aspects']['resource'], dict(expected='unknown', basis='not_stated'))

    def test_unlisted_state_event_is_not_filled_in(self):
        r = explore_fsm(FSM)
        t = next(t for t in of(r, 'state_event') if t['scope'] == dict(state='RUN', event='reset'))
        self.assertEqual(t['aspects']['state']['expected'], 'unknown')
        self.assertTrue(t['obligationRefs'])  # the undefined-gap candidate is linked, not resolved

    def test_simultaneous_start_reset_links_to_the_priority_gap(self):
        r = explore_fsm(FSM)
        t = next(t for t in of(r, 'start_x_abort_reset') if t['scope'] == dict(state='IDLE', events=['start', 'reset']))
        self.assertTrue(t['obligationRefs'])
        self.assertEqual(t['aspects']['state']['expected'], 'unknown')
        no_link = next(t for t in of(r, 'start_x_abort_reset') if t['scope']['events'] == ['start', 'abort'])
        self.assertEqual(no_link['gap'], 'no_09_obligation_mapped')

    def test_axes_multiply_and_undeclared_axes_are_unexplored(self):
        r = explore_fsm(dict(FSM, axes=dict(space=['free', 'full'], error=['none', 'error'])))
        self.assertEqual(len(of(r, 'state_event')), 36)
        self.assertEqual({t['aspects']['state']['expected'] for t in of(r, 'state_event')}, {'unknown'})
        self.assertEqual([a['axis'] for a in r['axesNotDeclared']], ['reset'])
        self.assertEqual(r['axesDeclared'], ['space', 'error'])

    def test_out_of_scope_needs_an_anchor_otherwise_it_stays_unexplored(self):
        f = deepcopy(FSM)
        f['outOfScope'] = [dict(target='done_x_restart', reason='not used', anchors=['A-X'])]
        r = explore_fsm(f)
        self.assertEqual(of(r, 'done_x_restart')[0]['status'], 'out_of_scope')
        self.assertEqual(of(r, 'done_x_restart')[0]['exclusion']['anchors'], ['A-X'])
        f['outOfScope'] = [dict(target='done_x_restart', reason='not used')]
        self.assertEqual(of(explore_fsm(f), 'done_x_restart')[0]['status'], 'unexplored')

    def test_missing_roles_are_reported_and_limit_is_counted(self):
        r = explore_fsm(dict(FSM, roles={}))
        self.assertEqual([g['role'] for g in r['roleGaps']], ['start', 'abort', 'done'])
        self.assertEqual(of(r, 'start_x_abort_reset'), [])
        small = explore_fsm(FSM, limit=4)
        self.assertEqual((len(of(small, 'state_event')), small['stateEventTruncated']), (4, 5))

    def test_invalid_input_is_refused_and_ids_are_stable(self):
        for bad in (dict(FSM, roles=dict(start=['nope'])), dict(FSM, axes=dict(foo=['a', 'b'])),
                    dict(FSM, axes=dict(reset=['a'])), dict(FSM, outOfScope=['x']),
                    dict(FSM, roles=dict(done=['START'])), None):
            with self.assertRaises(ValueError, msg=bad):
                explore_fsm(bad)
        with self.assertRaises(ValueError):
            explore_fsm(FSM, limit=0)
        self.assertEqual([t['id'] for t in explore_fsm(FSM)['targets']],
                         [t['id'] for t in explore_fsm(deepcopy(FSM))['targets']])


if __name__ == '__main__':
    unittest.main()
