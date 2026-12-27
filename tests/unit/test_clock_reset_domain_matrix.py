"""#318 / docs/40 §8.4: domain matrix -> crossing -> links, and no common cycle across domains. Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import domain_model as dm

CLOCKS = {'A': dict(frequencyHz=100), 'B': dict(frequencyHz=100)}
ASYN = [dict(a='A', b='B', relation='asynchronous')]


def cx(**kw):
    return dict(dict(id='CX1', anchorRef='ANC-1', sourceClock='A', destClock='B', transfer='level', syncStages=2,
                     circuitRef='RTL-1', sdcRef='SDC-1', sourceRef='SRC-1', evidenceRef='EV-1'), **kw)


class Matrix(unittest.TestCase):
    def test_matrix_links_crossing_to_circuit_sdc_source_evidence(self):
        m = dm.build_matrix(CLOCKS, ASYN, [cx()])
        self.assertEqual(m['domains'], ['A', 'B'])
        self.assertEqual(m['cells'][0]['relation'], 'asynchronous')
        self.assertEqual(m['cells'][0]['crossingIds'], ['CX1'])
        self.assertEqual(m['crossings'][0]['links'], dict(circuit='RTL-1', sdc='SDC-1', source='SRC-1', evidence='EV-1'))
        self.assertFalse(m['commonCycle'])

    def test_undeclared_links_stay_none_and_relation_unknown(self):
        m = dm.build_matrix(CLOCKS, [], [dict(id='CX2', sourceClock='A', destClock='B', transfer='level', syncStages=2)])
        self.assertEqual(m['crossings'][0]['links'], dict(circuit=None, sdc=None, source=None, evidence=None))
        self.assertEqual(m['cells'][0]['relation'], 'unknown')
        self.assertIn('RELATION_UNKNOWN', m['cells'][0]['findingCodes'])

    def test_mode_changes_relation(self):
        rel = [dict(a='A', b='B', relation='synchronous', mode='func'), dict(a='A', b='B', relation='asynchronous', mode='test')]
        self.assertEqual(dm.build_matrix(CLOCKS, rel, [cx()], mode='func')['cells'][0]['relation'], 'synchronous')
        self.assertEqual(dm.build_matrix(CLOCKS, rel, [cx()], mode='test')['cells'][0]['relation'], 'asynchronous')
        self.assertEqual(dm.build_matrix(CLOCKS, rel, [cx()], mode='x')['cells'][0]['relation'], 'unknown')

    def test_mixed_relations_in_one_cell_are_unknown_and_bad_input_is_safe(self):
        m = dm.build_matrix(CLOCKS, ASYN, [cx(), cx(id='CX3', sourceClock='A', destClock='A')])
        self.assertEqual(len(m['cells']), 2)
        self.assertEqual(dm.build_matrix(None, None, None)['cells'], [])
        self.assertEqual(dm.build_matrix(CLOCKS, ASYN, ['x', None])['crossings'], [])

    def test_cycles_of_different_domains_are_never_compared(self):
        a, b, c = dm.cycle_ref('A', 5), dm.cycle_ref('B', 5), dm.cycle_ref('A', 7)
        self.assertEqual(dm.compare_cycles(a, b), dict(comparable=False, reason='different_clock_domains'))
        self.assertEqual(dm.compare_cycles(a, c), dict(comparable=True, order=-1))
        self.assertEqual(dm.compare_cycles(a, None)['reason'], 'cycle_reference_missing')
        self.assertIsNone(dm.cycle_ref('A', -1))
        self.assertIsNone(dm.cycle_ref('', 1))
        self.assertIsNone(dm.cycle_ref('A', True))


if __name__ == '__main__':
    unittest.main()
