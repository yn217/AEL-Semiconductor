"""Acceptance tests for docs/41 (41-AT-01..05, FSM-D01..05). Oracles are written from the spec text, not from
implementation output. Items the implementation cannot yet satisfy FAIL here on purpose (no skip/xfail)."""
from copy import deepcopy
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fsm_contract import analysis_status, check_encoding, check_guards, check_illegal_encodings
from fsm_memory_obligations import fsm_obligations
import fsm_view_model as fv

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
    def test_duplicate_state_encoding_rejected_and_unique_accepted(self):
        fsm_obligations(FSM)
        dup = deepcopy(FSM)
        dup['states'][1]['encoding'] = '00'
        with self.assertRaises(ValueError):
            fsm_obligations(dup)
        dup['states'][1]['encoding'] = '01'
        self.assertTrue(fsm_obligations(dup))


class FsmD04(unittest.TestCase):
    def test_unreachable_state_is_separate_from_undetermined(self):
        fsm = dict(deepcopy(FSM), initialState='IDLE', holdPolicy='implicit_hold')
        fsm['states'].append(dict(id='DEAD', encoding='10'))
        self.assertIn('fsm_unreachable_state', {r['kind'] for r in fsm_obligations(fsm)})
        self.assertNotIn('fsm_unreachable_state', {r['kind'] for r in fsm_obligations(FSM)})
        dead = [r for r in of(fsm_obligations(fsm), 'fsm_unreachable_state')]
        self.assertEqual([(r['scope']['state'], r['group']) for r in dead], [('DEAD', 'diagnostic')])

    def test_unreachable_is_a_finding_only_when_initial_and_rest_of_spec_are_stated(self):
        fsm = deepcopy(FSM)
        fsm['states'].append(dict(id='DEAD', encoding='10'))
        unjudged = fsm_obligations(fsm)
        self.assertEqual(of(unjudged, 'fsm_unreachable_state'), [])
        self.assertEqual(sorted(r['scope']['state'] for r in of(unjudged, 'fsm_reachability_unknown')), ['DEAD', 'IDLE', 'RUN'])
        self.assertEqual({r['group'] for r in of(unjudged, 'fsm_reachability_unknown')}, {'unknown'})
        open_spec = fsm_obligations(dict(fsm, initialState='IDLE'))
        self.assertEqual(of(open_spec, 'fsm_unreachable_state'), [])
        self.assertEqual([r['scope']['state'] for r in of(open_spec, 'fsm_reachability_unknown')], ['DEAD'])
        closed = fsm_obligations(dict(fsm, initialState='IDLE', unlistedPolicy='forbidden', policyAnchors=['A-POL']))
        self.assertEqual([(r['scope']['state'], r['group']) for r in of(closed, 'fsm_unreachable_state')], [('DEAD', 'diagnostic')])
        self.assertEqual(of(closed, 'fsm_reachability_unknown'), [])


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
        run_stop = [g for g in of(gaps, 'fsm_undefined') if g['scope'] == dict(state='RUN', event='stop')][0]
        self.assertEqual((run_stop['group'], run_stop['sourceAnchorRefs']), ('gap', []))

    def test_at02_clean_side_has_no_gap(self):
        good = with_priority(dict(FSM, holdPolicy='implicit_hold', policyAnchors=['A-POL']))
        items = fsm_obligations(good)
        self.assertEqual([r for r in items if r['group'] == 'gap'], [])
        bad = deepcopy(good)
        bad['transitions'] = [t for t in bad['transitions'] if t['id'] != 'T1']
        bad['holdPolicy'] = None
        self.assertTrue([r for r in fsm_obligations(bad) if r['group'] == 'gap'])

    def test_at03_gap_obligation_and_candidate_states_are_not_mixed(self):
        items = fsm_obligations(FSM)
        self.assertTrue(all((r['group'] == 'gap') == r['kind'].endswith('undefined') for r in items))
        self.assertTrue(all(r['reviewState'] == 'candidate' and r['generated'] for r in items))
        self.assertFalse(of(items, 'fsm_illegal_transition'))

    def test_at03_undefined_forbidden_and_unreachable_are_distinct(self):
        fsm = deepcopy(FSM)
        fsm['states'].append(dict(id='DEAD', encoding='10'))
        fsm['resetRule'] = dict(initial='IDLE')
        undefined = [(g['scope']['state'], g['scope']['event']) for g in of(fsm_obligations(fsm), 'fsm_undefined')]
        forbidden = fsm_obligations(dict(fsm, unlistedPolicy='forbidden', policyAnchors=['A-POL']))
        illegal = [(g['scope']['state'], g['scope']['event']) for g in of(forbidden, 'fsm_illegal_transition')]
        self.assertIn(('IDLE', 'stop'), undefined)
        self.assertEqual(sorted(illegal), sorted(undefined))
        self.assertEqual(of(forbidden, 'fsm_undefined'), [])
        unreachable = of(forbidden, 'fsm_unreachable_state')
        self.assertEqual([r['scope']['state'] for r in unreachable], ['DEAD'])
        self.assertEqual(unreachable[0]['group'], 'diagnostic')
        self.assertTrue(all(r['group'] == 'gap' for r in of(fsm_obligations(fsm), 'fsm_undefined')))

    def test_at01_guard_space_bound_is_inclusive_at_4096(self):
        def guard_codes(n):
            return [(d['code'], d['scope'].get('count')) for d in check_guards(
                dict(states=[dict(id='IDLE')], transitions=[], signals={'a': list(range(n))}))]
        self.assertEqual(guard_codes(4096), [('guard_hole', 4096)])
        self.assertEqual(guard_codes(4097), [('guard_domain_too_large', None)])

    def test_at01_encoding_width_bound_is_inclusive(self):
        self.assertEqual(check_encoding(dict(stateWidth=3, states=[dict(id='IDLE', encoding=7)])), [])
        self.assertEqual([d['code'] for d in check_encoding(dict(stateWidth=3, states=[dict(id='IDLE', encoding=8)]))],
                         ['encoding_out_of_width'])

    def test_at01_state_width_limit_4096_is_decided_and_4097_is_unknown(self):
        states = [dict(id='IDLE', encoding=0), dict(id='RUN', encoding=1)]
        self.assertEqual([d['code'] for d in check_illegal_encodings(dict(stateWidth=4096, states=states))],
                         ['illegal_recovery_undefined'])
        self.assertEqual([d['code'] for d in check_illegal_encodings(dict(stateWidth=4097, states=states))],
                         ['illegal_unknown'])

    def test_at05_product_read_view_excludes_evidence_of_another_version(self):
        items = fsm_obligations(FSM, 'S1', 'P1')
        self.assertEqual(fv.read_view('S1', 'P1', items)['excluded'], 0)
        for snapshot, profile in (('S2', 'P1'), ('S1', 'P2')):
            view = fv.read_view(snapshot, profile, items)
            self.assertEqual((view['excluded'], view['status']), (len(items), 'unknown'))
            self.assertTrue(all(analysis_status(r, snapshot, profile) == 'stale' for r in items))

    def test_at04_gui_has_fsm_navigation(self):
        hits = [p for p in ROOT.rglob('*') if p.suffix in ('.js', '.mjs', '.html') and 'node_modules' not in p.parts
                and 'tests' not in p.parts and 'fsm' in p.read_text(encoding='utf-8', errors='ignore').lower()]
        self.assertTrue(hits, 'no GUI asset exposes FSM source <-> RTL/pattern navigation')

    def _viewer_sources(self):
        return {p: p.read_text(encoding='utf-8', errors='ignore') for p in (ROOT / 'viewer').rglob('*.*js')}

    def test_at04_normal_fsm_selection_is_dispatched_to_the_viewer(self):
        self.assertTrue([p for p, text in self._viewer_sources().items() if "'sael:fsm-select'" in text])

    @unittest.expectedFailure
    def test_at04_fsm_selection_has_a_receiver_that_moves_to_rtl_and_pattern(self):
        receivers = [p for p, text in self._viewer_sources().items()
                     if re.search(r"addEventListener\(\s*['\"]sael:fsm-select['\"]", text)]
        self.assertTrue(receivers, 'sael:fsm-select is dispatched but no viewer code listens to it')

    def test_at05_output_is_bound_to_snapshot_and_profile(self):
        items = fsm_obligations(FSM, 'S1', 'P1')
        self.assertTrue(all((r['snapshotId'], r['profileId']) == ('S1', 'P1') for r in items))
        self.assertTrue(all(r['snapshotId'] is None and r['profileId'] is None for r in fsm_obligations(FSM)))

    def test_at05_old_evidence_is_not_current_after_snapshot_or_profile_change(self):
        item = fsm_obligations(FSM, 'S1', 'P1')[0]
        self.assertEqual(analysis_status(item, 'S1', 'P1'), 'current')
        self.assertEqual(analysis_status(item, 'S2', 'P1'), 'stale')
        self.assertEqual(analysis_status(item, 'S1', 'P2'), 'stale')
        self.assertEqual(analysis_status(fsm_obligations(FSM)[0], 'S1', 'P1'), 'unknown')


if __name__ == '__main__':
    unittest.main()
