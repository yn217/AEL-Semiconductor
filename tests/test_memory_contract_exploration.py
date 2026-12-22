from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from memory_exploration import CATEGORIES, explore_memory, summarize

MEM = dict(depth=16, width=8, snapshot='S1', profile='P1', sourceAnchors=['A-MEM'], byteMask=True, bankCount=2,
           initializationPolicy='zero', resetPolicy='keep', ecc=True,
           ports=[dict(id='r0', kind='r'), dict(id='r1', kind='r'), dict(id='w0', kind='w'), dict(id='w1', kind='w')])


def by(cells):
    return {c['category']: c for c in cells}


class MemoryExplorationTests(unittest.TestCase):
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
        self.assertTrue(cells['read_write']['obligationRefs'])


if __name__ == '__main__':
    unittest.main()
