from fractions import Fraction
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from expression_engine import apply, prev
from expr_eval import evaluate_condition


def I(n):
    return dict(type='Int', value=n)


def U(n):
    return dict(type='UInt', value=n)


def B(v):
    return dict(type='Bool', value=v)


def bits(text, signed=False):
    return dict(type='Bits', width=len(text), signed=signed, bits=text)


def Q(n, unit, domain=None):
    return dict(type='Quantity', value=n, unit=unit, domain=domain)


def val(result):
    assert result['status'] == 'value', result
    return result['value']


class EngineTests(unittest.TestCase):
    def test_arithmetic(self):
        self.assertEqual(val(apply('+', I(255), I(1)))['value'], 256)
        self.assertEqual(val(apply('*', I(10**30), I(10**30)))['value'], 10**60)
        self.assertEqual(val(apply('-', I(3), I(5)))['value'], -2)
        r = apply('-', U(3), U(5))
        self.assertEqual((r['status'], r['code']), ('error', 'UINT_NEGATIVE'))
        self.assertEqual(apply('+', I(1), U(1))['code'], 'TYPE_MISMATCH')
        self.assertEqual(apply('+', bits('01'), bits('01'))['status'], 'unsupported')

    def test_division_truncates_toward_zero(self):
        for a, b, q, r in [(-7, 3, -2, -1), (7, -3, -2, 1), (-7, -3, 2, -1), (7, 3, 2, 1), (6, 3, 2, 0)]:
            self.assertEqual(val(apply('/', I(a), I(b)))['value'], q, (a, b))
            self.assertEqual(val(apply('%', I(a), I(b)))['value'], r, (a, b))
        for op in '/%':
            self.assertEqual(apply(op, I(1), I(0))['code'], 'DIV_ZERO')

    def test_ordering(self):
        self.assertTrue(val(apply('<', U(1), U(2)))['value'])
        self.assertTrue(val(apply('>=', bits('0011'), bits('0011')))['value'])
        self.assertTrue(val(apply('<', bits('1111', True), bits('0001', True)))['value'])
        self.assertEqual(apply('<', bits('0x11'), bits('0011'))['status'], 'unknown')
        self.assertEqual(apply('<', bits('011'), bits('0011'))['code'], 'WIDTH_MISMATCH')
        self.assertEqual(apply('<', bits('0011'), bits('0011', True))['code'], 'WIDTH_MISMATCH')
        self.assertEqual(apply('<', I(1), U(1))['code'], 'TYPE_MISMATCH')
        self.assertEqual(apply('<', B(False), B(True))['code'], 'NOT_ORDERED')

    def test_equality_and_case_equality(self):
        x = bits('10xz')
        self.assertEqual(apply('==', x, x)['status'], 'unknown')
        self.assertEqual(apply('!=', x, x)['status'], 'unknown')
        self.assertTrue(val(apply('===', x, x))['value'])
        self.assertFalse(val(apply('!==', x, x))['value'])
        self.assertFalse(val(apply('===', x, bits('10xx')))['value'])
        self.assertEqual(apply('===', I(1), I(1))['code'], 'TYPE_MISMATCH')
        self.assertEqual(apply('===', bits('10'), bits('100'))['code'], 'WIDTH_MISMATCH')
        self.assertEqual(apply('==', I(1), bits('01'))['code'], 'TYPE_MISMATCH')

    def test_bool_logic_three_valued_and_no_implicit_truth(self):
        self.assertEqual(val(apply('&&', B(False), None))['value'], False)
        self.assertEqual(val(apply('||', None, B(True)))['value'], True)
        self.assertEqual(apply('&&', B(True), None)['status'], 'unknown')
        self.assertEqual(apply('||', B(False), None)['status'], 'unknown')
        self.assertEqual(apply('!', None)['status'], 'unknown')
        self.assertEqual(apply('!', bits('1'))['code'], 'NOT_BOOL')
        self.assertEqual(apply('&&', B(True), I(1))['code'], 'NOT_BOOL')

    def test_errors_are_not_hidden_by_short_circuit(self):
        self.assertEqual(apply('&&', B(False), bits('1'))['status'], 'error')
        self.assertEqual(apply('||', B(True), I(1))['status'], 'error')
        self.assertEqual(apply('||', B(True), None)['status'], 'value')

    def test_bit_not(self):
        r = val(apply('~', bits('01xz', True)))
        self.assertEqual((r['bits'], r['signed']), ('10xx', True))
        self.assertEqual(apply('~', I(1))['code'], 'TYPE_MISMATCH')

    def test_functions(self):
        self.assertEqual(val(apply('min', U(3), U(1), U(2)))['value'], 1)
        self.assertEqual(val(apply('max', I(-3), I(-1)))['value'], -1)
        self.assertEqual(val(apply('max', I(5)))['value'], 5)
        self.assertEqual(apply('min')['code'], 'ARITY')
        self.assertEqual(apply('min', I(1), U(1))['code'], 'TYPE_MISMATCH')
        for a, b, q in [(0, 4, 0), (1, 4, 1), (8, 4, 2), (9, 4, 3)]:
            self.assertEqual(val(apply('ceil_div', U(a), U(b)))['value'], q)
        self.assertEqual(apply('ceil_div', I(-1), I(4))['code'], 'DOMAIN')
        self.assertEqual(apply('ceil_div', I(1), I(0))['code'], 'DOMAIN')
        for n, c in [(1, 0), (2, 1), (3, 2), (4, 2), (5, 3), (1024, 10), (1025, 11)]:
            self.assertEqual(val(apply('clog2', U(n)))['value'], c, n)
        self.assertEqual(apply('clog2', I(0))['code'], 'DOMAIN')
        self.assertEqual(apply('clog2', I(-4))['code'], 'DOMAIN')
        self.assertEqual(val(apply('wrap_inc', U(2), U(4)))['value'], 3)
        self.assertEqual(val(apply('wrap_inc', U(3), U(4)))['value'], 0)
        for x, d in [(4, 4), (-1, 4), (0, 0), (0, -1)]:
            self.assertEqual(apply('wrap_inc', I(x), I(d))['code'], 'DOMAIN', (x, d))
        self.assertEqual(apply('sqrt', I(4))['status'], 'unsupported')

    def test_is_known_and_prev(self):
        self.assertTrue(val(apply('is_known', bits('0101')))['value'])
        self.assertFalse(val(apply('is_known', bits('01x1')))['value'])
        self.assertTrue(val(apply('is_known', I(3)))['value'])
        self.assertEqual(apply('is_known', None)['status'], 'unknown')
        self.assertEqual(prev([I(1), None], 0)['value'], I(1))
        self.assertEqual(prev([I(1), None], 1)['status'], 'unknown')
        self.assertEqual(prev([I(1)], 5)['status'], 'unknown')
        self.assertEqual(prev([I(1)], -1)['status'], 'error')

    def test_enum(self):
        a = dict(type='Enum', enum='State', value='IDLE')
        self.assertTrue(val(apply('==', a, dict(a)))['value'])
        self.assertTrue(val(apply('!=', a, dict(a, value='RUN')))['value'])
        self.assertEqual(apply('==', a, dict(a, enum='Other'))['code'], 'ENUM_MISMATCH')
        self.assertEqual(apply('<', a, a)['code'], 'NOT_ORDERED')

    def test_quantity(self):
        self.assertTrue(val(apply('<', Q(1, 'kHz'), Q(2000, 'Hz')))['value'])
        self.assertTrue(val(apply('==', Q(1, 'byte'), Q(8, 'bit')))['value'])
        self.assertTrue(val(apply('==', Q(1, 'ms'), Q(1000, 'us')))['value'])
        self.assertTrue(val(apply('>', Q(Fraction(1, 2), 'Mbit'), Q(1, 'kbit')))['value'])
        self.assertEqual(apply('<', Q(1, 'Hz'), Q(1, 's'))['code'], 'UNIT_MISMATCH')
        self.assertEqual(apply('<', Q(1, 'furlong'), Q(1, 'Hz'))['code'], 'UNKNOWN_UNIT')
        self.assertTrue(val(apply('<', Q(1, 'cycle', 'clk'), Q(2, 'cycle', 'clk')))['value'])
        self.assertEqual(apply('<', Q(1, 'cycle', 'a'), Q(2, 'cycle', 'b'))['code'], 'DOMAIN_MISMATCH')
        self.assertEqual(apply('<', Q(1, 'cycle'), Q(2, 'cycle'))['code'], 'DOMAIN_MISMATCH')

    def test_unknown_operator_and_arity(self):
        self.assertEqual(apply('<<', I(1), I(1))['status'], 'unsupported')
        self.assertEqual(apply('+', I(1))['code'], 'ARITY')

    def test_unobserved_does_not_become_a_value(self):
        self.assertEqual(apply('+', I(1), None)['status'], 'unknown')
        self.assertEqual(apply('==', None, I(1))['status'], 'unknown')
        self.assertEqual(apply('+', bits('1'), None)['status'], 'unsupported')


class ConditionIntegrationTests(unittest.TestCase):
    def test_case_equality_in_conditions(self):
        x = {'a': bits('10xz'), 'b': bits('10xz')}
        self.assertTrue(evaluate_condition('a === b', x)['value']['value'])
        self.assertEqual(evaluate_condition('a == b', x)['status'], 'unknown')
        self.assertFalse(evaluate_condition('a !== b', x)['value']['value'])
        self.assertEqual(evaluate_condition('a === c', x)['status'], 'unknown')
        self.assertEqual(evaluate_condition('a === 1', x)['status'], 'error')


if __name__ == '__main__':
    unittest.main()
