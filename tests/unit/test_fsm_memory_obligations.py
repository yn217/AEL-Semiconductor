from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fsm_memory_obligations import fsm_obligations, memory_obligations

FSM = dict(
    states=[dict(id='IDLE'), dict(id='RUN')], events=['start', 'stop', 'reset'], concurrentEvents=[['start', 'reset']],
    transitions=[dict(id='T1', event='start', to='RUN', sourceAnchors=['A-START'], **{'from': 'IDLE'}),
                 dict(id='T2', event='reset', to='IDLE', sourceAnchors=['A-RESET'], **{'from': 'IDLE'}),
                 dict(id='T3', event='stop', to='IDLE', sourceAnchors=['A-STOP'], **{'from': 'RUN'}),
                 dict(id='T4', event='reset', to='IDLE', sourceAnchors=['A-RESET'], **{'from': 'RUN'}),
                 dict(id='T5', event='start', to='RUN', sourceAnchors=['A-HOLD'], **{'from': 'RUN'})])


def kinds(items, group=None):
    return sorted((r['kind'], tuple(sorted(r['scope'].items(), key=str))) for r in items if group in (None, r['group']))


class FsmTests(unittest.TestCase):
    def test_listed_transitions_holds_and_undefined_stay_separate(self):
        items = fsm_obligations(FSM)
        by_kind = {}
        for r in items:
            by_kind.setdefault((r['group'], r['kind']), []).append(r)
        self.assertEqual(len(by_kind[('obligation', 'fsm_transition')]), 3)     # T1, T3, T4 (T2 and T5 are self-loops)
        hold = by_kind[('obligation', 'fsm_hold')]
        self.assertEqual([(h['scope']['transition'], h['expected']) for h in hold], [('T2', 'IDLE'), ('T5', 'RUN')])  # explicit self-loops only
        undefined = by_kind[('gap', 'fsm_undefined')]
        self.assertEqual({(g['scope']['state'], g['scope']['event']) for g in undefined}, {('IDLE', 'stop')})
        self.assertNotIn(('obligation', 'fsm_illegal_transition'), by_kind)     # nothing is called illegal without a spec rule
        self.assertTrue(all(r['reviewState'] == 'candidate' and r['generated'] for r in items))

    def test_the_simultaneous_start_and_reset_priority_is_reported_as_undefined(self):
        gaps = [r for r in fsm_obligations(FSM) if r['kind'] == 'fsm_event_priority_undefined']
        self.assertEqual([g['scope'] for g in gaps], [dict(state='IDLE', events=['reset', 'start']), dict(state='RUN', events=['reset', 'start'])])
        self.assertEqual(gaps[0]['sourceAnchorRefs'], ['A-RESET', 'A-START'])
        decided = deepcopy(FSM)
        decided['eventPriority'] = [dict(events=['start', 'reset'], winner='reset', anchors=['A-PRIO'])]
        items = fsm_obligations(decided)
        self.assertFalse([r for r in items if r['kind'] == 'fsm_event_priority_undefined'])
        rule = next(r for r in items if r['kind'] == 'fsm_event_priority')
        self.assertEqual((rule['expected'], rule['sourceAnchorRefs']), ('reset', ['A-PRIO']))
        unsourced = deepcopy(FSM)
        unsourced['eventPriority'] = [dict(events=['start', 'reset'], winner='reset')]  # no anchor: not a rule
        self.assertTrue([r for r in fsm_obligations(unsourced) if r['kind'] == 'fsm_event_priority_undefined'])

    def test_hold_and_forbidden_policies_create_different_obligations(self):
        held = fsm_obligations(dict(FSM, holdPolicy='implicit_hold', policyAnchors=['A-POL']))
        self.assertEqual(len([r for r in held if r['kind'] == 'fsm_hold']), 3)    # T2, T5 plus IDLE/stop
        self.assertFalse([r for r in held if r['kind'] == 'fsm_undefined'])
        forbidden = fsm_obligations(dict(FSM, unlistedPolicy='forbidden', policyAnchors=['A-POL']))
        illegal = [r for r in forbidden if r['kind'] == 'fsm_illegal_transition']
        self.assertEqual([r['scope'] for r in illegal], [dict(state='IDLE', event='stop')])
        self.assertEqual(illegal[0]['sourceAnchorRefs'], ['A-POL'])
        self.assertFalse([r for r in forbidden if r['kind'] == 'fsm_hold' and r['scope'].get('transition') not in ('T2', 'T5')])

    def test_unordered_same_event_transitions_need_a_sourced_priority(self):
        two = deepcopy(FSM)
        two['transitions'].append(dict(id='T6', event='start', to='IDLE', sourceAnchors=['A-X'], **{'from': 'IDLE'}))
        self.assertTrue([r for r in fsm_obligations(two) if r['kind'] == 'fsm_priority_undefined'])
        for move in two['transitions']:
            if move['id'] in ('T1', 'T6'):
                move.update(priority=1 if move['id'] == 'T1' else 2, priorityAnchors=['A-P'])
        self.assertFalse([r for r in fsm_obligations(two) if r['kind'] == 'fsm_priority'])
        self.assertTrue([r for r in fsm_obligations(two) if r['kind'] == 'fsm_priority_undefined'])

    def test_malformed_input_is_a_value_error_and_duplicate_transition_ids_are_refused(self):
        move = dict(id='T1', event='start', to='RUN', **{'from': 'IDLE'})
        for bad in (dict(FSM, states=[{}]), dict(FSM, states=['A']), dict(FSM, transitions=[{'from': 'IDLE'}]),
                    dict(FSM, transitions=[dict(move), dict(move)]), dict(FSM, concurrentEvents=[5]),
                    dict(FSM, concurrentEvents=[['start']]), dict(FSM, eventPriority=['z']), dict(FSM, events=[['x']]),
                    None, [], 'fsm'):
            with self.assertRaises(ValueError, msg=bad):
                fsm_obligations(bad)
        for bad in (None, [], dict(MemoryTests.MEM, ports=['a']), dict(MemoryTests.MEM, ports=[dict(id='p')]),
                    dict(MemoryTests.MEM, ports=[dict(kind='w')]), dict(MemoryTests.MEM, ports=[dict(id='p', kind=None)])):
            with self.assertRaises(ValueError, msg=bad):
                memory_obligations(bad)

    def test_a_concurrent_event_with_no_listed_transition_is_a_gap_and_sourced_priority_is_recorded(self):
        half = dict(states=[dict(id='A'), dict(id='B')], events=['x', 'y'], concurrentEvents=[['x', 'y']],
                    transitions=[dict(id='T', event='x', to='B', sourceAnchors=['AX'], **{'from': 'A'})])
        gaps = [r for r in fsm_obligations(half) if r['kind'] == 'fsm_event_priority_undefined']
        self.assertEqual([g['scope']['state'] for g in gaps], ['A', 'B'])
        self.assertIn('no listed transition', gaps[0]['detail'])
        self.assertEqual(gaps[0]['sourceAnchorRefs'], ['AX'])
        ordered = deepcopy(FSM)
        ordered['transitions'].append(dict(id='T6', event='start', to='IDLE', sourceAnchors=['A-X'], **{'from': 'IDLE'}))
        for move in ordered['transitions']:
            if move['id'] in ('T1', 'T6'):
                move.update(priority=2 if move['id'] == 'T1' else 1, priorityAnchors=['A-P'])
        self.assertFalse([r for r in fsm_obligations(ordered) if r['kind'] == 'fsm_priority'])
        gap = next(r for r in fsm_obligations(ordered) if r['kind'] == 'fsm_priority_undefined')
        self.assertEqual(sorted(gap['sourceAnchorRefs']), ['A-START', 'A-X'])
        stray = deepcopy(FSM)
        stray['eventPriority'] = [dict(events=['start', 'reset'], winner='stop', anchors=['A-BAD'])]
        gap = next(r for r in fsm_obligations(stray) if r['kind'] == 'fsm_event_priority_undefined')
        self.assertIn('A-BAD', gap['sourceAnchorRefs'])

    def test_ids_are_stable_and_invalid_input_is_rejected(self):
        self.assertEqual([r['id'] for r in fsm_obligations(FSM)], [r['id'] for r in fsm_obligations(deepcopy(FSM))])
        self.assertEqual(len({r['id'] for r in fsm_obligations(FSM)}), len(fsm_obligations(FSM)))
        bad = [dict(FSM, states=[]), dict(FSM, events=['a', 'a']), dict(FSM, concurrentEvents=[['start', 'start']]),
               dict(FSM, concurrentEvents=[['start', 'nope']]),
               dict(FSM, transitions=[dict(id='X', event='start', to='NOPE', **{'from': 'IDLE'})])]
        for case in bad:
            with self.assertRaises(ValueError):
                fsm_obligations(case)


class FsmBindingAndReachTests(unittest.TestCase):
    def test_binding_and_reachability_with_declared_initial(self):
        f = deepcopy(FSM)
        self.assertTrue(all(r['snapshotId'] is None and r['profileId'] is None for r in fsm_obligations(f)))
        self.assertTrue(all(r['snapshotId'] == 's1' and r['profileId'] == 'p1' for r in fsm_obligations(f, 's1', 'p1')))
        f['states'].append(dict(id='LOOP'))
        f['transitions'].append(dict(id='TX', event=f['events'][0], to='LOOP', **{'from': 'LOOP'}))
        f['resetRule'] = dict(initial=f['states'][0]['id'])
        for policy in (dict(holdPolicy='implicit_hold'), dict(unlistedPolicy='forbidden')):
            closed = dict(f, policyAnchors=['A-POL'], **policy)
            self.assertEqual([r['scope']['state'] for r in fsm_obligations(closed) if r['kind'] == 'fsm_unreachable_state'], ['LOOP'])


class FsmConflictTests(unittest.TestCase):
    def test_conflicting_and_unsourced_policies(self):
        conflict = fsm_obligations(dict(FSM, holdPolicy='implicit_hold', unlistedPolicy='forbidden',
                                        policyAnchors=['A']))
        self.assertTrue(any(r['kind'] == 'fsm_policy_conflict' for r in conflict))
        unknown = fsm_obligations(dict(FSM, holdPolicy='implicit_hold'))
        self.assertTrue(any(r['kind'] == 'fsm_policy_unsourced' for r in unknown))

    def test_priority_conflict_and_distinct_actions(self):
        fsm = dict(FSM, concurrentEvents=[['start', 'reset']],
                   eventPriority=[dict(events=['start', 'reset'], winner='start', anchors=['A']),
                                  dict(events=['reset', 'start'], winner='reset', anchors=['B'])])
        self.assertTrue(any(r['kind'] == 'fsm_event_priority_conflict' for r in fsm_obligations(fsm)))


class MemoryTests(unittest.TestCase):
    MEM = dict(depth=8, width=32, sourceAnchors=['A-MEM'], ports=[dict(id='w0', kind='w'), dict(id='r0', kind='r')])

    def test_invalid_ports_and_unsourced_obligations(self):
        for ports in ([dict(id='p', kind='wrong')], [dict(id='p', kind='r'), dict(id='p', kind='w')]):
            with self.assertRaises(ValueError):
                memory_obligations(dict(self.MEM, ports=ports))
        items = memory_obligations(dict(self.MEM, sourceAnchors=[]))
        self.assertFalse(any(r['group'] == 'obligation' for r in items))

    def test_boundary_retention_and_same_address_are_separate_and_undefined_is_not_filled(self):
        items = memory_obligations(self.MEM)
        self.assertEqual(sorted((r['group'], r['kind']) for r in items),
                         [('gap', 'mem_out_of_range_undefined'), ('gap', 'mem_same_address_undefined'),
                          ('obligation', 'mem_boundary'), ('obligation', 'mem_boundary'),
                          ('obligation', 'mem_idle_retention'), ('obligation', 'mem_retention')])
        self.assertEqual(sorted(r['scope']['address'] for r in items if r['kind'] == 'mem_boundary'), [0, 7])
        self.assertEqual(next(r for r in items if r['kind'] == 'mem_out_of_range_undefined')['scope'], dict(address=8))

    def test_stated_policies_become_obligations_with_the_stated_expectation(self):
        for policy in ('old', 'new', 'no_change'):
            items = memory_obligations(dict(self.MEM, sameAddressPolicy=policy, outOfRangePolicy='error'))
            same = next(r for r in items if r['kind'] == 'mem_same_address')
            self.assertEqual((same['group'], same['expected']), ('obligation', policy))
            self.assertFalse([r for r in items if r['group'] == 'gap'])
        with self.subTest('unknown policy is undefined'):
            items = memory_obligations(dict(self.MEM, sameAddressPolicy='whatever'))
            self.assertTrue([r for r in items if r['kind'] == 'mem_same_address_undefined'])

    def test_two_write_ports_and_byte_masks(self):
        two = dict(self.MEM, ports=[dict(id='w0', kind='w'), dict(id='w1', kind='w'), dict(id='r0', kind='rw')], byteMask=True)
        items = memory_obligations(two)
        self.assertTrue([r for r in items if r['kind'] == 'mem_write_collision_undefined'])
        self.assertTrue([r for r in items if r['kind'] == 'mem_mask_isolation'])
        stated = memory_obligations(dict(two, writeCollisionPolicy='port_priority'))
        self.assertEqual(next(r for r in stated if r['kind'] == 'mem_write_collision')['expected'], 'port_priority')
        read_only = memory_obligations(dict(self.MEM, ports=[dict(id='r0', kind='r')]))
        self.assertFalse([r for r in read_only if r['kind'] in ('mem_retention', 'mem_same_address_undefined')])

    def test_single_entry_memory_and_invalid_sizes(self):
        one = memory_obligations(dict(self.MEM, depth=1))
        self.assertEqual([r['scope']['address'] for r in one if r['kind'] == 'mem_boundary'], [0])  # 0 == depth-1: once
        for bad in (dict(depth=0), dict(depth=True), dict(width=0), dict(width='8'), dict(depth=None)):
            with self.assertRaises(ValueError, msg=bad):
                memory_obligations(dict(self.MEM, **bad))


if __name__ == '__main__':
    unittest.main()
