from pathlib import Path
import math
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import expr_arith as A


def i(n, kind='Int'):
    return dict(type=kind, value=n)


def code(result):
    return result['diagnostics'][0]['code']


class IntegerArithmeticTests(unittest.TestCase):
    def test_extended_and_width_limited_results_are_distinct(self):  # EXPR-D01 / SYS-90-01
        total = A.binary('+', i(255), i(1))
        self.assertEqual(total['value']['value'], 256)
        cut = A.truncate(A.binary('+', i(255, 'UInt'), i(1, 'UInt'))['value'], 8)
        self.assertEqual((cut['value']['value'], cut['extended'], cut['overflow']), (0, 256, True))
        self.assertFalse(A.truncate(i(255, 'UInt'), 8)['overflow'])

    def test_division_truncates_toward_zero(self):  # EXPR-D02, checked against math.fmod oracle
        self.assertEqual(A.binary('/', i(-7), i(3))['value']['value'], -2)
        self.assertEqual(A.binary('%', i(-7), i(3))['value']['value'], -1)
        for x in range(-20, 21):
            for y in [d for d in range(-5, 6) if d]:
                self.assertEqual(A.binary('/', i(x), i(y))['value']['value'], int(x / y), (x, y))
                self.assertEqual(A.binary('%', i(x), i(y))['value']['value'], int(math.fmod(x, y)), (x, y))

    def test_errors_and_unsupported_are_not_values(self):
        self.assertEqual(code(A.binary('/', i(1), i(0))), 'DIVIDE_BY_ZERO')
        self.assertEqual(code(A.binary('-', i(1, 'UInt'), i(2, 'UInt'))), 'UINT_NEGATIVE')
        self.assertEqual(code(A.binary('+', i(1), i(1, 'UInt'))), 'TYPE_MISMATCH')
        bits = dict(type='Bits', width=4, signed=False, bits='0101')
        r = A.binary('+', bits, bits)
        self.assertEqual((r['status'], code(r)), ('unsupported', 'BITS_ARITHMETIC'))
        self.assertEqual(A.binary('+', None, i(1))['status'], 'unknown')
        self.assertEqual(A.truncate(i(1), 8)['status'], 'error')

    def test_functions(self):  # EXPR-D06 / D08
        self.assertEqual([A.call('clog2', i(n))['value']['value'] for n in (1, 2, 3, 8, 9)], [0, 1, 2, 3, 4])
        self.assertEqual(code(A.call('clog2', i(0))), 'DOMAIN')
        self.assertEqual(A.call('ceil_div', i(7), i(2))['value']['value'], 4)
        self.assertEqual(code(A.call('ceil_div', i(7), i(0))), 'DOMAIN')
        self.assertEqual(A.call('wrap_inc', i(3), i(4))['value']['value'], 0)
        self.assertEqual(code(A.call('wrap_inc', i(4), i(4))), 'DOMAIN')
        self.assertEqual(A.call('max', i(1), i(5), i(3))['value']['value'], 5)
        self.assertEqual(code(A.call('min')), 'ARITY')
        r = A.call('system', i(1))
        self.assertEqual((r['status'], code(r)), ('unsupported', 'FUNCTION_NOT_ALLOWED'))


if __name__ == '__main__':
    unittest.main()
