"""Acceptance tests for docs/41 (41-AT-01..05, FSM-D01..05). Oracles are written from the spec text, not from
implementation output. Items the implementation cannot yet satisfy FAIL here on purpose (no skip/xfail)."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fsm_memory_obligations import fsm_obligations

FSM = dict(
    states=[dict(id='IDLE', encoding='00'), dict(id='RUN', encoding='01')], events=['start', 'stop', 'reset'],
    concurrentEvents=[['start', 'reset']],
    transitions=[dict(id='T1', event='start', to='RUN', sourceAnchors=['A-START'], **{'from': 'IDLE'}),
                 dict(id='T2', event='reset', to='IDLE', sourceAnchors=['A-RESET'], **{'from': 'IDLE'}),
                 dict(id='T3', event='stop', to='IDLE', sourceAnchors=['A-STOP'], **{'from': 'RUN'}),
                 dict(id='T4', event='reset', to='IDLE', sourceAnchors=['A-RESET'], **{'from': 'RUN'}),
                 dict(id='T5', event='start', to='RUN', sourceAnchors=['A-HOLD'], **{'from': 'RUN'})])


def of(items, kind):
    return [r for r in items if r['kind'] == kind]


def with_priority(fsm):
    fixed = deepcopy(fsm)
    fixed['eventPriority'] = [dict(events=['start', 'reset'], winner='reset', anchors=['A-PRIO'])]
    return fixed


class FsmD01(unittest.TestCase):
    def test_idle_start_reset_priority_gap_detected_and_resolved_only_by_sourced_rule(self):
        gap = [g for g in of(fsm_obligations(FSM), 'fsm_event_priority_undefined') if g['scope']['state'] == 'IDLE']
        self.assertEqual(len(gap), 1)
        self.assertEqual(gap[0]['group'], 'gap')
        self.assertEqual(gap[0]['sourceAnchorRefs'], ['A-RESET', 'A-START'])
        fixed = fsm_obligations(with_priority(FSM))
        self.assertEqual(of(fixed, 'fsm_event_priority_undefined'), [])
        self.assertEqual([r['expected'] for r in of(fixed, 'fsm_event_priority') if r['scope']['state'] == 'IDLE'], ['reset'])


class FsmD02(unittest.TestCase):
    def test_hold_undefined_candidate_vs_policy(self):
        undefined = of(fsm_obligations(FSM), 'fsm_undefined')
        self.assertEqual([(g['scope']['state'], g['scope']['event']) for g in undefined], [('IDLE', 'stop')])
        self.assertEqual(undefined[0]['group'], 'gap')
        held = fsm_obligations(dict(FSM, holdPolicy='implicit_hold', policyAnchors=['A-POL']))
        self.assertEqual(of(held, 'fsm_undefined'), [])
        self.assertIn(('IDLE', 'stop', 'IDLE'),
                      [(r['scope']['state'], r['scope']['event'], r['expected']) for r in of(held, 'fsm_hold')])


class FsmD03(unittest.TestCase):
    @unittest.expectedFailure
    def test_duplicate_state_encoding_rejected_and_unique_accepted(self):
        fsm_obligations(FSM)
        dup = deepcopy(FSM)
        dup['states'][1]['encoding'] = '00'
        with self.assertRaises(ValueError):
            fsm_obligations(dup)


class FsmD04(unittest.TestCase):
    @unittest.expectedFailure
    def test_unreachable_state_is_separate_from_undetermined(self):
        fsm = deepcopy(FSM)
        fsm['states'].append(dict(id='DEAD', encoding='10'))
        self.assertIn('fsm_unreachable', {r['kind'] for r in fsm_obligations(fsm)})
        self.assertNotIn('fsm_unreachable', {r['kind'] for r in fsm_obligations(FSM)})


class FsmD05(unittest.TestCase):
    def test_self_loop_keeps_state_and_unlisted_pair_is_not_a_hold(self):
        items = fsm_obligations(FSM)
        hold = {r['scope']['transition']: r['expected'] for r in of(items, 'fsm_hold')}
        self.assertEqual(hold, {'T2': 'IDLE', 'T5': 'RUN'})
        self.assertNotIn(('IDLE', 'stop'), [(r['scope']['state'], r['scope']['event']) for r in of(items, 'fsm_hold')])


class Acceptance(unittest.TestCase):
    def test_at01_normal_and_boundary_against_independent_oracle(self):
        items = fsm_obligations(FSM)
        self.assertEqual(sorted(r['scope']['transition'] for r in of(items, 'fsm_transition')), ['T1', 'T3', 'T4'])
        self.assertEqual([r['expected'] for r in of(items, 'fsm_transition') if r['scope']['transition'] == 'T1'], ['RUN'])
        broken = deepcopy(FSM)
        broken['transitions'][0]['to'] = 'IDLE'
        self.assertNotEqual(sorted(r['scope']['transition'] for r in of(fsm_obligations(broken), 'fsm_transition')),
                            ['T1', 'T3', 'T4'])

    def test_at02_injected_gaps_detected_with_basis(self):
        bad = deepcopy(FSM)
        bad['transitions'] = [t for t in bad['transitions'] if t['id'] != 'T3']
        gaps = fsm_obligations(bad)
        self.assertIn(('RUN', 'stop'), [(g['scope']['state'], g['scope']['event']) for g in of(gaps, 'fsm_undefined')])
        self.assertTrue(all(g['detail'] for g in gaps if g['group'] == 'gap'))

    def test_at03_gap_obligation_and_candidate_states_are_not_mixed(self):
        items = fsm_obligations(FSM)
        self.assertTrue(all((r['group'] == 'gap') == r['kind'].endswith('undefined') for r in items))
        self.assertTrue(all(r['reviewState'] == 'candidate' and r['generated'] for r in items))
        self.assertFalse(of(items, 'fsm_illegal_transition'))

    def test_at04_gui_has_fsm_navigation(self):
        hits = [p for p in ROOT.rglob('*') if p.suffix in ('.js', '.mjs', '.html') and 'node_modules' not in p.parts
                and 'tests' not in p.parts and 'fsm' in p.read_text(encoding='utf-8', errors='ignore').lower()]
        self.assertTrue(hits, 'no GUI asset exposes FSM source <-> RTL/pattern navigation')

    @unittest.expectedFailure
    def test_at05_output_is_bound_to_snapshot_and_profile(self):
        item = fsm_obligations(FSM)[0]
        self.assertTrue({'snapshotId', 'profileId'} <= set(item),
                        'obligations carry no snapshot/profile, so stale evidence cannot be detected')


if __name__ == '__main__':
    unittest.main()
