from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import expression_engine as engine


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


if __name__ == '__main__':
    unittest.main()
