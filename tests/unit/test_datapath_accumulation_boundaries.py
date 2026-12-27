import unittest

from datapath_numeric_exploration import numeric_candidates


class AccumulationBoundaryTests(unittest.TestCase):
    def test_signed_product_extremes_include_negative_sum(self):
        spec = dict(operand=dict(width=8, signed=True), result=dict(width=16, signed=True),
                    operation='sum_of_products', accumulateLengths=[4],
                    obligationMap={'accumulate_boundary': ['OB-1']}, sourceAnchors=['A'])
        cases = {c['scope']['name']: c for c in numeric_candidates(spec) if c['kind'] == 'accumulate_boundary'}
        low = cases['min_product']['expectations']['value']['value']
        high = cases['max_product']['expectations']['value']['value']
        self.assertEqual(low, dict(mathematicalValue=-65024, fitsResult=False))
        self.assertEqual(high, dict(mathematicalValue=65536, fitsResult=False))
        self.assertEqual(cases['min_product']['obligationRefs'], ['OB-1'])
        self.assertEqual(cases['min_product']['expectations']['valid']['state'], 'unknown')

    def test_unsigned_and_undefined_operation(self):
        spec = dict(operand=dict(width=2, signed=False), operation='sum_of_products', accumulateLengths=[2])
        cases = {c['scope']['name']: c for c in numeric_candidates(spec) if c['kind'] == 'accumulate_boundary'}
        self.assertEqual(cases['min_product']['expectations']['value']['value'], 0)
        self.assertEqual(cases['max_product']['expectations']['value']['value'], 18)
        spec.pop('operation')
        self.assertFalse(any(c['kind'] == 'accumulate_boundary' for c in numeric_candidates(spec)))
