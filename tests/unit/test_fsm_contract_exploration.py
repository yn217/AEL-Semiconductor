from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from types import SimpleNamespace
from fsm_contract_exploration import explore_fsm
from interaction_cases import fsm_candidate_queue, mark_fsm_stale, register_fsm_candidates
from coverage_report import map_fsm_candidates
from decision_table import fsm_candidate_rows
from exploration_plan import new_cursor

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
    def test_paged_state_events_keep_identity_and_scope(self):
        spec = dict(FSM, id='FSM-A', snapshotId='S1', profileId='P', instanceScope=['top'])
        whole = explore_fsm(spec)
        first = explore_fsm(spec, limit=4)
        second = explore_fsm(spec, limit=10, offset=first['nextOffset'])
        self.assertIsNone(second['nextOffset'])
        self.assertEqual({t['id'] for t in of(first, 'state_event') + of(second, 'state_event')},
                         {t['id'] for t in of(whole, 'state_event')})
        other = explore_fsm(dict(spec, instanceScope=['other']))
        self.assertTrue({t['id'] for t in whole['targets']}.isdisjoint(t['id'] for t in other['targets']))

    def test_large_axis_product_is_bounded_before_expansion(self):
        values = [str(i) for i in range(1000)]
        result = explore_fsm(dict(FSM, axes=dict(reset=values, space=values, error=values)), limit=2)
        self.assertEqual(len(of(result, 'state_event')), 2)
        self.assertEqual(result['stateEventTotal'], 9 * 10**9)
        self.assertEqual(result['stateEventTruncated'], 9 * 10**9 - 2)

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
        self.assertEqual(t['obligationRefs'], [])  # the undefined-gap candidate is kept apart from 09 obligations
        self.assertTrue(t['gapRefs'])

    def test_simultaneous_start_reset_links_to_the_priority_gap(self):
        r = explore_fsm(FSM)
        t = next(t for t in of(r, 'start_x_abort_reset') if t['scope'] == dict(state='IDLE', events=['start', 'reset']))
        self.assertEqual(t['obligationRefs'], [])
        self.assertTrue(t['gapRefs'])
        self.assertEqual(t['aspects']['state']['expected'], 'unknown')
        no_link = next(t for t in of(r, 'start_x_abort_reset') if t['scope']['events'] == ['start', 'abort'])
        self.assertEqual(no_link['gap'], 'no_09_obligation_mapped')

    def test_axes_multiply_and_undeclared_axes_are_unexplored(self):
        r = explore_fsm(dict(FSM, axes=dict(space=['free', 'full'], error=['none', 'error'])))
        self.assertEqual(len(of(r, 'state_event')), 36)
        self.assertEqual({t['aspects']['state']['expected'] for t in of(r, 'state_event')}, {'unknown'})
        self.assertEqual([a['axis'] for a in r['axesNotDeclared']], ['reset', 'timing'])
        self.assertEqual(r['axesDeclared'], ['space', 'error'])

    def test_timing_axis_multiplies_and_is_registered_with_its_value(self):
        r = explore_fsm(dict(FSM, axes=dict(timing=['same_cycle', 'next_cycle'])))
        self.assertEqual(len(of(r, 'state_event')), 18)
        self.assertEqual(r['axesDeclared'], ['timing'])
        self.assertEqual({t['axisValues']['timing'] for t in of(r, 'state_event')}, {'same_cycle', 'next_cycle'})
        registered = register_fsm_candidates(r['targets'], None)['registered']
        self.assertIn('same_cycle', {x['axisValues']['timing'] for x in registered if x['kind'] == 'state_event'})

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

    def test_registration_to_33_35_keeps_gaps_and_unknowns(self):
        r = explore_fsm(dict(FSM, profileId='p', snapshotId='s1', outOfScope=[
            dict(target='done_x_restart', reason='n/a', anchors=['A-X'])]))
        reg = register_fsm_candidates(r['targets'], 'p', 's1')
        self.assertEqual((len(reg['registered']), reg['rejected'], reg['behaviorVerified']), (len(r['targets']), [], False))
        by_id = {x['id']: x for x in reg['registered']}
        gap = next(t for t in of(r, 'start_x_abort_reset') if t['scope']['events'] == ['start', 'abort'])
        self.assertEqual(by_id[gap['id']]['reason'], 'no_09_obligation_mapped')
        self.assertEqual(by_id[gap['id']]['obligationRefs'], [])
        self.assertIn('state', by_id[gap['id']]['unknownChannels'])
        done = of(r, 'done_x_restart')[0]
        self.assertEqual(by_id[done['id']]['explorationState'], 'out_of_scope')
        self.assertEqual(by_id[done['id']]['exclusion']['anchors'], ['A-X'])
        self.assertEqual({x['reviewState'] for x in reg['registered']}, {'candidate'})

    def test_registration_rejects_other_profile_version_and_duplicates(self):
        r = explore_fsm(dict(FSM, profileId='p', snapshotId='s1'))
        self.assertEqual(len(register_fsm_candidates(r['targets'], 'q', 's1')['rejected']), len(r['targets']))
        self.assertEqual({x['reason'] for x in register_fsm_candidates(r['targets'], 'p', 's2')['rejected']},
                         {'version_mismatch'})
        unbound = explore_fsm(FSM)['targets']
        self.assertEqual({x['reason'] for x in register_fsm_candidates(unbound, 'p')['rejected']}, {'profile_mismatch'})
        self.assertEqual(len(register_fsm_candidates(unbound, None)['registered']), len(unbound))
        with self.assertRaises(ValueError):
            register_fsm_candidates(r['targets'] * 2, 'p')

    def test_pre_state_guards_are_handed_to_registration(self):
        r = explore_fsm(dict(FSM, profileId='p'))
        registered = register_fsm_candidates(r['targets'], 'p', guard_payloads=r['guardPayloads'])['registered']
        idle = next(x for x in registered if x['scope'].get('state') == 'IDLE')
        self.assertEqual([p['transition'] for p in idle['guardPayloads']], [p['transition'] for p in r['guardPayloads']['IDLE']])
        self.assertIsNone(register_fsm_candidates(r['targets'], 'p')['registered'][0]['guardPayloads'])

    def test_mapping_to_09_obligations(self):
        r = explore_fsm(dict(FSM, profileId='p'))
        reg = register_fsm_candidates(r['targets'], 'p')['registered']
        linked = next(x for x in reg if x['obligationRefs'])
        unlinked = next(x for x in reg if not x['obligationRefs'])
        known = linked['obligationRefs'][0]
        model = SimpleNamespace(profile='p', by_kind={'VerificationObligation': [
            dict(id=known, profileId='p'), dict(id='OB-EXTRA', profileId='p'),
            dict(id=linked['obligationRefs'][-1], profileId='other')]})
        res = map_fsm_candidates(model, reg)
        self.assertEqual(res['mapped'][linked['id']], [known])
        self.assertIn(unlinked['id'], res['unmapped'])
        self.assertIn('OB-EXTRA', res['obligationsWithoutCandidate'])
        self.assertNotIn(known, res['obligationsWithoutCandidate'])
        empty = map_fsm_candidates(SimpleNamespace(profile='p', by_kind={'VerificationObligation': []}), reg)
        self.assertEqual(empty['mapped'], {})

    def test_transition_without_source_anchor_leaves_expectations_unknown(self):
        f = deepcopy(FSM)
        del f['transitions'][0]['sourceAnchors']
        t = next(t for t in of(explore_fsm(f), 'state_event') if t['scope'] == dict(state='IDLE', event='start'))
        self.assertEqual(t['aspects']['state'], dict(expected='unknown', basis='not_stated'))
        anchored = next(t for t in of(explore_fsm(FSM), 'state_event') if t['scope'] == dict(state='IDLE', event='start'))
        self.assertEqual(anchored['aspects']['state'], dict(expected='RUN', basis='spec'))
        self.assertEqual(anchored['sourceAnchors'], ['A1'])
        self.assertIsNone(anchored['instanceScope'])
        scoped = explore_fsm(dict(FSM, instanceScope='u_fifo'))
        self.assertEqual(of(scoped, 'state_event')[0]['instanceScope'], 'u_fifo')

    def test_implicit_hold_keeps_the_state_only_when_stated(self):
        def unlisted_reset(result):
            return next(t for t in of(result, 'state_event') if t['scope'] == dict(state='RUN', event='reset'))
        held = unlisted_reset(explore_fsm(dict(FSM, holdPolicy='implicit_hold', policyAnchors=['H1'])))
        self.assertEqual(held['aspects']['state'], dict(expected='RUN', basis='spec'))
        self.assertEqual(held['aspects']['output'], dict(expected='unknown', basis='not_stated'))
        self.assertEqual(unlisted_reset(explore_fsm(FSM))['aspects']['state']['expected'], 'unknown')
        unanchored = unlisted_reset(explore_fsm(dict(FSM, holdPolicy='implicit_hold')))
        self.assertEqual(unanchored['aspects']['state'], dict(expected='unknown', basis='not_stated'))

    def test_output_and_resource_are_check_units_apart_from_state(self):
        f = deepcopy(FSM)
        f['transitions'][0]['actions'] = ['cnt=1']
        r = explore_fsm(f)
        abort = next(t for t in of(r, 'state_event') if t['scope'] == dict(state='RUN', event='abort'))
        units = {u['aspect']: u for u in abort['checkUnits']}
        self.assertEqual(units['output'], dict(aspect='output', expected='busy=0', basis='spec', obligationRefs=[],
                                               gap='no_09_obligation_for_aspect'))
        self.assertIsNone(units['state']['gap'])
        self.assertTrue(units['state']['obligationRefs'])
        start = next(t for t in of(r, 'state_event') if t['scope'] == dict(state='IDLE', event='start'))
        resource = next(u for u in start['checkUnits'] if u['aspect'] == 'resource')
        self.assertEqual((resource['expected'], resource['gap']), (['cnt=1'], None))
        self.assertTrue(resource['obligationRefs'])
        reg = register_fsm_candidates(r['targets'], None)['registered']
        self.assertEqual(next(x for x in reg if x['id'] == start['id'])['checkUnits'], start['checkUnits'])
        rows, _ = fsm_candidate_rows('T33', None, reg)
        self.assertEqual(next(x for x in rows if x['candidateId'] == start['id'])['checkUnits'], start['checkUnits'])

    def test_actions_are_judged_as_resource_apart_from_state(self):
        f = deepcopy(FSM)
        f['transitions'][0]['actions'] = ['cnt=1']
        t = next(t for t in of(explore_fsm(f), 'state_event') if t['scope'] == dict(state='IDLE', event='start'))
        self.assertEqual(t['aspects']['resource'], dict(expected=['cnt=1'], basis='spec'))
        self.assertEqual(t['aspects']['state']['expected'], 'RUN')
        abort = next(t for t in of(explore_fsm(f), 'state_event') if t['scope'] == dict(state='RUN', event='abort'))
        self.assertEqual(abort['aspects']['resource']['expected'], 'unknown')

    def test_changed_spec_marks_registrations_stale(self):
        reg = register_fsm_candidates(explore_fsm(dict(FSM, profileId='p'))['targets'], 'p')['registered']
        changed = deepcopy(FSM)
        changed['transitions'][0]['outputs'] = 'busy=1'
        new_digest = explore_fsm(dict(changed, profileId='p'))['targets'][0]['specDigest']
        self.assertEqual({x['explorationState'] for x in mark_fsm_stale(reg, new_digest)}, {'stale'})
        same = explore_fsm(dict(FSM, profileId='p'))['targets'][0]['specDigest']
        self.assertEqual({x['explorationState'] for x in mark_fsm_stale(reg, same)}, {'unexplored'})

    def test_gap_only_target_is_not_linked_to_09(self):
        r = explore_fsm(dict(FSM, profileId='p'))
        gap_only = next(t for t in of(r, 'state_event') if t['scope'] == dict(state='RUN', event='reset'))
        self.assertEqual((gap_only['obligationRefs'], gap_only['gap']), ([], 'no_09_obligation_mapped'))
        linked = next(t for t in of(r, 'state_event') if t['scope'] == dict(state='IDLE', event='start'))
        self.assertTrue(linked['obligationRefs'])
        self.assertEqual(linked['gapRefs'], [])

    def test_33_rows_and_35_queue_skip_out_of_scope_and_page_by_cursor(self):
        r = explore_fsm(dict(FSM, profileId='p', outOfScope=[dict(target='done_x_restart', reason='n/a', anchors=['A-X'])]))
        reg = register_fsm_candidates(r['targets'], 'p')['registered']
        expected = sorted(x['id'] for x in reg if x['explorationState'] == 'unexplored')
        rows, registrations = fsm_candidate_rows('T33', 'p', reg)
        self.assertEqual(set(registrations), set(expected))
        self.assertTrue(all(row['verified'] is False and row['specificationState'] == 'unknown' for row in rows))
        plan, cursor, seen = dict(id='P', revision=1), new_cursor('P', 1), []
        while not cursor['exhausted']:
            items, cursor = fsm_candidate_queue(plan, cursor, reg, size=3)
            seen += [item['value'] for item in items]
        self.assertEqual(seen, expected)
        with self.assertRaises(ValueError):
            fsm_candidate_queue(dict(id='OTHER', revision=1), new_cursor('P', 1), reg)


if __name__ == '__main__':
    unittest.main()
