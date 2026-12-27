from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fsm_contract import analyze_fsm, analysis_status, build_sync_model, select, evidence_status


def T(i, frm, to, guard, **kw):
    return dict(id=i, to=to, guard=guard, sourceAnchors=['A-' + i], **{'from': frm}, **kw)


FSM = dict(
    stateWidth=2, resetRule=dict(initial='IDLE'), signals=dict(start=[0, 1], reset=[0, 1]),
    states=[dict(id='IDLE', encoding=0), dict(id='RUN', encoding=1)],
    transitions=[T('T1', 'IDLE', 'RUN', dict(start=1)), T('T2', 'IDLE', 'IDLE', dict(reset=1), actions=[]),
                 T('T3', 'RUN', 'IDLE', dict(reset=1)), T('T4', 'RUN', 'RUN', dict(reset=0), actions=['busy'])])


def codes(r, key):
    return sorted(d['code'] for d in r[key])


class Tests(unittest.TestCase):
    def test_sparse_wide_encoding_and_context_mismatch(self):
        f = dict(FSM, stateWidth=1000, snapshotId='S', profileId='P')
        result = analyze_fsm(f, snapshot='S', profile='P')
        scope = result['illegalEncoding'][0]['scope']
        self.assertEqual(scope['unusedCount'], (1 << 1000) - 2)
        self.assertEqual(scope['unusedRanges'], [[2, (1 << 1000) - 1]])
        with self.assertRaises(ValueError):
            analyze_fsm(f, snapshot='OTHER', profile='P')
        self.assertEqual(analyze_fsm(dict(f, stateWidth=10**9))['illegalEncoding'][0]['code'], 'illegal_unknown')

    def test_guard_bool_and_integer_are_distinct(self):
        f = deepcopy(FSM)
        f['transitions'][0]['guard'] = dict(start=True)
        self.assertIn('guard_unknown', codes(analyze_fsm(f), 'guards'))
        f['signals']['start'] = [0, 0, 1]
        self.assertEqual(codes(analyze_fsm(f), 'guards'), ['guard_domain_unknown'])

    def test_idle_start_reset_overlap_is_not_resolved(self):
        r = analyze_fsm(FSM)
        ov = [d for d in r['guards'] if d['code'] == 'guard_overlap_unresolved']
        self.assertEqual(len(ov), 1)
        self.assertEqual(ov[0]['scope']['transitions'], ['T1', 'T2'])
        self.assertNotIn('winner', ov[0]['scope'])
        holes = [d for d in r['guards'] if d['code'] == 'guard_hole']
        self.assertEqual([(h['scope']['state'], h['severity']) for h in holes], [('IDLE', 'unknown')])   # RUN is fully covered

    def test_priority_values_do_not_pick_a_winner_without_stated_direction(self):
        f = deepcopy(FSM)
        f['holdPolicy'] = 'implicit_hold'
        f['transitions'][0].update(priority=2, priorityAnchors=['P1'])
        f['transitions'][1].update(priority=1, priorityAnchors=['P2'])
        r = analyze_fsm(f)
        overlap = [d for d in r['guards'] if d['code'] == 'guard_overlap_unresolved']
        self.assertEqual(len(overlap), 1)
        self.assertNotIn('winner', overlap[0]['scope'])
        self.assertEqual([d['code'] for d in r['guards'] if d['code'].startswith('guard_hole')], ['guard_hole'])

    def test_hold_rule_is_taken_only_with_source_anchor(self):
        f = deepcopy(FSM)
        f['holdPolicy'] = 'implicit_hold'
        held = [d for d in analyze_fsm(f)['guards'] if d['code'] == 'guard_hole']
        self.assertEqual([d['severity'] for d in held], ['unknown'])
        f['holdPolicyAnchors'] = ['H1']
        r = analyze_fsm(f)
        self.assertEqual(codes(r, 'guards').count('guard_hole_held_by_rule'), 1)
        self.assertNotIn('guard_hole', codes(r, 'guards'))
        self.assertEqual([d['sourceAnchorRefs'] for d in r['guards'] if d['code'] == 'guard_hole_held_by_rule'], [['H1']])

    def test_duplicate_and_out_of_width_encoding(self):
        f = deepcopy(FSM)
        f['states'] += [dict(id='X', encoding=1), dict(id='Y', encoding=4)]
        self.assertEqual(codes(analyze_fsm(f), 'encoding'), ['encoding_duplicate', 'encoding_out_of_width'])
        f['stateWidth'] = None
        self.assertEqual(codes(analyze_fsm(f), 'encoding'), ['width_unknown'])

    def test_references_and_initial(self):
        f = deepcopy(FSM)
        f['transitions'].append(T('T9', 'RUN', 'GONE', dict(reset=1)))
        f['resetRule'] = {}
        r = analyze_fsm(f)
        self.assertEqual(codes(r, 'references'), ['initial_unknown', 'transition_ref_missing'])
        self.assertEqual(codes(r, 'reachability'), ['reachability_unknown'])
        f['resetRule'] = dict(initial='NOPE')
        self.assertIn('initial_unknown_state', codes(analyze_fsm(f), 'references'))

    def test_unreachable_is_separate_from_illegal_recovery(self):
        f = deepcopy(FSM)
        f['states'].append(dict(id='ISLAND', encoding=2))
        r = analyze_fsm(f)
        self.assertEqual([d['scope']['state'] for d in r['reachability']], ['ISLAND'])
        self.assertEqual(r['illegalEncoding'][0]['code'], 'illegal_recovery_undefined')
        self.assertEqual(r['illegalEncoding'][0]['scope']['unused'], [3])
        f['illegalStatePolicy'] = dict(recoverTo='IDLE')
        self.assertEqual(analyze_fsm(f)['illegalEncoding'][0]['code'], 'illegal_recovery_unanchored')
        f['illegalStatePolicy'] = dict(recoverTo='IDLE', anchors=['A-REC'])
        r = analyze_fsm(f)
        self.assertEqual(r['illegalEncoding'][0]['code'], 'illegal_recovery_stated')
        self.assertEqual(len(r['reachability']), 1)

    def test_state_update_and_effects_are_separate_expectations(self):
        ex = {(e['transition'], e['kind']): e for e in analyze_fsm(FSM)['expectations']}
        self.assertEqual(ex[('T2', 'state_hold')]['expected'], 'IDLE')
        self.assertEqual(ex[('T4', 'effect')]['expected'], ['busy'])
        self.assertIsNone(ex[('T1', 'effect_unknown')]['expected'])

    def test_missing_guard_or_domain_is_unknown(self):
        f = deepcopy(FSM)
        f['transitions'][0]['guard'] = None
        self.assertIn('guard_unknown', codes(analyze_fsm(f), 'guards'))
        f['signals'] = None
        self.assertEqual(codes(analyze_fsm(f), 'guards'), ['guard_domain_unknown'])
        f['signals'] = {'a': list(range(100)), 'b': list(range(100))}
        self.assertEqual(codes(analyze_fsm(f), 'guards'), ['guard_domain_too_large'])

    def test_malformed_input_and_guard_payloads(self):
        for bad in (None, dict(states=[]), dict(states=[dict(id=1)]), dict(states=[dict(id='A')], transitions=[dict()])):
            with self.assertRaises(ValueError):
                analyze_fsm(bad)
        self.assertEqual([e['transition'] for e in analyze_fsm(FSM)['guardPayloads']['IDLE']], ['T1', 'T2'])

    def test_analysis_is_bound_to_snapshot_and_profile(self):
        r = analyze_fsm(FSM, snapshot='s1', profile='p1')
        self.assertEqual((r['snapshotId'], r['profileId']), ('s1', 'p1'))
        self.assertEqual(analysis_status(r, 's1', 'p1'), 'current')
        self.assertEqual(analysis_status(r, 's2', 'p1'), 'stale')
        self.assertEqual(analysis_status(r, 's1', 'p2'), 'stale')
        unbound = analyze_fsm(FSM)
        self.assertIsNone(unbound['snapshotId'])
        self.assertEqual(analysis_status(unbound, 's1', 'p1'), 'unknown')
        self.assertEqual(analysis_status(r, '', 'p1'), 'unknown')
        self.assertEqual(analyze_fsm(dict(FSM, snapshotId='sx', profileId='px'))['snapshotId'], 'sx')


SYNC_FSM = dict(transitions=[dict(id='T1', event='start', to='RUN', **{'from': 'IDLE'}),
                        dict(id='T2', event='stop', to='IDLE', **{'from': 'RUN'})])
LINKS = [dict(id='L1', view='table', transitionId='T1', anchors=['A1']),
         dict(id='L2', view='diagram', transitionId='T1'),
         dict(id='L3', view='rtl_case', transitionId='T1', anchors=['R1']),
         dict(id='L4', view='sva', transitionId='T1', anchors=['S1'])]


class FsmContractTests(unittest.TestCase):
    def model(self, fsm=SYNC_FSM, links=LINKS, snap='s1', profile='p1'):
        return build_sync_model(fsm, links, snap, profile)

    def test_selection_reaches_every_view_and_reverse(self):
        m = self.model()
        sel = select(m, 'T1', view='table')
        self.assertEqual(sel['cell'], ['IDLE', 'start'])
        self.assertEqual(sel['targets']['rtl_case'][0]['anchors'], ['R1'])
        self.assertEqual(select(m, link_id='L4')['transitionId'], 'T1')

    def test_missing_views_are_unknown_not_guessed(self):
        sel = select(self.model(), 'T2')
        self.assertTrue(all(t['status'] == 'unknown' for t in sel['targets'].values()))
        self.assertEqual(self.model()['transitions']['T1']['missing'], ['rtl_if'])

    def test_layout_changes_keep_meaning(self):
        a = self.model()
        b = self.model(dict(transitions=list(reversed(SYNC_FSM['transitions'])), x=5, order=[2, 1]), list(reversed(LINKS)))
        self.assertEqual(a['semanticDigest'], b['semanticDigest'])
        c = self.model(dict(transitions=[dict(SYNC_FSM['transitions'][0], to='IDLE'), SYNC_FSM['transitions'][1]]))
        self.assertNotEqual(a['semanticDigest'], c['semanticDigest'])

    def test_snapshot_or_profile_change_makes_evidence_stale(self):
        m = self.model()
        self.assertEqual(evidence_status(m, dict(snapshot='s1', profile='p1')), 'current')
        self.assertEqual(evidence_status(m, dict(snapshot='s0', profile='p1')), 'stale')
        self.assertEqual(evidence_status(m, dict(snapshot='s1', profile='p2')), 'stale')
        self.assertEqual(evidence_status(m, {}), 'unknown')
        self.assertNotEqual(self.model(snap='s2')['semanticDigest'], m['semanticDigest'])

    def test_invalid_input_rejected(self):
        bad = [dict(links=[dict(id='X', view='table', transitionId='NOPE')]),
               dict(links=[dict(id='X', view='bogus', transitionId='T1')]),
               dict(links=[LINKS[0], LINKS[0]]),
               dict(fsm=dict(transitions=[SYNC_FSM['transitions'][0]] * 2)),
               dict(snap=''), dict(profile='')]
        for kw in bad:
            with self.assertRaises(ValueError, msg=kw):
                self.model(**kw)
        with self.assertRaises(ValueError):
            select(self.model(), 'NOPE')
        with self.assertRaises(ValueError):
            select(self.model(), link_id='NOPE')


if __name__ == '__main__':
    unittest.main()
