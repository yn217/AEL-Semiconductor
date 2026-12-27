from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from memory_exploration import CATEGORIES, explore_memory, summarize
from fsm_memory_obligations import memory_obligations
from decision_table import memory_candidate_rows
from coverage_report import map_memory_cells_to_obligations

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
        self.assertEqual(cells['write_write']['expectedDefinition'], 'defined')
        self.assertEqual(cells['read_read']['expectedDefinition'], 'unknown')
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
        stated = by(explore_memory(dict(MEM, absentFeatures={'ecc': ['A-NOECC']})))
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
        stated = by(explore_memory(dict(MEM, sameAddressPolicy='old')))['read_write']['obligationRefs']
        self.assertTrue(stated and all(r.startswith('OBL-') for r in stated))

    def test_non_int_bank_count_is_unknown(self):
        for bad in (True, False, 2.0, '2', None):
            cells = by(explore_memory(dict(MEM, bankCount=bad)))
            self.assertEqual(cells['bank_conflict']['status'], 'unknown', repr(bad))
        self.assertEqual(by(explore_memory(dict(MEM, bankCount=0)))['bank_conflict']['status'], 'not_applicable')
        self.assertEqual(by(explore_memory(dict(MEM, bankCount=2)))['bank_conflict']['status'], 'unexplored')

    def test_unknown_ledger_category_is_rejected(self):
        with self.assertRaises(ValueError):
            explore_memory(MEM, [dict(category='nope', snapshot='S1', profile='P1')])

    def test_categories_without_09_obligation_kind_say_so(self):
        cells = by(explore_memory(MEM))
        for c in ('read_read', 'init', 'reset', 'bank_conflict', 'ecc_scrub_write'):
            self.assertEqual(cells[c]['obligationRefs'], [], c)
            self.assertEqual(cells[c]['obligationState'], 'no_obligation_kind', c)
        self.assertEqual(cells['write_write']['obligationState'], 'mapped')
        no_mask = by(explore_memory(dict(MEM, byteMask=False)))
        self.assertEqual(no_mask['mask_all']['obligationState'], 'no_obligation_for_this_memory')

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
        self.assertEqual(states[by_cat['init']['id']], 'no_obligation_kind')
        self.assertEqual(result['counts']['passed'], 0)
        self.assertEqual(result['counts']['evaluated'], 0)
        bad = map_memory_cells_to_obligations(cells, regs, set())
        self.assertEqual(bad['counts']['mapped'], 0)


if __name__ == '__main__':
    unittest.main()
