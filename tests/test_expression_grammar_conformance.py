"""Rule-by-rule check of parse_condition against the docs/12 §6 sael-expr-v1 EBNF (issue #272).

"""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from spec_expression import parse_condition
import expression_engine


def kind(text):
    return parse_condition(text)['kind']


class EbnfRules(unittest.TestCase):
    def test_or_is_left_associative_and_lowest(self):
        tree = parse_condition('a || b && c || d')
        self.assertEqual(tree['kind'], 'or')
        self.assertEqual(tree['left']['kind'], 'or')
        self.assertEqual(tree['left']['right']['kind'], 'and')

    def test_and_binds_tighter_than_or_and_looser_than_equality(self):
        tree = parse_condition('a == b && c != d')
        self.assertEqual((tree['kind'], tree['left']['kind'], tree['right']['kind']), ('and', 'eq', 'ne'))

    def test_equality_operators_chain_left_to_right(self):
        for op, name in (('==', 'eq'), ('!=', 'ne'), ('===', 'case_eq'), ('!==', 'case_ne')):
            self.assertEqual(kind(f'a {op} b'), name)
        tree = parse_condition('a == b != c')
        self.assertEqual((tree['kind'], tree['left']['kind']), ('ne', 'eq'))

    def test_relation_binds_tighter_than_equality(self):
        tree = parse_condition('a < b == c >= d')
        self.assertEqual((tree['kind'], tree['left']['kind'], tree['right']['kind']), ('eq', 'lt', 'ge'))
        for op, name in (('<', 'lt'), ('<=', 'le'), ('>', 'gt'), ('>=', 'ge')):
            self.assertEqual(kind(f'a {op} b'), name)

    def test_relation_is_not_chainable(self):
        for text in ('a < b < c', 'a <= b >= c', 'a > b < c'):
            self.assertEqual(kind(text), 'unknown', text)
        self.assertEqual(kind('(a < b) < c'), 'lt')

    def test_not_is_unary_and_nests(self):
        self.assertEqual(kind('!!a'), 'not')
        self.assertEqual(parse_condition('!a == b')['kind'], 'eq')

    def test_parentheses_and_primaries(self):
        self.assertEqual(kind('(a)'), 'group')
        self.assertEqual(kind("8'hff"), 'literal')
        self.assertEqual(kind('12'), 'literal')
        self.assertEqual(kind('wr_ptr'), 'ref')

    def test_malformed_input_is_unknown_not_guessed(self):
        for text in ('', 'a &&', '(a', 'a)', '== a', 'a b', "0'b1", "4'b12", 'a ==', '!'):
            self.assertEqual(kind(text), 'unknown', text)

    def test_ebnf_extensions_outside_current_scope_are_not_evaluated(self):
        for text in ('a & b', 'a | b', 'a ^ b', '~a'):
            self.assertEqual(expression_engine.evaluate_spec_expression(text, dict(
                a=dict(type='Bool', value=True), b=dict(type='Bool', value=True)))['status'], 'unsupported', text)


class EbnfUnaryAndCalls(unittest.TestCase):
    def test_sum_and_product_rules(self):
        self.assertEqual(kind('a + b * c'), 'add')

    def test_unary_minus_applies_to_any_operand(self):
        self.assertEqual(kind('-a'), 'neg')
        self.assertEqual(kind('- 7'), 'neg')
        self.assertEqual(kind('-(1)'), 'neg')
        tree = parse_condition('-a * b')
        self.assertEqual((tree['kind'], tree['left']['kind']), ('mul', 'neg'))
        self.assertEqual(kind('-7'), 'literal')
        self.assertEqual(kind("-8'hff"), 'neg')

    def test_unary_minus_evaluation(self):
        def run(text, **bindings):
            return expression_engine.evaluate_spec_expression(text, bindings)
        self.assertEqual(run('-a == 1', a=dict(type='Int', value=-1))['value']['value'], True)
        self.assertEqual(run('- 7 == -7')['value']['value'], True)
        self.assertEqual(run('-(a) == -1', a=dict(type='Int', value=1))['value']['value'], True)

    def test_unary_minus_type_and_unobserved_errors(self):
        def run(text, **bindings):
            return expression_engine.evaluate_spec_expression(text, bindings)
        self.assertEqual(run('-a', a=dict(type='Bool', value=True))['status'], 'error')
        self.assertEqual(run('-a', a=dict(type='Bits', width=2, signed=False, bits='01'))['status'], 'unsupported')
        self.assertEqual(run('-a')['status'], 'unknown')

    def test_function_call_primary(self):
        self.assertNotEqual(kind('wrap_inc(wr_ptr, DEPTH)'), 'unknown')


if __name__ == '__main__':
    unittest.main()
