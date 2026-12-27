import unittest

from sael.core.numeric_rule_review import review_numeric_rules

IDENTITY = ('snapshot', 'profile', 'v1')


def review(operation, **fields):
    return review_numeric_rules(dict(identity=IDENTITY, operation=operation, **fields), IDENTITY)


class NumericRuleReviewTests(unittest.TestCase):
    def test_range_and_stage_precision_are_separate(self):
        fmt = dict(width=4, signed=True)
        result = review('integer_sum', operandPairs=[(fmt, fmt), (fmt, fmt)], mathValue=64,
                        stages=[dict(name='acc', width=6, signed=True, overflow='saturate')])
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['bounds']['total']['range'], (-112, 128))
        self.assertEqual(result['stageAnalysis']['mathValue'], 64)
        self.assertEqual(result['stageAnalysis']['stages'][0]['value'], 31)
        self.assertIsNone(result['bounds']['prefixes'])

    def test_ties_and_overflow_policies(self):
        for value, expected in [(-5, -2), (-7, -4), (5, 2), (7, 4)]:
            self.assertEqual(review('nearest_even', value=value, divisor=2)['value'], expected)
        self.assertEqual(review('overflow', value=9, width=4, signed=True, policy='wrap')['value'], -7)
        self.assertEqual(review('overflow', value=9, width=4, signed=True, policy='saturate')['value'], 7)
        self.assertEqual(review('overflow', value=9, width=4, signed=True)['status'], 'unknown')

    def test_missing_policy_and_scope(self):
        self.assertEqual(review('nearest_even', value=1, divisor=0)['status'], 'unknown')
        self.assertEqual(review('float_profile', features={}, adoptedScope=None)['status'], 'unknown')
        self.assertEqual(review('bits', operator='+')['status'], 'unevaluated')
        self.assertEqual(review('bits', operator='+', oracleRef='oracle')['status'], 'external-oracle')
        req = dict(identity=('snapshot', 'other', 'v1'), operation='nearest_even', value=2, divisor=1)
        self.assertEqual(review_numeric_rules(req, IDENTITY)['status'], 'unknown')
