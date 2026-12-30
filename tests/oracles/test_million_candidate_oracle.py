import unittest
from benchmark_million_candidates import expected_intervals, check_selections, pick_starts, provenance, FINGERPRINTED


class MillionCandidateOracleTest(unittest.TestCase):
    def test_provenance_fingerprints_real_implementations(self):
        result = provenance()
        self.assertEqual(set(result['sourceSha256']), set(FINGERPRINTED))
        self.assertIn('src/sael/combination/partition_space.py', result['sourceSha256'])
        self.assertIn('src/sael/server/app.py', result['sourceSha256'])

    def test_boundaries_and_mixed_radix(self):
        intervals = expected_intervals([2, 5], upper=6)
        self.assertEqual(intervals, [(0, 0), (1, 1), (2, 2), (3, 4), (5, 5), (6, 6)])
        row = dict(ordinal='15', selections=[dict(axis='axis0', lower='2', upper='2'),
                                           dict(axis='axis1', lower='3', upper='4')])
        check_selections([row], intervals, axes=2)
        row['selections'][1]['upper'] = '5'
        with self.assertRaisesRegex(RuntimeError, 'Wrong selections'):
            check_selections([row], intervals, axes=2)

    def test_browser_seek_count_is_thirty(self):
        starts = pick_starts(1_157_625, 31, 198)[1:]
        self.assertEqual(len(starts), 30)
        self.assertNotEqual(starts, pick_starts(1_157_625, 31, 199)[1:])
