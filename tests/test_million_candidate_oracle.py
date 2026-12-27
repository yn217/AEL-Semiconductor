import unittest
from benchmark_million_candidates import expected_intervals, check_selections


class MillionCandidateOracleTest(unittest.TestCase):
    def test_boundaries_and_mixed_radix(self):
        intervals = expected_intervals([2, 5], upper=6)
        self.assertEqual(intervals, [(0, 0), (1, 1), (2, 2), (3, 4), (5, 5), (6, 6)])
        row = dict(ordinal='15', selections=[dict(axis='axis0', lower='2', upper='2'),
                                           dict(axis='axis1', lower='3', upper='4')])
        check_selections([row], intervals, axes=2)
        row['selections'][1]['upper'] = '5'
        with self.assertRaisesRegex(RuntimeError, 'Wrong selections'):
            check_selections([row], intervals, axes=2)
