"""Rule-by-rule check of parse_condition against the docs/12 §6 sael-expr-v1 EBNF (issue #272).

Gaps between the EBNF and the parser are pinned as expectedFailure so they stay visible.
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


class EbnfGapsInParser(unittest.TestCase):
    """EBNF accepts these; the parser does not yet (arithmetic, unary minus, calls)."""

    @unittest.expectedFailure
    def test_sum_and_product_rules(self):
        self.assertEqual(kind('a + b * c'), 'add')

    @unittest.expectedFailure
    def test_unary_minus(self):
        self.assertNotEqual(kind('-a'), 'unknown')

    @unittest.expectedFailure
    def test_function_call_primary(self):
        self.assertNotEqual(kind('wrap_inc(wr_ptr, DEPTH)'), 'unknown')

    def test_gaps_are_reported_unsupported_by_the_engine(self):
        for text in ('a + b', '-a', 'clog2(a)', 'wrap_inc(a, b)'):
            self.assertEqual(kind(text), 'unknown', text)


if __name__ == '__main__':
    unittest.main()
