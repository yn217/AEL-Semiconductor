import unittest

import expr_arith as arithmetic


class ArithmeticDiagnosticTests(unittest.TestCase):
    def test_arbitrary_precision_unsigned_underflow(self):
        # Avoid decimal formatting of an unbounded integer in diagnostics.
        huge = 1 << 20000
        result = arithmetic.binary('-', dict(type='UInt', value=0), dict(type='UInt', value=huge))
        self.assertEqual(result['status'], 'error')
        self.assertEqual(result['diagnostics'][0]['code'], 'UINT_NEGATIVE')
        product = arithmetic.binary('*', dict(type='Int', value=huge), dict(type='Int', value=huge))
        self.assertEqual(product['value']['value'], huge * huge)

    def test_missing_operand_does_not_hide_invalid_known_operands(self):
        invalid = dict(type='Bool', value=True)
        result = arithmetic.call('min', None, invalid)
        self.assertEqual(result['status'], 'error')
        self.assertEqual(result['diagnostics'][0]['code'], 'TYPE_MISMATCH')
        result = arithmetic.call('max', None, dict(type='Int', value=1), dict(type='UInt', value=1))
        self.assertEqual(result['status'], 'error')
        self.assertEqual(arithmetic.binary('+', None, dict(type='Int', value=1))['status'], 'unknown')


if __name__ == '__main__':
    unittest.main()
