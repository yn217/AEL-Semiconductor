from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from memory_exploration import CATEGORIES, explore_memory, summarize, port_pair_targets
from fsm_memory_obligations import memory_obligations, memory_port_combinations
from decision_table import memory_candidate_rows
from coverage_report import map_memory_cells_to_obligations
from interaction_cases import register_memory_candidates

MEM = dict(depth=16, width=8, snapshot='S1', profile='P1', sourceAnchors=['A-MEM'], byteMask=True, bankCount=2,
           initializationPolicy='zero', resetPolicy='keep', ecc=True,
           ports=[dict(id='r0', kind='r'), dict(id='r1', kind='r'), dict(id='w0', kind='w'), dict(id='w1', kind='w')])


def by(cells):
    return {c['category']: c for c in cells}


class MemoryExplorationTests(unittest.TestCase):
    def test_unpinned_ledger_and_malformed_absence_do_not_confirm_coverage(self):
        unpinned = dict(MEM, snapshot=None, profile=None)
        cells = by(explore_memory(unpinned, [dict(category='write_write')]))
        self.assertEqual(cells['write_write']['status'], 'unexplored')
        with self.assertRaises(ValueError):
            explore_memory(dict(MEM, absentFeatures={'ecc': 'A-NOECC'}))

    def test_reachability_is_unknown_and_independent_of_expected_definition(self):
        cells = by(explore_memory(MEM))
        self.assertTrue(all(c['reachability'] == 'unknown' for c in cells.values()))
        self.assertEqual(cells['write_write']['expectedDefinition'], 'unknown')
        self.assertEqual(cells['address_first']['expectedDefinition'], 'defined')
        self.assertEqual(cells['reset']['expectedDefinition'], 'unknown')
        self.assertEqual(cells['read_write']['status'], 'unexplored')

    def test_all_categories_registered_and_mapped_to_obligations(self):
        cells = by(explore_memory(MEM))
        self.assertEqual(set(cells), set(CATEGORIES))
        self.assertTrue(all(c['status'] == 'unexplored' for c in cells.values()))
        self.assertTrue(cells['write_write']['obligationRefs'])
        self.assertTrue(cells['address_last']['obligationRefs'])
        self.assertEqual(len({c['id'] for c in cells.values()}), len(cells))

    def test_unstated_features_are_unknown_not_excluded(self):
        mem = {k: v for k, v in MEM.items() if k not in ('byteMask', 'bankCount', 'ecc', 'initializationPolicy')}
        cells = by(explore_memory(mem))
        for c in ('mask_all', 'mask_partial', 'mask_none', 'bank_conflict', 'ecc_scrub_write', 'init'):
            self.assertEqual(cells[c]['status'], 'unknown', c)

    def test_not_applicable_needs_structure_or_stated_absence(self):
        single = by(explore_memory(dict(MEM, ports=[dict(id='r0', kind='r')], bankCount=1)))
        self.assertEqual(single['write_write']['status'], 'not_applicable')
        self.assertEqual(single['read_write']['status'], 'not_applicable')
        self.assertEqual(single['bank_conflict']['status'], 'not_applicable')
        stated = by(explore_memory(dict(MEM, ecc=None, absentFeatures={'ecc': ['A-NOECC']})))
        self.assertEqual(stated['ecc_scrub_write']['status'], 'not_applicable')
        self.assertEqual(stated['ecc_scrub_write']['sourceAnchorRefs'], ['A-NOECC'])
        empty = by(explore_memory(dict(MEM, absentFeatures={'ecc': []})))
        self.assertEqual(empty['ecc_scrub_write']['status'], 'unexplored')

    def test_ledger_explored_and_stale_by_snapshot_or_profile(self):
        ledger = [dict(category='write_write', snapshot='S1', profile='P1'),
                  dict(category='read_write', snapshot='S0', profile='P1'),
                  dict(category='mask_all', snapshot='S1', profile='P2')]
        cells = by(explore_memory(MEM, ledger))
        self.assertEqual(cells['write_write']['status'], 'explored')
        self.assertEqual(cells['read_write']['status'], 'stale')
        self.assertEqual(cells['mask_all']['status'], 'stale')
        self.assertEqual(cells['read_read']['status'], 'unexplored')
        self.assertEqual(summarize(list(cells.values()))['total'], len(CATEGORIES))

    def test_invalid_inputs(self):
        for bad in (None, [], dict(MEM, depth=0), dict(MEM, ports=[dict(id=1, kind='r')])):
            with self.assertRaises(ValueError):
                explore_memory(bad)
        with self.assertRaises(ValueError):
            explore_memory(MEM, ['x'])

    def test_unstated_same_address_policy_stays_a_gap_reference(self):
        cells = by(explore_memory(MEM))
        refs = cells['read_write']['obligationRefs']
        gaps = {o['id']: o for o in memory_obligations(MEM) if o['kind'] == 'mem_same_address_undefined'}
        self.assertEqual(refs, sorted(gaps))
        self.assertTrue(all(r.startswith('GAP-') for r in refs))
        stated = by(explore_memory(dict(MEM, sameAddressPolicy='old')))['read_write']
        self.assertIn('OBL-', ''.join(r[:4] for r in stated['obligationRefs']))
        self.assertEqual(stated['expectedDefinition'], 'unknown')

    def test_non_int_bank_count_is_unknown(self):
        for bad in (True, False, 2.0, '2', None):
            cells = by(explore_memory(dict(MEM, bankCount=bad)))
            self.assertEqual(cells['bank_conflict']['status'], 'unknown', repr(bad))
        self.assertEqual(by(explore_memory(dict(MEM, bankCount=0)))['bank_conflict']['status'], 'unknown')
        self.assertEqual(by(explore_memory(dict(MEM, bankCount=2)))['bank_conflict']['status'], 'unexplored')

    def test_unknown_ledger_category_is_rejected(self):
        with self.assertRaises(ValueError):
            explore_memory(MEM, [dict(category='nope', snapshot='S1', profile='P1')])

    def test_categories_without_09_obligation_kind_say_so(self):
        cells = by(explore_memory(MEM))
        for c in ('reset', 'ecc_scrub_write'):
            self.assertEqual(cells[c]['obligationRefs'], [], c)
            self.assertEqual(cells[c]['obligationState'], 'no_obligation_kind', c)
        for c in ('read_read', 'init', 'bank_conflict', 'write_write'):
            self.assertEqual(cells[c]['obligationState'], 'mapped', c)
        self.assertEqual(cells['init']['obligationRefs'][0][:4], 'OBL-')
        self.assertTrue(cells['bank_conflict']['obligationRefs'][0].startswith('GAP-'))
        no_mask = by(explore_memory(dict(MEM, byteMask=False)))
        self.assertEqual(no_mask['mask_all']['obligationState'], 'no_obligation_kind')
        self.assertEqual(cells['mask_all']['obligationState'], 'no_obligation_kind')
        self.assertEqual(cells['mask_partial']['obligationState'], 'mapped')

    def test_registers_in_decision_table_and_maps_to_09(self):
        ledger = [dict(category='write_write', snapshot='S1', profile='P1'),
                  dict(category='read_write', snapshot='S0', profile='P1')]
        mem = dict(MEM, ports=[dict(id='r0', kind='r'), dict(id='w0', kind='w')], ecc=None)
        cells = explore_memory(mem, ledger)
        rows, regs = memory_candidate_rows('T1', 'P1', cells)
        registered = {c['category'] for c in cells if c['id'] in regs}
        self.assertIn('read_write', registered)            # stale
        self.assertIn('address_last', registered)          # unexplored
        for skipped in ('write_write', 'read_read', 'ecc_scrub_write'):  # not_applicable / unknown
            self.assertNotIn(skipped, registered)
        self.assertTrue(all(r['verified'] is False and r['specificationState'] == 'unknown' for r in rows))
        self.assertEqual(len({r['id'] for r in rows}), len(rows))
        known = {o['id'] for o in memory_obligations(mem)}
        result = map_memory_cells_to_obligations(cells, regs, known)
        states = {r['candidateId']: r['obligationState'] for r in result['rows']}
        by_cat = by(cells)
        self.assertEqual(states[by_cat['address_last']['id']], 'mapped')
        self.assertEqual(states[by_cat['init']['id']], 'mapped')
        self.assertEqual(result['counts']['passed'], 0)
        self.assertEqual(result['counts']['evaluated'], 0)
        bad = map_memory_cells_to_obligations(cells, regs, set())
        self.assertEqual(bad['counts']['mapped'], 0)

    def test_missing_ports_are_unknown_not_excluded(self):
        cells = by(explore_memory({k: v for k, v in MEM.items() if k != 'ports'}))
        for c in ('read_read', 'read_write', 'write_write', 'mask_all', 'ecc_scrub_write'):
            self.assertEqual(cells[c]['status'], 'unknown', c)

    def test_single_read_write_port_is_not_a_port_pair(self):
        single = by(explore_memory(dict(MEM, ports=[dict(id='p0', kind='rw')])))
        self.assertEqual(single['read_write']['status'], 'unknown')
        self.assertEqual(single['read_read']['status'], 'not_applicable')
        self.assertEqual(single['write_write']['status'], 'not_applicable')
        pair = by(explore_memory(dict(MEM, ports=[dict(id='p0', kind='rw'), dict(id='p1', kind='rw')])))
        self.assertEqual(pair['read_write']['status'], 'unexplored')

    def test_invalid_port_kind_is_rejected(self):
        with self.assertRaises(ValueError):
            explore_memory(dict(MEM, ports=[dict(id='p0', kind='x')]))

    def test_evidence_without_identity_is_neither_explored_nor_stale(self):
        cells = by(explore_memory(MEM, [dict(category='write_write')]))
        self.assertEqual(cells['write_write']['status'], 'unexplored')
        self.assertEqual(cells['write_write']['reason'], 'evidence lacks snapshot/profile identity')

    def test_cells_carry_snapshot_profile_and_instance(self):
        for c in explore_memory(dict(MEM, instance='U0')):
            self.assertEqual((c['snapshot'], c['profile'], c['instanceScope']), ('S1', 'P1', 'U0'))
        self.assertIsNone(explore_memory(MEM)[0]['instanceScope'])

    def test_address_categories_map_to_their_own_address(self):
        cells = by(explore_memory(MEM))
        obs = {o['id']: o for o in memory_obligations(MEM)}
        def addresses(category):
            return sorted(obs[r]['scope']['address'] for r in cells[category]['obligationRefs'] if r in obs)
        self.assertEqual(addresses('address_first'), [0])
        self.assertEqual(addresses('address_last'), [15])
        self.assertEqual(cells['address_out_of_range']['obligationRefs'][0][:4], 'GAP-')

    def test_registration_checks_profile_and_snapshot(self):
        ledger = [dict(category='write_write', snapshot='S1', profile='P1')]
        cells = explore_memory(MEM, ledger)
        result = register_memory_candidates(cells, 'P1', 'S1')
        kinds = {r['kind'] for r in result['registered']}
        self.assertIn('address_last', kinds)
        self.assertNotIn('write_write', kinds)
        self.assertFalse(result['behaviorVerified'])
        stale = explore_memory(MEM, [dict(category='read_write', snapshot='S0', profile='P1')])
        self.assertIn('read_write', {r['kind'] for r in register_memory_candidates(stale, 'P1')['registered']})
        self.assertEqual(register_memory_candidates(cells, 'P2')['registered'], [])
        self.assertTrue(all(r['reason'] == 'profile_mismatch' for r in register_memory_candidates(cells, 'P2')['rejected']))
        self.assertTrue(all(r['reason'] == 'version_mismatch' for r in register_memory_candidates(cells, 'P1', 'S9')['rejected']))

    def test_stated_absence_of_init_and_reset_is_not_applicable(self):
        mem = dict(MEM, initializationPolicy=None, resetPolicy=None,
                   absentFeatures={'initialization': ['A-NOINIT'], 'reset': ['A-NORST']})
        cells = by(explore_memory(mem))
        self.assertEqual(cells['init']['status'], 'not_applicable')
        self.assertEqual(cells['init']['sourceAnchorRefs'], ['A-NOINIT'])
        self.assertEqual(cells['reset']['status'], 'not_applicable')
        self.assertEqual(cells['reset']['sourceAnchorRefs'], ['A-NORST'])

    def test_unstated_init_and_reset_remain_unknown(self):
        mem = {k: v for k, v in MEM.items() if k not in ('initializationPolicy', 'resetPolicy')}
        cells = by(explore_memory(mem))
        self.assertEqual(cells['init']['status'], 'unknown')
        self.assertEqual(cells['reset']['status'], 'unknown')

    def test_ledger_from_another_instance_is_stale_not_explored(self):
        ledger = [dict(category='write_write', snapshot='S1', profile='P1', instance='U1')]
        cells = by(explore_memory(dict(MEM, instance='U0'), ledger))
        self.assertEqual(cells['write_write']['status'], 'stale')
        same = by(explore_memory(dict(MEM, instance='U1'), ledger))
        self.assertEqual(same['write_write']['status'], 'explored')

    def test_empty_ports_are_unknown_not_excluded(self):
        cells = by(explore_memory(dict(MEM, ports=[])))
        for c in ('read_read', 'read_write', 'write_write', 'bank_conflict', 'ecc_scrub_write'):
            self.assertEqual(cells[c]['status'], 'unknown', c)

    def test_two_rw_ports_map_read_read_to_their_pair_obligation(self):
        mem = dict(MEM, ports=[dict(id='p0', kind='rw'), dict(id='p1', kind='rw')])
        cells = by(explore_memory(mem))
        self.assertEqual(cells['read_read']['status'], 'unexplored')
        self.assertEqual(cells['read_read']['obligationState'], 'mapped')
        self.assertEqual(cells['read_read']['expectedDefinition'], 'unknown')
        obs = {o['id']: o for o in memory_obligations(mem) + memory_port_combinations(mem)}
        for ref in cells['read_read']['obligationRefs']:
            self.assertEqual(obs[ref]['scope']['ports'], ['p0', 'p1'])

    def test_read_only_pair_read_read_is_not_a_rw_pair(self):
        cells = by(explore_memory(dict(MEM, ports=[dict(id='r0', kind='r'), dict(id='w0', kind='w')])))
        self.assertEqual(cells['read_read']['status'], 'not_applicable')

    def test_stated_bank_mapping_has_no_09_expectation(self):
        mem = dict(MEM, addressMapping=[i % 2 for i in range(MEM['depth'])])
        cells = by(explore_memory(mem))
        self.assertEqual(cells['bank_conflict']['status'], 'unexplored')
        self.assertEqual(cells['bank_conflict']['obligationState'], 'no_obligation_for_this_memory')
        self.assertEqual(cells['bank_conflict']['expectedDefinition'], 'unknown')

    def test_contradicting_absence_is_unknown_not_excluded(self):
        mem = dict(MEM, absentFeatures={'ecc': ['A-NOECC'], 'initialization': ['A-NOINIT']})
        cells = by(explore_memory(mem))
        self.assertEqual(cells['ecc_scrub_write']['status'], 'unknown')
        self.assertEqual(cells['init']['status'], 'unknown')
        self.assertEqual(cells['init']['reason'], 'spec both states and denies initialization')

    def test_scrub_without_ecc_is_unknown(self):
        cells = by(explore_memory(dict(MEM, ecc=False, scrub=True)))
        self.assertEqual(cells['ecc_scrub_write']['status'], 'unknown')
        self.assertEqual(by(explore_memory(dict(MEM, ecc=False, scrub=False)))['ecc_scrub_write']['status'],
                         'not_applicable')
        self.assertEqual(by(explore_memory(dict(MEM, ecc=False)))['ecc_scrub_write']['status'], 'unknown')

    def test_invalid_bank_count_is_unknown_not_single_bank(self):
        cells = by(explore_memory(dict(MEM, bankCount=0)))
        self.assertEqual(cells['bank_conflict']['status'], 'unknown')
        self.assertIn('bankCount', cells['bank_conflict']['reason'])

    def test_duplicate_port_ids_are_rejected(self):
        with self.assertRaises(ValueError):
            explore_memory(dict(MEM, ports=[dict(id='p0', kind='r'), dict(id='p0', kind='w')]))

    def test_mask_all_and_mask_none_have_no_stated_expectation(self):
        cells = by(explore_memory(MEM))
        for c in ('mask_all', 'mask_none'):
            self.assertEqual(cells[c]['expectedDefinition'], 'unknown', c)
        self.assertEqual(cells['mask_partial']['expectedDefinition'], 'defined')

    def test_registration_rows_differ_by_instance(self):
        rows_u0, _ = memory_candidate_rows('T1', 'P1', explore_memory(dict(MEM, instance='U0')))
        rows_u1, _ = memory_candidate_rows('T1', 'P1', explore_memory(dict(MEM, instance='U1')))
        self.assertTrue(rows_u0)
        self.assertFalse({r['id'] for r in rows_u0} & {r['id'] for r in rows_u1})

    def test_read_write_expectation_needs_stated_update_result(self):
        stated = by(explore_memory(dict(MEM, sameAddressPolicy='old', sameAddressWriteResult='written')))
        self.assertEqual(stated['read_write']['expectedDefinition'], 'defined')
        unstated = by(explore_memory(dict(MEM, sameAddressPolicy='old')))
        self.assertEqual(unstated['read_write']['expectedDefinition'], 'unknown')
        hold = by(explore_memory(dict(MEM, sameAddressPolicy='no_change', sameAddressWriteResult='not_written')))
        obs = {o['id']: o for o in memory_obligations(dict(MEM, sameAddressPolicy='no_change',
                                                           sameAddressWriteResult='not_written'))}
        kinds = {obs[r]['kind'] for r in hold['read_write']['obligationRefs'] if r in obs}
        self.assertIn('mem_read_output_hold', kinds)

    def test_missing_or_malformed_inputs_are_not_defined_or_accepted(self):
        no_anchor = by(explore_memory({k: v for k, v in MEM.items() if k != 'sourceAnchors'}))
        self.assertEqual(no_anchor['address_first']['expectedDefinition'], 'unknown')
        for bad in (dict(MEM, sourceAnchors='A-MEM'), dict(MEM, byteMask='no'), dict(MEM, ecc='yes'),
                    dict(MEM, resetPolicy=0), dict(MEM, sameAddressPolicy='maybe')):
            with self.assertRaises(ValueError):
                explore_memory(bad)

    def test_cross_domain_write_collision_is_gap_and_same_domain_needs_policy(self):
        cross = dict(MEM, ports=[dict(id='w0', kind='w', domainRef='clkA'), dict(id='w1', kind='w', domainRef='clkB')])
        cell = by(explore_memory(cross))['write_write']
        gap_ids = {o['id'] for o in memory_obligations(cross) if o['kind'] == 'mem_cross_domain_collision_undefined'}
        self.assertTrue(gap_ids and gap_ids <= set(cell['obligationRefs']))
        self.assertEqual(cell['expectedDefinition'], 'unknown')
        same = dict(MEM, ports=[dict(id='w0', kind='w', domainRef='clkA'), dict(id='w1', kind='w', domainRef='clkA')])
        self.assertEqual(by(explore_memory(same))['write_write']['expectedDefinition'], 'unknown')
        stated = by(explore_memory(dict(same, writeCollisionPolicy='last')))['write_write']
        self.assertEqual(stated['expectedDefinition'], 'defined')

    def test_cross_domain_pairs_keep_gap_and_stay_unknown_despite_stated_policies(self):
        mem = dict(MEM, sameAddressPolicy='old', sameAddressWriteResult='written', writeCollisionPolicy='last',
                   ports=[dict(id='r0', kind='r', domainRef='a'), dict(id='w0', kind='w', domainRef='b'),
                          dict(id='w1', kind='w', domainRef='c')])
        cells = by(explore_memory(mem))
        gaps = {o['id'] for o in memory_obligations(mem) if o['kind'] == 'mem_cross_domain_collision_undefined'}
        for category in ('read_write', 'write_write'):
            self.assertEqual(cells[category]['expectedDefinition'], 'unknown', category)
            self.assertTrue(gaps & set(cells[category]['obligationRefs']), category)

    def test_cells_record_condition_action_resource_time_division(self):
        cell = by(explore_memory(MEM))['read_write']
        self.assertEqual(cell['division']['action'], 'read_write')
        self.assertEqual(cell['division']['condition'], ['r0', 'r1', 'w0', 'w1'])
        self.assertEqual(cell['division']['resource'], dict(bankCount=2, ports=4))
        self.assertEqual(cell['division']['time'], dict(readLatency={'r0': None, 'r1': None}))


class PortPairPageTests(unittest.TestCase):
    def test_pair_evidence_is_exact_and_pages_are_stable(self):
        spec = dict(MEM, instance='top/ram')
        all_pairs = port_pair_targets(spec)['targets']
        first = port_pair_targets(spec, limit=2)
        second = port_pair_targets(spec, limit=10, offset=first['nextOffset'])
        self.assertEqual([p['id'] for p in first['targets'] + second['targets']], [p['id'] for p in all_pairs])
        ledger = [dict(targetId=all_pairs[0]['id'], snapshot='S1', profile='P1', instance='top/ram',
                       runId='RUN-1', evidenceRefs=['EV-1'])]
        result = port_pair_targets(spec, ledger=ledger)['targets']
        self.assertEqual([p['status'] for p in result].count('explored'), 1)
        self.assertTrue(all(p['status'] == 'unexplored' for p in port_pair_targets(spec, ledger=[dict(ledger[0], runId='')])['targets']))
        self.assertTrue(all(len(p['division']['condition']) == 2 for p in result))


if __name__ == '__main__':
    unittest.main()
