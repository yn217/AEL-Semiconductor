import unittest

from ras_exploration import enumerate_candidates, expectation


class RasWeightBoundaryTests(unittest.TestCase):
    def test_three_or_more_is_not_a_possible_weight_for_two_bit_codeword(self):
        protection = dict(dataBits=1, checkBits=1, guaranteedCorrection=2, guaranteedDetection=2)
        self.assertEqual(expectation(protection, '2')['expected'], 'corrected')
        self.assertEqual(expectation(protection, '3+')['status'], 'unknown')
        self.assertIsNone(expectation(protection, '3+')['expected'])

    def test_notification_candidates_require_distinct_labels(self):
        protection = dict(dataBits=8, checkBits=1, guaranteedCorrection=0, guaranteedDetection=1)
        for masks in (('masked', 'masked'), (' ',), 'masked'):
            with self.assertRaises(ValueError):
                enumerate_candidates(protection, notification_masks=masks)
