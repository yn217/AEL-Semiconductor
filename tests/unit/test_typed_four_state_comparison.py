from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from expression_engine import analyze, apply


def bits(digits, signed=False):
    return dict(type='Bits', width=len(digits), signed=signed, bits=digits)


class FourStateComparisonTests(unittest.TestCase):
    def test_independent_one_bit_case_table(self):
        # Literal truth table for case equality, including distinct X and Z.
        rows = ('1000', '0100', '0010', '0001')
        for i, left in enumerate('01xz'):
            for j, right in enumerate('01xz'):
                expected = rows[i][j] == '1'
                with self.subTest(left=left, right=right):
                    self.assertEqual(apply('===', bits(left), bits(right))['value']['value'], expected)
                    self.assertEqual(apply('!==', bits(left), bits(right))['value']['value'], not expected)
                    ordinary = apply('==', bits(left), bits(right))
                    if left in 'xz' or right in 'xz':
                        self.assertEqual((ordinary['status'], ordinary['code']), ('unknown', 'XZ_COMPARISON'))
                    else:
                        self.assertEqual(ordinary['value']['value'], expected)

    def test_known_operand_is_typechecked_even_when_other_is_unobserved(self):
        boolean = dict(type='Bool', value=True)
        for left, right in ((None, boolean), (boolean, None)):
            self.assertEqual(apply('===', left, right)['code'], 'TYPE_MISMATCH')
            self.assertEqual(apply('<', left, right)['code'], 'NOT_ORDERED')
        result = analyze('missing < flag', dict(flag=boolean))
        self.assertEqual((result['status'], result['stage']), ('error', 'typecheck'))
        self.assertEqual(result['diagnostics'][0]['code'], 'NOT_ORDERED')
        self.assertEqual(apply('===', None, bits('x'))['code'], 'UNOBSERVED')

    def test_signed_order_and_width_are_explicit(self):
        # Four-bit two's complement 1111 = -1, 0001 = +1.
        self.assertTrue(apply('<', bits('1111', True), bits('0001', True))['value']['value'])
        self.assertFalse(apply('<', bits('1111'), bits('0001'))['value']['value'])
        self.assertEqual(apply('===', bits('1111', True), bits('0001'))['code'], 'WIDTH_MISMATCH')
        self.assertEqual(apply('+', bits('1111'), bits('0001'))['status'], 'unsupported')


if __name__ == '__main__':
    unittest.main()
