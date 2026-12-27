from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import datapath_numeric as numeric


class IntegerRangeTests(unittest.TestCase):
    def test_mixed_formats_and_explicit_reduction(self):
        signed = dict(width=8, signed=True)
        unsigned = dict(width=4, signed=False)
        pairs = [(signed, unsigned), (unsigned, unsigned)]
        result = numeric.integer_sum_ranges(pairs, initial_range=(-10, -10), reduction_order=[1, 0])
        self.assertEqual(result['products'][0]['range'], (-1920, 1905))
        self.assertEqual(result['total']['range'], (-1930, 2120))
        self.assertEqual(result['total']['width'], 13)
        self.assertEqual(result['prefixes'][0]['range'], (-10, 215))
        self.assertIsNone(numeric.integer_sum_ranges(pairs)['prefixes'])

    def test_missing_format_or_order_is_unknown(self):
        fmt = dict(width=8, signed=True)
        for pairs, order in (([(fmt, {})], None), ([(fmt, fmt)], [0, 0]), ([], None)):
            self.assertEqual(numeric.integer_sum_ranges(pairs, reduction_order=order)['status'], 'unknown')

    def test_invalid_accumulator_structure_is_rejected(self):
        for width, terms, acc in ((0, 1, 8), (8, 0, 8), (8, 1, 0), (True, 1, 8)):
            with self.assertRaises(ValueError):
                numeric.check_sum_of_products(width, terms, acc, [], True, True)
