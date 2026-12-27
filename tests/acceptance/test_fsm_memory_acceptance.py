from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fsm_memory_obligations import (build_record, classify_accesses, fsm_obligations, memory_obligations,
                                    memory_port_combinations, record_status, same_address_result)

FSM = dict(
    states=[dict(id='IDLE', encoding=0), dict(id='RUN', encoding=1), dict(id='DONE', encoding=2)],
    stateWidth=2, initialState='IDLE', events=['start', 'stop'], holdPolicy='implicit_hold', policyAnchors=['A-POL'],
    transitions=[dict(id='T1', event='start', to='RUN', actions=['busy'], sourceAnchors=['A1'], **{'from': 'IDLE'}),
                 dict(id='T2', event='stop', to='IDLE', actions=[], sourceAnchors=['A2'], **{'from': 'RUN'})])
MEM = dict(depth=8, width=16, byteMask=True, sourceAnchors=['A-MEM'],
           ports=[dict(id='w0', kind='w', domainRef='clkA'), dict(id='w1', kind='w', domainRef='clkA'),
                  dict(id='r0', kind='r', domainRef='clkA', readLatency=1)])


def kinds(items, kind):
    return [r for r in items if r['kind'] == kind]


class FsmAcceptance(unittest.TestCase):
    def test_d03_duplicate_or_misfit_state_codes_are_refused(self):
        self.assertTrue(fsm_obligations(FSM))
        dup = deepcopy(FSM)
        dup['states'][2]['encoding'] = 1
        with self.assertRaisesRegex(ValueError, 'Duplicate state encoding'):
            fsm_obligations(dup)
        wide = deepcopy(FSM)
        wide['states'][2]['encoding'] = 4
        with self.assertRaisesRegex(ValueError, 'stateWidth'):
            fsm_obligations(wide)
        for bad in (-1, True, 1.5, ''):
            case = deepcopy(FSM)
            case['states'][2]['encoding'] = bad
            with self.assertRaises(ValueError, msg=bad):
                fsm_obligations(case)
        with self.assertRaises(ValueError):
            fsm_obligations(dict(FSM, initialState='NOPE'))

    def test_d04_unreachable_is_a_finding_and_unjudged_is_unknown(self):
        items = fsm_obligations(FSM)
        unreachable = kinds(items, 'fsm_unreachable_state')
        self.assertEqual([(r['group'], r['scope']['state']) for r in unreachable], [('diagnostic', 'DONE')])
        self.assertFalse(kinds(items, 'fsm_reachability_unknown'))
        no_initial = deepcopy(FSM)
        del no_initial['initialState']
        items = fsm_obligations(no_initial)
        self.assertFalse(kinds(items, 'fsm_unreachable_state'))
        self.assertEqual({r['group'] for r in kinds(items, 'fsm_reachability_unknown')}, {'unknown'})
        self.assertEqual(len(kinds(items, 'fsm_reachability_unknown')), 3)
        silent = deepcopy(FSM)
        del silent['holdPolicy']
        items = fsm_obligations(silent)   # spec is silent for pairs, so DONE is not declared unreachable
        self.assertFalse(kinds(items, 'fsm_unreachable_state'))
        self.assertEqual([r['scope']['state'] for r in kinds(items, 'fsm_reachability_unknown')], ['DONE'])
        reachable = deepcopy(FSM)
        reachable['transitions'].append(dict(id='T3', event='stop', to='DONE', actions=[], **{'from': 'IDLE'}))
        self.assertFalse(kinds(fsm_obligations(reachable), 'fsm_unreachable_state'))

    def test_d04_initial_state_has_one_reference_and_one_reachability_path(self):
        as_reset = deepcopy(FSM)
        del as_reset['initialState']
        as_reset['resetRule'] = dict(initial='IDLE')
        for variant in (FSM, as_reset):
            items = fsm_obligations(variant)
            self.assertFalse(kinds(items, 'fsm_unreachable'))
            self.assertFalse(kinds(items, 'fsm_reachability_unknown'))
            unreachable = kinds(items, 'fsm_unreachable_state')
            self.assertEqual([(r['group'], r['scope']['state'], r['scope']['initial']) for r in unreachable],
                             [('diagnostic', 'DONE', 'IDLE')])
            self.assertEqual(unreachable[0]['sourceAnchorRefs'], ['A1', 'A2'])
        self.assertEqual(fsm_obligations(FSM), fsm_obligations(as_reset))
        conflict = dict(FSM, resetRule=dict(initial='RUN'))
        with self.assertRaisesRegex(ValueError, 'disagree'):
            fsm_obligations(conflict)
        with self.assertRaisesRegex(ValueError, 'not a known state'):
            fsm_obligations(dict(as_reset, resetRule=dict(initial='NOPE')))

    def test_d05_self_loop_keeps_its_side_effects_apart_from_the_state(self):
        loop = deepcopy(FSM)
        loop['transitions'].append(dict(id='T3', event='start', to='RUN', actions=['busy', 'count'], sourceAnchors=['A3'], **{'from': 'RUN'}))
        items = fsm_obligations(loop)
        action = kinds(items, 'fsm_self_loop_action')
        self.assertEqual([(r['scope']['transition'], r['expected']) for r in action], [('T3', ['busy', 'count'])])
        self.assertEqual([r['expected'] for r in kinds(items, 'fsm_hold') if r['scope'].get('transition') == 'T3'], ['RUN'])
        self.assertEqual([r['scope']['transition'] for r in kinds(items, 'fsm_action')], ['T1', 'T2'])
        loop['transitions'][-1].pop('actions')
        gap = kinds(fsm_obligations(loop), 'fsm_self_loop_action_undefined')
        self.assertEqual([(g['group'], g['scope']['transition']) for g in gap], [('gap', 'T3')])
        loop['transitions'][-1]['actions'] = 'busy'
        with self.assertRaises(ValueError):
            fsm_obligations(loop)

    def test_at02_fault_injection_is_detected_with_its_evidence(self):
        base = deepcopy(FSM)
        base['events'].append('reset')
        base['concurrentEvents'] = [['start', 'reset']]
        base['transitions'].append(dict(id='T3', event='reset', to='IDLE', actions=[], sourceAnchors=['A3'], **{'from': 'IDLE'}))
        base['eventPriority'] = [dict(events=['start', 'reset'], winner='reset', anchors=['A-PRIO'])]
        self.assertFalse([r for r in fsm_obligations(base) if r['group'] in ('gap',) and r['kind'].endswith('priority_undefined')])
        faults = {
            'priority removed': (lambda s: s.pop('eventPriority'), 'fsm_event_priority_undefined'),
            'priority loses its anchor': (lambda s: s['eventPriority'][0].pop('anchors'), 'fsm_event_priority_undefined'),
            'policy removed': (lambda s: (s.pop('holdPolicy'), s.pop('policyAnchors')), 'fsm_undefined'),
            'self-loop action removed': (lambda s: s['transitions'].append(
                dict(id='T9', event='stop', to='IDLE', sourceAnchors=['A9'], **{'from': 'IDLE'})), 'fsm_self_loop_action_undefined'),
            'competing transition': (lambda s: s['transitions'].append(
                dict(id='T9', event='start', to='DONE', sourceAnchors=['A9'], **{'from': 'IDLE'})), 'fsm_priority_undefined'),
        }
        for name, (inject, expected) in faults.items():
            broken = deepcopy(base)
            inject(broken)
            found = kinds(fsm_obligations(broken), expected)
            self.assertTrue(found, name)
            self.assertTrue(all(r['reviewState'] == 'candidate' for r in found), name)
        broken = deepcopy(base)
        broken['transitions'].append(dict(id='T9', event='start', to='DONE', sourceAnchors=['A9'], **{'from': 'IDLE'}))
        self.assertIn('A9', kinds(fsm_obligations(broken), 'fsm_priority_undefined')[0]['sourceAnchorRefs'])

    def test_at03_gap_unknown_and_diagnostic_are_not_mixed(self):
        silent = deepcopy(FSM)
        del silent['holdPolicy']
        items = fsm_obligations(silent)
        self.assertEqual({r['group'] for r in kinds(items, 'fsm_undefined')}, {'gap'})
        self.assertEqual({r['group'] for r in kinds(items, 'fsm_reachability_unknown')}, {'unknown'})
        self.assertEqual({r['group'] for r in kinds(fsm_obligations(FSM), 'fsm_unreachable_state')}, {'diagnostic'})
        every = items + fsm_obligations(FSM)
        self.assertEqual(len({r['id'][:4] for r in every}), len({r['group'] for r in every}))


class MemoryAcceptance(unittest.TestCase):
    def test_d01_d02_d03_read_response_oracle(self):
        old, new, previous = 0x12, 0x34, 0x77
        self.assertEqual(same_address_result('old', old, new, previous)['readResult'], 0x12)
        self.assertEqual(same_address_result('new', old, new, previous)['readResult'], 0x34)
        self.assertEqual(same_address_result('no_change', old, new, previous)['readResult'], 0x77)
        with self.assertRaises(ValueError):
            same_address_result('undefined', old, new, previous)

    def test_read_response_and_memory_update_are_judged_separately(self):
        mem = dict(MEM, sameAddressPolicy='old')
        items = memory_obligations(mem)
        self.assertEqual(kinds(items, 'mem_same_address')[0]['expected'], 'old')
        unknown = kinds(items, 'mem_same_address_update_unknown')
        self.assertEqual([r['group'] for r in unknown], ['unknown'])
        self.assertFalse(kinds(items, 'mem_same_address_update'))
        stated = memory_obligations(dict(mem, sameAddressWriteResult='written'))
        self.assertEqual(kinds(stated, 'mem_same_address_update')[0]['expected'], 'written')
        self.assertFalse(kinds(stated, 'mem_same_address_update_unknown'))
        self.assertEqual(kinds(memory_obligations(dict(mem, sameAddressPolicy='no_change')), 'mem_read_output_hold')[0]['expected'],
                         'previous_output')
        self.assertFalse(kinds(items, 'mem_read_output_hold'))

    def test_address_and_mask_relations(self):
        banked = dict(MEM, bankCount=2, addressMapping=[0, 1, 0, 1, 0, 1, 0, 1])
        write = lambda address, mask=None: dict(op='write', address=address, mask=mask)
        self.assertEqual(classify_accesses(banked, write(2, 0x00FF), write(2, 0xFF00)), dict(address='same_address', mask='disjoint'))
        self.assertEqual(classify_accesses(banked, write(2, 0x00FF), write(2, 0x0FF0))['mask'], 'overlap')
        self.assertEqual(classify_accesses(banked, write(2, 1), write(2))['mask'], 'unknown')
        self.assertEqual(classify_accesses(banked, write(0), write(2))['address'], 'same_bank_different_address')
        self.assertEqual(classify_accesses(banked, write(0), write(1))['address'], 'different_bank')
        self.assertEqual(classify_accesses(banked, dict(op='read', address=0), write(8))['address'], 'out_of_range')
        self.assertIsNone(classify_accesses(banked, dict(op='read', address=0), write(1))['mask'])
        unmapped = dict(MEM, bankCount=2)
        self.assertEqual(classify_accesses(unmapped, write(0), write(1))['address'], 'unknown_bank')
        self.assertEqual(classify_accesses(MEM, write(0), write(1))['address'], 'same_bank_different_address')
        for bad in (write(1, 1 << 16), write(1, -1), dict(op='erase', address=0), dict(op='read', address='0')):
            with self.assertRaises(ValueError, msg=bad):
                classify_accesses(MEM, bad, write(0))
        self.assertTrue(kinds(memory_obligations(unmapped), 'mem_bank_mapping_undefined'))
        self.assertFalse(kinds(memory_obligations(banked), 'mem_bank_mapping_undefined'))
        with self.assertRaises(ValueError):
            memory_obligations(dict(MEM, bankCount=0))

    def test_port_combinations_latency_and_initialization(self):
        combos = kinds(memory_port_combinations(dict(MEM, bankCount=2, addressMapping=[0, 1] * 4)), 'mem_port_combination')
        self.assertEqual(len(combos), 3)
        ww = next(c for c in combos if c['scope']['ports'] == ['w0', 'w1'])
        self.assertEqual(ww['expected'], dict(addressRelations=['same_address', 'same_bank_different_address', 'different_bank'],
                                              maskRelations=['overlap', 'disjoint']))
        rw = next(c for c in combos if c['scope']['ports'] == ['w0', 'r0'])
        self.assertEqual((rw['scope']['operations'], rw['expected']['maskRelations']), (['read', 'write'], []))
        latency = kinds(memory_obligations(MEM), 'mem_read_latency')
        self.assertEqual([r['expected'] for r in latency], [dict(acceptedAt='clock_edge', presentedAfterCycles=1)])
        with self.assertRaises(ValueError):
            memory_obligations(dict(MEM, ports=[dict(id='r0', kind='r', readLatency=-1)]))
        init = kinds(memory_obligations(dict(MEM, initializationPolicy='zero')), 'mem_initialization')
        self.assertEqual(init[0]['expected'], 'zero')
        self.assertFalse(kinds(memory_obligations(MEM), 'mem_initialization'))

    def test_d05_different_domains_leave_the_collision_instant_undefined(self):
        self.assertFalse(kinds(memory_port_combinations(MEM), 'mem_cross_domain_undefined'))
        cross = deepcopy(MEM)
        cross['ports'][1]['domainRef'] = 'clkB'
        gaps = kinds(memory_port_combinations(cross), 'mem_cross_domain_undefined')
        self.assertEqual(sorted(tuple(g['scope']['ports']) for g in gaps), [('w0', 'w1'), ('w1', 'r0')])
        self.assertEqual({g['group'] for g in gaps}, {'gap'})
        cross['ports'][2].pop('domainRef')
        unknown = kinds(memory_port_combinations(cross), 'mem_domain_unknown')
        self.assertEqual({u['group'] for u in unknown}, {'unknown'})
        self.assertEqual(len(unknown), 2)

    def test_at02_fault_injection(self):
        good = dict(MEM, sameAddressPolicy='new', sameAddressWriteResult='written', writeCollisionPolicy='port_priority',
                    outOfRangePolicy='error', bankCount=1)
        record = build_record('memory', good, 'S1', 'P1')
        self.assertEqual(record['counts'].get('gap'), None)
        faults = {'collision policy removed': ('writeCollisionPolicy', 'mem_write_collision_undefined'),
                  'out-of-range policy removed': ('outOfRangePolicy', 'mem_out_of_range_undefined'),
                  'same-address policy removed': ('sameAddressPolicy', 'mem_same_address_undefined'),
                  'update result removed': ('sameAddressWriteResult', 'mem_same_address_update_unknown')}
        for name, (key, expected) in faults.items():
            broken = deepcopy(good)
            del broken[key]
            items = build_record('memory', broken, 'S1', 'P1')['items']
            found = kinds(items, expected)
            self.assertTrue(found, name)
            self.assertEqual(found[0]['sourceAnchorRefs'] or ['A-MEM'], ['A-MEM'], name)


class RecordAndEntryPoint(unittest.TestCase):
    def test_cli_keeps_illegal_state_and_memory_boundary_retention_separate(self):
        fsm = dict(FSM, unlistedPolicy='forbidden', illegalStatePolicy=dict(recoverTo='IDLE', anchors=['A-REC']))
        del fsm['holdPolicy']
        with tempfile.TemporaryDirectory() as folder:
            spec = Path(folder) / 'spec.json'
            spec.write_text(json.dumps(fsm), encoding='utf-8')
            result = self.run_cli('fsm', str(spec), '--snapshot', 'S1', '--profile', 'P1')
            self.assertEqual(result.returncode, 0, result.stderr)
            items = json.loads(result.stdout)['items']
            self.assertTrue(kinds(items, 'fsm_illegal_transition'))
            recovery = kinds(items, 'fsm_illegal_state_recovery')[0]
            self.assertEqual((recovery['scope'], recovery['expected'], recovery['sourceAnchorRefs']),
                             (dict(unused=[3]), 'IDLE', ['A-REC']))
            fsm['illegalStatePolicy'].pop('anchors')
            spec.write_text(json.dumps(fsm), encoding='utf-8')
            result = self.run_cli('fsm', str(spec), '--snapshot', 'S1', '--profile', 'P1')
            items = json.loads(result.stdout)['items']
            self.assertFalse(kinds(items, 'fsm_illegal_state_recovery'))
            self.assertTrue(kinds(items, 'fsm_illegal_state_recovery_undefined'))
            spec.write_text(json.dumps(dict(MEM, outOfRangePolicy='error')), encoding='utf-8')
            result = self.run_cli('memory', str(spec), '--snapshot', 'S1', '--profile', 'P1')
            self.assertEqual(result.returncode, 0, result.stderr)
            items = json.loads(result.stdout)['items']
            self.assertEqual(sorted(r['scope']['address'] for r in kinds(items, 'mem_boundary')), [0, 7, 8])
            for kind in ('mem_retention', 'mem_idle_retention', 'mem_mask_isolation'):
                self.assertEqual(kinds(items, kind)[0]['expected'], 'unchanged')
                self.assertEqual(kinds(items, kind)[0]['sourceAnchorRefs'], ['A-MEM'])

    def test_at05_changed_spec_snapshot_or_profile_makes_the_record_stale(self):
        record = build_record('fsm', FSM, 'S1', 'P1')
        self.assertEqual(record_status(record, FSM, 'S1', 'P1'), 'current')
        changed = deepcopy(FSM)
        changed['transitions'][0]['to'] = 'DONE'
        self.assertEqual(record_status(record, changed, 'S1', 'P1'), 'stale')
        self.assertEqual(record_status(record, FSM, 'S2', 'P1'), 'stale')
        self.assertEqual(record_status(record, FSM, 'S1', 'P2'), 'stale')
        self.assertEqual(record_status({}, FSM, 'S1', 'P1'), 'stale')
        for args in (('other', FSM, 'S', 'P'), ('fsm', FSM, '', 'P'), ('fsm', FSM, 'S', None)):
            with self.assertRaises(ValueError):
                build_record(*args)

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / 'fsm_memory_obligations.py'), *args], capture_output=True, text=True, encoding='utf-8')

    def test_cli_end_to_end_with_a_spec_file(self):
        with tempfile.TemporaryDirectory() as folder:
            spec = Path(folder) / 'fsm.json'
            spec.write_text(json.dumps(FSM), encoding='utf-8')
            done = self.run_cli('fsm', str(spec), '--snapshot', 'S1', '--profile', 'P1')
            self.assertEqual(done.returncode, 0, done.stderr)
            record = json.loads(done.stdout)
            self.assertEqual(record, json.loads(json.dumps(build_record('fsm', FSM, 'S1', 'P1'))))
            self.assertEqual(record['counts']['diagnostic'], 1)
            memory = Path(folder) / 'mem.json'
            memory.write_text(json.dumps(MEM), encoding='utf-8')
            done = self.run_cli('memory', str(memory), '--snapshot', 'S1', '--profile', 'P1')
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertTrue(kinds(json.loads(done.stdout)['items'], 'mem_port_combination'))
            bad = Path(folder) / 'bad.json'
            bad.write_text(json.dumps(dict(FSM, states=[dict(id='A', encoding=1), dict(id='B', encoding=1)])), encoding='utf-8')
            failed = self.run_cli('fsm', str(bad), '--snapshot', 'S1', '--profile', 'P1')
            self.assertEqual((failed.returncode, failed.stdout), (2, ''))
            self.assertIn('Duplicate state encoding', failed.stderr)
            broken = Path(folder) / 'broken.json'
            broken.write_text('{', encoding='utf-8')
            self.assertEqual(self.run_cli('fsm', str(broken), '--snapshot', 'S', '--profile', 'P').returncode, 2)
            self.assertEqual(self.run_cli('fsm', str(Path(folder) / 'missing.json'), '--snapshot', 'S', '--profile', 'P').returncode, 2)


if __name__ == '__main__':
    unittest.main()
