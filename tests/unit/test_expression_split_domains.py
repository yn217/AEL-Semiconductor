import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import expression_split as split


class SplitDomainValidationTests(unittest.TestCase):
    def test_outside_boundary_keeps_legal_interval_as_sample(self):
        result = split.split_condition('n >= 12', {'n': dict(kind='int', k=12, lower=0, upper=7)})
        self.assertEqual(result['status'], 'split')
        self.assertEqual(result['ranges']['n'][0]['upper'], 7)
        self.assertEqual(result['cells'][0]['selections']['n'], 'range:0..7')
        self.assertEqual(result['cells'][0]['value'], dict(type='Bool', value=False))
        self.assertFalse(result['rangesEvaluated'])

    def test_integer_boundary_rejects_bool_even_when_equal_to_literal(self):
        result = split.split_condition("n >= 1", {"n": dict(kind="int", k=True, lower=0, upper=4)})
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["diagnostics"][0]["code"], "BAD_DOMAIN")
        self.assertEqual(result["cells"], [])

    def test_malformed_domains_do_not_raise(self):
        for domains in (None, {"n": None}, {"n": dict(kind="int", k=1, lower="0", upper=4)}):
            with self.subTest(domains=domains):
                self.assertEqual(split.split_condition("n >= 1", domains)["status"], "error")

    def test_partition_validates_before_hashing_or_deduplication(self):
        for boundaries in ([1, True], [[1]], []):
            with self.subTest(boundaries=boundaries):
                with self.assertRaises(ValueError):
                    split.integer_partition(boundaries, 0, 4)
        self.assertEqual(split.integer_partition([1, 1], 0, 4)["points"], [0, 1, 2])


if __name__ == "__main__":
    unittest.main()
