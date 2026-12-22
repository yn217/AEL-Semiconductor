from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import expression_engine as engine
from expression_engine import analyze
from spec_expression import parse_condition


def B(v):
    return dict(type='Bool', value=v)


def I(v):
    return dict(type='Int', value=v)


def bits(s, signed=False):
    return dict(type='Bits', width=len(s), signed=signed, bits=s)


def codes(result):
    return [d['code'] for d in result['diagnostics']]


class ExpressionEngineScopeTests(unittest.TestCase):
    def test_profile_declares_scope_and_no_sv_compatibility(self):
        p = engine.profile()
        self.assertEqual(p['grammar'], 'sael-expr-v1')
        self.assertFalse(p['svCompatible'])
        self.assertEqual(p['bitsArithmetic'], 'unsupported')
        self.assertEqual(p['predicateTextExecution'], 'never')

    def test_grammar_expression_is_decided(self):
        got = engine.evaluate_spec_expression("a == 1'b1 && !b", dict(
            a=dict(type='Bits', width=1, signed=False, bits='1'), b=dict(type='Bool', value=False)))
        self.assertEqual((got['status'], got['value']['value']), ('value', True))

    def test_later_extensions_are_not_grammar(self):
        for text, kind in (("a & b", 'bitwise'), ("a | b == 1", 'bitwise'), ("~a == 1", 'bitwise'),
                           ("a ? b : c", 'conditional'), ("a[3:0] == 4'h1", 'slice'),
                           ("{a, b} == 8'h1", 'concat'), ("a << 1 == 2", 'shift')):
            got = engine.evaluate_spec_expression(text)
            self.assertEqual((got['status'], codes(got)), ('unsupported', ['LATER_EXTENSION']), text)
            self.assertIn(kind, got['diagnostics'][0]['message'])

    def test_bits_arithmetic_is_unsupported_not_a_value(self):
        for text in ("8'hff + 1 == 8'h00", "a - b == 1", "a * 2 == 4"):
            got = engine.evaluate_spec_expression(text)
            self.assertEqual((got['status'], codes(got)), ('unsupported', ['BITS_ARITHMETIC']), text)
            self.assertNotIn('value', got)

    def test_language_version_mismatch_is_unsupported(self):
        for lang in ('sael-expr-v2', 'systemverilog', ''):
            got = engine.evaluate_spec_expression('a == 1', language=lang)
            self.assertEqual((got['status'], codes(got)), ('unsupported', ['LANGUAGE_VERSION']))

    def test_predicate_text_and_rtl_expressions_are_never_executed(self):
        got = engine.evaluate_predicate_text('wr_en == 1', dict(wr_en=dict(type='Int', value=1)))
        self.assertEqual((got['status'], codes(got)), ('unsupported', ['PREDICATE_TEXT_NOT_EXECUTED']))
        got = engine.evaluate_rtl_expression('a == 1')
        self.assertEqual((got['status'], codes(got)), ('unsupported', ['RTL_SEPARATE_PATH']))

    def test_wildcard_literal_is_not_a_conditional(self):
        got = engine.evaluate_spec_expression("a == 4'b1?0z")
        self.assertNotIn('LATER_EXTENSION', codes(got))

    def test_unobserved_and_garbage_are_not_decided(self):
        self.assertEqual(engine.evaluate_spec_expression('a == 1')['status'], 'unknown')
        self.assertEqual(engine.evaluate_spec_expression('== ==')['status'], 'unsupported')


def ref(name='a'):
    return dict(kind='ref', text=name, startByte=0, endByte=1)


class ExpressionEngineTest(unittest.TestCase):
    def test_value_and_dependencies(self):
        r = analyze('a == 3 && b', dict(a=I(3), b=B(True)))
        self.assertEqual((r['status'], r['value']['value']), ('value', True))
        self.assertEqual(r['dependencies'], ['a', 'b'])

    def test_type_error_found_before_evaluation_even_in_decided_branch(self):
        r = analyze('false && (a == 1)', dict(a=bits('01')))
        self.assertEqual((r['status'], r['stage']), ('error', 'typecheck'))
        self.assertEqual(codes(analyze('x || (a == b)', dict(a=I(1), b=B(True)))), ['TYPE_MISMATCH'])
        self.assertEqual(codes(analyze('true || (a == 1)', dict(a=bits('01')))), ['TYPE_MISMATCH'])

    def test_width_and_bool_rules(self):
        self.assertEqual(codes(analyze('a == b', dict(a=bits('01'), b=bits('011')))), ['WIDTH_MISMATCH'])
        self.assertEqual(codes(analyze('a < b', dict(a=B(True), b=B(False)))), ['NOT_ORDERED'])
        self.assertEqual(codes(analyze('a && true', dict(a=I(1)))), ['NOT_BOOL'])

    def test_scope_resolution(self):
        r = analyze('a == 1', scope={})
        self.assertEqual((r['status'], r['stage']), ('error', 'scope'))
        r = analyze('a == 1', scope={'a': ('Int',)})
        self.assertEqual((r['status'], codes(r)), ('unknown', ['UNOBSERVED']))
        self.assertEqual(codes(analyze('a && b', scope={'a': ('Int',), 'b': ('Bool',)})), ['NOT_BOOL'])

    def test_unsupported_and_code_like_input_never_runs(self):
        for text in ('__import__("os")', 'a.b == 1', 'open(f)', 'http://x', 'a + 1',
                     'when full then reject', '', 'a == 1; b'):
            r = analyze(text, dict(a=I(1)))
            self.assertEqual((r['status'], r['stage']), ('unsupported', 'parse'), text)

    def test_limits(self):
        self.assertEqual(analyze("a == 4097'b0", {})['status'], 'limit')
        self.assertEqual(analyze("a == 4096'b0", {})['status'], 'unknown')
        node = ref()
        for _ in range(127):
            node = dict(kind='not', operand=node, startByte=0, endByte=1)
        self.assertNotEqual(analyze(node, dict(a=B(True)))['status'], 'limit')
        deeper = dict(kind='not', operand=node, startByte=0, endByte=1)
        self.assertEqual(analyze(deeper, dict(a=B(True)))['status'], 'limit')
        wide = ref()
        for _ in range(10000):
            wide = dict(kind='group', operand=wide, startByte=0, endByte=1)
        self.assertEqual(analyze(wide, dict(a=B(True)))['status'], 'limit')

    def test_four_state_and_unobserved_stay_unknown_with_distinct_codes(self):
        self.assertEqual(codes(analyze('a == b', dict(a=bits('0x'), b=bits('00')))), ['FOUR_STATE'])
        self.assertEqual(codes(analyze('a == 1', {})), ['UNOBSERVED'])

    def test_bad_binding_and_ast_input(self):
        self.assertEqual(analyze('a == 1', dict(a=dict(type='Int', value='1')))['status'], 'error')
        self.assertEqual(analyze(parse_condition('a == 1'), dict(a=I(1)))['status'], 'value')
        tree = dict(kind='and', left=dict(kind='unknown', reason='r'), right=ref())
        self.assertEqual(analyze(tree, {})['status'], 'unsupported')


if __name__ == '__main__':
    unittest.main()
