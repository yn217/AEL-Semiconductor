import copy
import unittest

from benchmark_combination_million import configuration, evaluate_window, verify_rows


class BenchmarkOracleTest(unittest.TestCase):
    def test_boundary_and_equal_count_corruption(self):
        domains, requirements = configuration(42)
        rows = evaluate_window(domains, requirements, 119998, 4)
        self.assertEqual(verify_rows(domains, rows, 119998, 4), [])
        broken = copy.deepcopy(rows)
        broken[2]['outputs'][0]['value'] = 0
        self.assertEqual(verify_rows(domains, broken, 119998, 4)[0]['offset'], 120000)
        self.assertTrue(verify_rows(domains, list(reversed(rows)), 119998, 4))
