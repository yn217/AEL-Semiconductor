from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from expr_eval import evaluate_condition as run


def bits(text, signed=False):
    return dict(type='Bits', width=len(text), signed=signed, bits=text)


def codes(result):
    return [d['code'] for d in result['diagnostics']]


class ExpressionEvaluatorTests(unittest.TestCase):
    def test_literal_limits_are_reported_before_large_conversions(self):
        for text, code in [('9' * 3000, 'INTEGER_LIMIT'),
                           ("9" * 100 + "'b1", 'WIDTH_LIMIT'),
                           ("1'b" + '0' * 5000, 'WIDTH_LIMIT')]:
            result = run(text)
            self.assertEqual(result['status'], 'limit')
            self.assertEqual(codes(result), [code])

    def test_known_values_are_decided_and_match_an_independent_oracle(self):
        ops = {'==': lambda a, b: a == b, '!=': lambda a, b: a != b, '<': lambda a, b: a < b,
               '<=': lambda a, b: a <= b, '>': lambda a, b: a > b, '>=': lambda a, b: a >= b}
        for signed in (False, True):
            tag = 's' if signed else ''
            for a, b in product(range(16), repeat=2):
                value = lambda n: n - 16 if signed and n >= 8 else n
                for op, oracle in ops.items():
                    got = run(f"x {op} y", dict(x=bits(format(a, '04b'), signed), y=bits(format(b, '04b'), signed)))
                    self.assertEqual((got['status'], got['value']['value']),
                                     ('value', oracle(value(a), value(b))), (signed, a, op, b))
        self.assertTrue(run("4'sd1 == 4'sb0001")['value']['value'])  # literal forms agree

    def test_four_state_unobserved_unsupported_error_and_limit_are_separate(self):
        self.assertEqual((run("x == 4'hf", dict(x=bits('11xz')))['status'], codes(run("x == 4'hf", dict(x=bits('11xz'))))),
                         ('unknown', ['FOUR_STATE']))
        unobserved = run("x == 4'hf")
        self.assertEqual((unobserved['status'], codes(unobserved)), ('unknown', ['UNOBSERVED']))
        self.assertEqual(run("4'b10xz == 4'b10xz")['status'], 'unknown')  # == on X/Z, not true
        self.assertEqual(run("8'hff + 1")['status'], 'unsupported')        # arithmetic is outside the grammar
        self.assertEqual(run("a ? b : c")['status'], 'unsupported')
        mismatch = run("x == 8'hff", dict(x=bits('1111')))
        self.assertEqual((mismatch['status'], codes(mismatch)), ('error', ['WIDTH_MISMATCH']))
        self.assertEqual(codes(run("x == 4'sd1", dict(x=bits('0001')))), ['WIDTH_MISMATCH'])  # signedness differs
        self.assertEqual(codes(run("1 == 4'd1")), ['TYPE_MISMATCH'])  # no implicit Int/Bits conversion
        self.assertEqual(codes(run("300 == 8'd300")), ['LITERAL_OVERFLOW'])
        self.assertEqual(run("5000'b1 == 5000'b1")['status'], 'limit')

    def test_bare_reference_preserves_four_state_value(self):
        result = run('x', dict(x=bits('10xz')))
        self.assertEqual((result['status'], codes(result), result['value']), ('value', [], bits('10xz')))
        self.assertEqual(run("4'b10xz")['value'], bits('10xz'))
        self.assertEqual(codes(run('x')), ['UNOBSERVED'])
        self.assertEqual(run('x', dict(x=bits('1010')))['status'], 'value')
        wide = dict(type='Bits', width=4097, signed=False, bits='0' * 4097)
        self.assertEqual(codes(run('x', dict(x=wide))), ['WIDTH_LIMIT'])

    def test_three_valued_logic_keeps_unknown_unless_decided_and_never_hides_errors(self):
        t, f = dict(type='Bool', value=True), dict(type='Bool', value=False)
        self.assertFalse(run("a && b", dict(a=f))['value']['value'])
        self.assertTrue(run("a || b", dict(a=t))['value']['value'])
        self.assertEqual(run("a && b", dict(a=t))['status'], 'unknown')
        self.assertEqual(run("a || b", dict(a=f))['status'], 'unknown')
        self.assertEqual(run("!b")['status'], 'unknown')
        # A false left side must not short-circuit past a type error on the right.
        hidden = run("a && x", dict(a=f, x=dict(type='Int', value=1)))
        self.assertEqual((hidden['status'], codes(hidden)), ('error', ['NOT_BOOL']))
        self.assertEqual(codes(run("a && 1", dict(a=f))), ['NOT_BOOL'])

    def test_bad_bindings_are_errors_and_budgets_are_limits(self):
        self.assertEqual(codes(run("x == 4'hf", dict(x=dict(type='Bits', width=4, signed=False, bits='11')))), ['BAD_BINDING'])
        self.assertEqual(codes(run("x == 1", dict(x=dict(type='Real', value=1.0)))), ['BAD_BINDING'])
        deep = "(" * 200 + "a" + ")" * 200  # docs/90: depth limit 128
        self.assertIn(run(deep, dict(a=dict(type='Bool', value=True)))['status'], ('unsupported', 'limit'))

    def test_bool_equality_and_malformed_inputs_never_crash(self):
        t, f = dict(type='Bool', value=True), dict(type='Bool', value=False)
        self.assertEqual([run(f"a {op} b", dict(a=t, b=f))['value']['value'] for op in ('==', '!=')], [False, True])
        self.assertEqual(codes(run("a < b", dict(a=t, b=f))), ['NOT_ORDERED'])
        from expr_eval import evaluate
        self.assertEqual(codes(evaluate(dict(kind='bogus'))), ['UNSUPPORTED_NODE'])
        for bad in (dict(type='Bits', bits='01'), dict(type='Int'), dict(type='Int', value=True),
                    dict(type='Bool', value=1), dict(type='Bits', width=0, signed=False, bits='')):
            self.assertEqual(codes(run("x == x", dict(x=bad))), ['BAD_BINDING'], bad)

    def test_evaluator_never_invents_a_pass(self):
        for text in ("", "REQ-1 is satisfied", "occupancy == 8 && full"):
            self.assertNotEqual(run(text)['status'], 'value', text)


if __name__ == '__main__':
    unittest.main()
