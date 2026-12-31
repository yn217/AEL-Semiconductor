import unittest

from sael.core.expression_operation_review import apply_reviewed as apply, previous_sample


def I(n): return dict(type='Int', value=n)
def U(n): return dict(type='UInt', value=n)
def B(v): return dict(type='Bool', value=v)
def bits(s): return dict(type='Bits', width=len(s), signed=False, bits=s)
def Q(n, unit, domain=None):
    result = dict(type='Quantity', value=n, unit=unit)
    if domain is not None: result['domain'] = domain
    return result


class ExpressionOperationReviewTests(unittest.TestCase):
    def test_integer_results_preserve_domain_across_operations(self):
        a, b = dict(I(-7), domain='clk'), dict(I(3), domain='clk')
        for op, value in (('+', -4), ('-', -10), ('*', -21), ('/', -2), ('%', -1)):
            with self.subTest(op=op):
                self.assertEqual(apply(op, a, b)['value'], dict(I(value), domain='clk'))
        self.assertEqual(apply('==', apply('+', a, b)['value'], dict(I(-4), domain='other'))['code'],
                         'DOMAIN_MISMATCH')

    def test_arithmetic_and_functions(self):
        cases = [('+', (I(255), I(1)), I(256)), ('/', (I(-7), I(3)), I(-2)),
                 ('%', (I(-7), I(3)), I(-1)), ('min', (I(5), I(2)), I(2)),
                 ('max', (I(5), I(2)), I(5)), ('ceil_div', (U(7), U(3)), U(3)),
                 ('clog2', (U(1),), U(0)), ('wrap_inc', (U(3), U(4)), U(0))]
        for op, args, expected in cases:
            with self.subTest(op=op): self.assertEqual(apply(op, *args)['value'], expected)
        for op, args in [('-', (U(0), U(1))), ('/', (I(1), I(0))),
                         ('clog2', (I(0),)), ('wrap_inc', (I(4), I(4)))]:
            self.assertEqual(apply(op, *args)['status'], 'error')
        self.assertEqual(apply('+', bits('01'), bits('01'))['status'], 'unsupported')

    def test_four_state_and_logic(self):
        self.assertEqual(apply('==', bits('10xz'), bits('10xz'))['status'], 'unknown')
        self.assertEqual(apply('===', bits('10xz'), bits('10xz'))['value'], B(True))
        self.assertEqual(apply('~', bits('10xz'))['value'], bits('01xx'))
        self.assertEqual(apply('is_known', bits('10xz'))['value'], B(False))
        self.assertEqual(apply('is_known', None)['status'], 'unknown')
        self.assertEqual(apply('&&', B(False), None)['value'], B(False))
        self.assertEqual(apply('||', B(True), None)['value'], B(True))
        self.assertEqual(apply('&&', B(False), I(1))['status'], 'error')
        self.assertEqual(apply('<', None, B(True))['status'], 'error')
        self.assertEqual(apply('===', None, I(1))['status'], 'error')
        self.assertEqual(apply('/', None, I(0))['code'], 'DIV_ZERO')

    def test_units_domains_and_profiles(self):
        self.assertEqual(apply('==', Q(1, 'ns'), Q(1000, 'ps'))['value'], B(True))
        self.assertEqual(apply('<', Q(1, 'cycle', 'a'), Q(2, 'cycle', 'b'))['code'], 'DOMAIN_MISMATCH')
        a, b = dict(type='Enum', enum='A', value='X'), dict(type='Enum', enum='B', value='X')
        self.assertEqual(apply('==', a, b)['code'], 'ENUM_MISMATCH')
        self.assertEqual(apply('+', I(1), I(2), language='other')['status'], 'unsupported')
        self.assertEqual(previous_sample([None], 0, 'clk')['status'], 'unknown')
