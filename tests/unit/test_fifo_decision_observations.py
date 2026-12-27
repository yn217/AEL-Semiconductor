"""The RTL report keeps input identity, expectations and measurements distinct."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run_fifo_decisions import decision_observations


class DecisionObservationTest(unittest.TestCase):
    def test_measurement_is_not_an_expectation(self):
        row = dict(id='ROW-1', input=dict(rst_n=1, pre_occupancy=4, wr_en=1, rd_en=0),
                   expected=dict(wr_accept=1, rd_accept=0, post_occupancy=5, post_rd_valid=0),
                   requirementRefs=['REQ-1'])
        line = 'ROW_OBS ROW-1 1 4 1 0 0 0 4 0'
        [result] = decision_observations([row], line)
        self.assertEqual(result['expected'], row['expected'])
        self.assertNotEqual(result['observed'], result['expected'])
        for invalid in (line + '\n' + line, line.replace('1 4', '1 3'),
                        line.replace('ROW-1', 'ROW-2'), 'ROW_OBS ROW-1 1'):
            with self.subTest(line=invalid), self.assertRaises(ValueError):
                decision_observations([row], invalid)


if __name__ == '__main__':
    unittest.main()
