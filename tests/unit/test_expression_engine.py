from fractions import Fraction
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import expression_engine as engine
from expression_engine import analyze, apply, prev
from expr_eval import evaluate_condition
from spec_expression import parse_condition


def I(n):
    return dict(type='Int', value=n)


def U(n):
    return dict(type='UInt', value=n)


def B(v):
    return dict(type='Bool', value=v)


def bits(text, signed=False):
    return dict(type='Bits', width=len(text), signed=signed, bits=text)


def codes(result):
    return [d['code'] for d in result['diagnostics']]


class ExpressionEngineScopeTests(unittest.TestCase):
    def test_malformed_ast_returns_parse_error(self):
        for tree in (None, {'kind': 'and', 'left': None}, {'kind': 'call', 'name': 'min', 'args': None}):
            result = analyze(tree)
            self.assertEqual((result['status'], result['stage'], codes(result)), ('error', 'parse', ['INVALID_AST']))

    def test_parser_budget_precedes_extension_detection(self):
        result = engine.evaluate_spec_expression('!' * 200 + 'a')
        self.assertEqual((result['status'], codes(result)), ('limit', ['AST_LIMIT']))
        self.assertEqual(result['diagnostics'][0]['budget'], 'depth')
        self.assertEqual(engine.evaluate_spec_expression('a[0]')['diagnostics'][0]['code'], 'LATER_EXTENSION')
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

    def test_analyze_cannot_bypass_language_gate_with_ast(self):
        for text in ('a & b', '~a', 'a << 1', 'a[0]', '{a,b}', 'a ? b : c'):
            for source in (text, parse_condition(text, arithmetic=True)):
                result = analyze(source, dict(a=bits('01'), b=bits('01')))
                self.assertEqual(result['status'], 'unsupported', text)
                self.assertNotIn('value', result)

    def test_bits_arithmetic_is_unsupported_not_a_value(self):
        for text in ("8'hff + 1 == 8'h00", "a - b == 1", "a * 2 == 4"):
            got = engine.evaluate_spec_expression(text)
            self.assertEqual((got['status'], codes(got)), ('unsupported', ['BITS_ARITHMETIC']), text)
            self.assertNotIn('value', got)

    def test_declared_integer_without_observation_is_unknown_not_bits_arithmetic(self):
        got = engine.evaluate_spec_expression('count + 1', scope={'count': ('Int',)})
        self.assertEqual(got['status'], 'unknown')
        self.assertIn('UNOBSERVED', codes(got))
        bits = engine.evaluate_spec_expression('count + 1', scope={'count': ('Bits', 8, False)})
        self.assertEqual((bits['status'], codes(bits)), ('unsupported', ['BITS_ARITHMETIC']))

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
        for text in ('__import__("os")', 'a.b == 1', 'http://x',
                     'when full then reject', '', 'a == 1; b'):
            r = analyze(text, dict(a=I(1)))
            self.assertEqual((r['status'], r['stage']), ('unsupported', 'parse'), text)
        r = analyze('open(f)', dict(a=I(1)))
        self.assertEqual((r['status'], r['stage'], codes(r)), ('unsupported', 'operations', ['FUNCTION_NOT_ALLOWED']))
        r = analyze('a + 1', dict(a=I(1)))
        self.assertEqual((r['status'], r['value']['value']), ('value', 2))
        r = analyze("a + 1", dict(a=bits('01')))
        self.assertEqual((r['status'], codes(r)), ('unsupported', ['BITS_ARITHMETIC']))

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

    def test_text_input_limits(self):
        a = dict(a=B(True))
        for text, expected in (('!' * 127 + 'a', 'value'), ('!' * 128 + 'a', 'limit'),
                               ('(' * 127 + 'a' + ')' * 127, 'value'), ('(' * 128 + 'a' + ')' * 128, 'limit'),
                               ('(' * 300 + 'a' + ')' * 300, 'limit'),
                               ('a' + ' && a' * 6000, 'limit'), ('a' + ' && a' * 127, 'value'),
                               ('a' + ' && a' * 128, 'limit')):
            r = analyze(text, a)
            self.assertEqual(r['status'], expected, text[:20])
            if expected == 'limit':
                self.assertEqual((r['stage'], codes(r)), ('parse', ['AST_LIMIT']))

        def balanced(leaves):
            if leaves == 1:
                return 'a'
            half = leaves // 2
            return f'({balanced(half)} && {balanced(leaves - half)})'

        def nodes(text):
            return sum(1 for _ in engine._walk(parse_condition(text, None, None, None)))
        exact = balanced(3334)
        self.assertEqual(nodes(exact), 10000)
        self.assertEqual(analyze(exact, a)['status'], 'value')
        over = '(' + exact + ')'
        self.assertEqual(nodes(over), 10001)
        self.assertEqual(analyze(over, a)['status'], 'limit')
        self.assertEqual(analyze('a && ' + 'a && ' * 30000 + 'a', a)['status'], 'limit')
        self.assertEqual(analyze("a == 4097'b0", {})['status'], 'limit')

    def test_parser_budgets_are_unchanged_for_default_callers(self):
        self.assertEqual(parse_condition('(' * 300 + 'a' + ')' * 300)['reason'], 'Condition exceeds token budget')
        self.assertEqual(parse_condition('a' + ' && a' * 6000)['kind'], 'unknown')
        self.assertEqual(parse_condition('(' * 33 + 'a' + ')' * 33)['kind'], 'unknown')
        self.assertEqual(parse_condition('(' * 100 + 'a' + ')' * 100, max_tokens=None, max_depth=128)['kind'], 'group')

    def test_four_state_and_unobserved_stay_unknown_with_distinct_codes(self):
        self.assertEqual(codes(analyze('a == b', dict(a=bits('0x'), b=bits('00')))), ['FOUR_STATE'])
        self.assertEqual(codes(analyze('a == 1', {})), ['UNOBSERVED'])

    def test_bad_binding_and_ast_input(self):
        self.assertEqual(analyze('a == 1', dict(a=dict(type='Int', value='1')))['status'], 'error')
        self.assertEqual(analyze(parse_condition('a == 1'), dict(a=I(1)))['status'], 'value')
        tree = dict(kind='and', left=dict(kind='unknown', reason='r'), right=ref())
        self.assertEqual(analyze(tree, {})['status'], 'unsupported')


def Q(n, unit, domain=None):
    return dict(type='Quantity', value=n, unit=unit, domain=domain)


def val(result):
    assert result['status'] == 'value', result
    return result['value']


class EngineTests(unittest.TestCase):
    def test_invalid_typed_operands(self):
        self.assertEqual(apply('&&', dict(type='Bool', value=1), B(True))['code'], 'BAD_VALUE')
        self.assertEqual(apply('+', dict(type='UInt', value=-1), U(1))['code'], 'BAD_VALUE')
        self.assertEqual(apply('+', dict(type='Int', value=True), I(1))['code'], 'BAD_VALUE')
        self.assertEqual(apply('~', dict(type='Bits', bits='0', width=True, signed=False))['code'], 'BAD_VALUE')
        self.assertEqual(apply(None, I(1))['code'], 'BAD_OPERATOR')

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
        self.assertEqual(apply('==', x, x)['code'], 'XZ_COMPARISON')
        self.assertEqual(apply('==', None, x)['code'], 'UNOBSERVED')
        self.assertEqual(apply('<', bits('1111', True), bits('0001', False))['code'], 'WIDTH_MISMATCH')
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
        clk = dict(I(1), domain='clk')
        self.assertEqual(prev([clk, None], 0, 'clk')['value'], clk)
        self.assertEqual(prev([clk, None], 1, 'clk')['status'], 'unknown')
        self.assertEqual(prev([clk], 5, 'clk')['status'], 'unknown')
        self.assertEqual(prev([clk], -1, 'clk')['status'], 'error')
        self.assertEqual(prev([clk], 0, 'other')['code'], 'DOMAIN_MISMATCH')
        self.assertEqual(prev([clk], 0, None)['code'], 'DOMAIN_MISSING')
        self.assertEqual(prev([clk], 0, '')['code'], 'DOMAIN_MISSING')

    def test_min_max_require_the_same_clock_domain(self):
        a, b = dict(I(1), domain='a'), dict(I(2), domain='b')
        self.assertEqual(apply('min', a, b)['code'], 'DOMAIN_MISMATCH')
        self.assertEqual(apply('max', a, I(2))['code'], 'DOMAIN_MISMATCH')
        r = val(apply('min', a, dict(I(2), domain='a')))
        self.assertEqual((r['value'], r['domain']), (1, 'a'))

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

    def test_uint_bindings_in_conditions(self):
        x = {'a': U(5), 'b': U(3), 'one': U(1), 'two': U(2)}
        self.assertTrue(evaluate_condition('a - b == two', x)['value']['value'])
        self.assertTrue(evaluate_condition('a / b == one', x)['value']['value'])
        self.assertTrue(evaluate_condition('a % b == two', x)['value']['value'])
        self.assertTrue(evaluate_condition('b < a', x)['value']['value'])
        self.assertEqual(evaluate_condition('b - a', x)['diagnostics'][-1]['code'], 'UINT_NEGATIVE')
        self.assertEqual(evaluate_condition('a / (a - a)', x)['diagnostics'][-1]['code'], 'DIV_ZERO')
        self.assertEqual(evaluate_condition('a + 1', x)['diagnostics'][-1]['code'], 'TYPE_MISMATCH')

    def test_enum_bindings_in_conditions(self):
        idle = dict(type='Enum', enum='State', value='IDLE')
        x = {'a': idle, 'b': dict(idle), 'c': dict(idle, value='RUN'), 'd': dict(idle, enum='Other')}
        self.assertTrue(evaluate_condition('a == b', x)['value']['value'])
        self.assertFalse(evaluate_condition('a == c', x)['value']['value'])
        self.assertEqual(evaluate_condition('a == d', x)['diagnostics'][-1]['code'], 'ENUM_MISMATCH')
        self.assertEqual(evaluate_condition('a < b', x)['diagnostics'][-1]['code'], 'NOT_ORDERED')

    def test_quantity_bindings_in_conditions(self):
        x = {'a': Q(1, 'kHz'), 'b': Q(2000, 'Hz'), 'c': Q(1, 'Hz'), 'd': Q(1, 's')}
        self.assertTrue(evaluate_condition('a < b', x)['value']['value'])
        self.assertTrue(evaluate_condition('a == b', x)['value']['value'] is False)
        self.assertEqual(evaluate_condition('c < d', x)['diagnostics'][-1]['code'], 'UNIT_MISMATCH')

    def test_malformed_uint_and_enum_bindings_are_rejected(self):
        self.assertEqual(evaluate_condition('a == 1', {'a': dict(type='UInt', value=-1)})['status'], 'error')
        self.assertEqual(evaluate_condition('a == a', {'a': dict(type='Enum', enum='', value='X')})['status'], 'error')


class StagedPipelineTests(unittest.TestCase):
    def test_condition_path_runs_typecheck_before_evaluation(self):
        result = evaluate_condition('(a + 1) && x', {'a': I(1)})
        self.assertEqual((result['status'], result['stage'], codes(result)), ('error', 'typecheck', ['NOT_BOOL']))

    def test_spec_path_typechecks_arithmetic_of_bool_operands(self):
        for text in ('a + b', 'a - 1 == 0 && a * b'):
            result = engine.evaluate_spec_expression(text, dict(a=B(True), b=B(True)))
            self.assertEqual((result['status'], codes(result)), ('error', ['TYPE_MISMATCH']), text)

    def test_arithmetic_type_mismatch_is_found_in_unevaluated_branch(self):
        result = evaluate_condition('(a == 2) && ((a + b) == 1)', {'a': I(2), 'b': B(True)})
        self.assertEqual((result['status'], codes(result)), ('error', ['TYPE_MISMATCH']))

    def test_arithmetic_static_type_is_checked_without_bindings(self):
        result = analyze(parse_condition('(a + b) == 1 && c'), scope=dict(a=('Int',), b=('UInt',), c=('Bool',)))
        self.assertEqual((result['status'], result['stage'], codes(result)), ('error', 'typecheck', ['TYPE_MISMATCH']))

    def test_function_arguments_and_results_are_typed(self):
        scope = dict(x=('Bool',), n=('Int',), u=('UInt',))
        cases = (('is_known(x)', None), ('clog2(x)', 'TYPE_MISMATCH'), ('clog2(n, n)', 'ARITY'),
                 ('min(n, u)', 'TYPE_MISMATCH'), ('min()', 'ARITY'), ('ceil_div(n, n) == u', None),
                 ('ceil_div(n, n) && x', 'NOT_BOOL'), ('is_known(n) == x', None))
        for text, code in cases:
            result = analyze(parse_condition(text), scope=scope)
            if code:
                self.assertEqual((result['stage'], codes(result)), ('typecheck', [code]), text)
            else:
                self.assertEqual(result['stage'], 'evaluate', text)

    def test_disallowed_function_is_not_typed_as_unknown(self):
        result = analyze(parse_condition('foo(n) == 1'), scope=dict(n=('Int',)))
        self.assertEqual((result['status'], codes(result)), ('unsupported', ['FUNCTION_NOT_ALLOWED']))

    def test_huge_decimal_literal_is_a_limit_diagnostic(self):
        text = '1' * 5000 + ' == 1'
        for result in (analyze(text), evaluate_condition(text)):
            self.assertEqual((result['status'], codes(result)), ('limit', ['INT_LITERAL_TOO_LARGE']))
        self.assertEqual((engine.evaluate_spec_expression(text)['status'], codes(engine.evaluate_spec_expression(text))),
                         ('limit', ['INT_LITERAL_TOO_LARGE']))

    def test_huge_decimal_literal_in_sized_literal_is_a_limit_diagnostic(self):
        result = evaluate_condition("8'd" + '9' * 5000 + ' == 1')
        self.assertEqual((result['status'], codes(result)), ('limit', ['INT_LITERAL_TOO_LARGE']))

    def test_binding_wider_than_bits_limit_is_limit(self):
        wide = bits('0' * 5000)
        narrow = bits('0' * 4096)
        for result in (analyze('a == b', dict(a=wide, b=wide)), evaluate_condition('a == b', dict(a=wide, b=wide)),
                       engine.evaluate_spec_expression('a == b', dict(a=wide, b=wide))):
            self.assertEqual((result['status'], codes(result)), ('limit', ['WIDTH_LIMIT']))
        self.assertEqual(evaluate_condition('a == b', dict(a=narrow, b=narrow))['status'], 'value')


class NumericOperandsBeforeEvaluationTests(unittest.TestCase):
    def test_unbound_numeric_in_bool_context_is_type_error_on_both_paths(self):
        for text in ('(a + b) && (1 == 2)', '(a + b) || (1 == 1)', '-a && (1 == 2)',
                     'min(a, b) && (1 == 2)', '!(a + b)'):
            result = analyze(parse_condition(text))
            self.assertEqual((result['status'], result['stage'], codes(result)), ('error', 'typecheck', ['NOT_BOOL']), text)
            public = engine.evaluate_spec_expression(text)
            self.assertEqual((public['status'], codes(public)), ('error', ['NOT_BOOL']), text)

    def test_numeric_compared_with_bool_is_type_mismatch(self):
        result = analyze(parse_condition('(a + b) == (1 == 2)'))
        self.assertEqual((result['status'], codes(result)), ('error', ['TYPE_MISMATCH']))

    def test_unbound_numeric_compare_stays_undecided(self):
        result = analyze(parse_condition('(a + b) == 3'))
        self.assertEqual(result['status'], 'unknown')

    def test_public_path_reports_dependencies_after_typecheck(self):
        result = engine.evaluate_spec_expression('a == 1 && b', dict(a=I(1), b=B(True)))
        self.assertEqual((result['status'], result['stage'], result['dependencies']), ('value', 'evaluate', ['a', 'b']))


class PublicPathStagingTests(unittest.TestCase):
    def test_unknown_function_preserves_unobserved_reason(self):
        from unittest.mock import patch
        unknown = dict(status='unknown', code='SAMPLE_UNAVAILABLE', message='sample unavailable')
        with patch.object(engine, 'apply', return_value=unknown):
            result = evaluate_condition('clog2(a)', dict(a=U(4)))
        self.assertEqual(result['status'], 'unknown')
        self.assertEqual(codes(result), ['SAMPLE_UNAVAILABLE'])

    def test_declared_scope_and_context_cannot_be_overridden_by_bindings(self):
        bits = dict(type='Bits', width=4, signed=False, bits='0001')
        cases = [
            (dict(a=I(1)), dict(b=('Int',)), None, 'UNRESOLVED_SYMBOL'),
            (dict(a=bits), dict(a=('Bits', 8, False)), None, 'WIDTH_MISMATCH'),
            (dict(a=bits), dict(a=('Bits', 4, True)), None, 'WIDTH_MISMATCH'),
            (dict(a=I(1)), dict(a=('Bool',)), None, 'TYPE_MISMATCH'),
            (dict(a=I(1)), dict(a=('Int',)), dict(snapshotId='S'), 'CONTEXT_MISMATCH'),
            (dict(a=dict(I(1), domain='other')), dict(a=('Int',)), dict(domain='clk'), 'CONTEXT_MISMATCH'),
        ]
        for bindings, scope, context, code in cases:
            with self.subTest(code=code, scope=scope):
                result = evaluate_condition('a == a', bindings, scope=scope, context=context)
                self.assertEqual(codes(result), [code])
        result = evaluate_condition('a == a', dict(a=dict(I(1), snapshotId='S')),
                                    scope=dict(a=('Int',)), context=dict(snapshotId='S'))
        self.assertEqual(result['status'], 'value')

    def test_case_equality_on_non_bits_is_typecheck_error_in_unevaluated_branch(self):
        result = evaluate_condition('x && (1 === 1)', {'x': B(False)})
        self.assertEqual((result['status'], result['stage']), ('error', 'typecheck'))
        self.assertEqual(codes(result), ['TYPE_MISMATCH'])

    def test_case_equality_on_bits_still_evaluates(self):
        result = evaluate_condition('a === b', {'a': bits('10'), 'b': bits('10')})
        self.assertEqual(result['status'], 'value')

    def test_non_dict_binding_is_a_diagnostic_not_an_exception(self):
        result = evaluate_condition('a == 1', {'a': 1})
        self.assertEqual((result['status'], codes(result)), ('error', ['BAD_BINDING']))
        result = engine.evaluate_spec_expression('a == 1', {'a': 1})
        self.assertEqual((result['status'], codes(result)), ('error', ['BAD_BINDING']))

    def test_public_path_resolves_names_against_scope(self):
        result = evaluate_condition('a == 1', {}, scope={'b': ('Int',)})
        self.assertEqual((result['status'], result['stage']), ('error', 'scope'))
        self.assertEqual(codes(result), ['UNRESOLVED_SYMBOL'])
        result = engine.evaluate_spec_expression('a == 1', {'a': I(1)}, scope={'a': ('Int',)})
        self.assertEqual((result['status'], result['stage']), ('value', 'evaluate'))

    def test_scope_is_part_of_the_input_digest(self):
        with_scope = evaluate_condition('a == 1', {}, scope={'a': ('Int',)})
        without_scope = evaluate_condition('a == 1', {})
        self.assertNotEqual(with_scope['inputDigest'], without_scope['inputDigest'])


class ConditionOperationSemanticsTests(unittest.TestCase):
    def test_function_results_compare_with_uint_bindings(self):
        x = {'a': U(9), 'b': U(4), 'c': U(3), 'd': U(0)}
        self.assertTrue(evaluate_condition('ceil_div(a, b) == c', x)['value']['value'])
        self.assertTrue(evaluate_condition('clog2(a) == b', x)['value']['value'])
        self.assertFalse(evaluate_condition('wrap_inc(d, b) == c', x)['value']['value'])
        self.assertTrue(evaluate_condition('wrap_inc(c, b) == d', x)['value']['value'])

    def test_function_domain_errors_are_reported(self):
        x = {'a': U(9), 'b': U(0)}
        self.assertEqual(evaluate_condition('ceil_div(a, b) == a', x)['diagnostics'][-1]['code'], 'DOMAIN')
        self.assertEqual(evaluate_condition('clog2(b) == a', x)['diagnostics'][-1]['code'], 'DOMAIN')
        self.assertEqual(evaluate_condition('wrap_inc(a, b) == a', x)['diagnostics'][-1]['code'], 'DOMAIN')

    def test_missing_input_of_function_is_unknown(self):
        self.assertEqual(evaluate_condition('clog2(a) == b', {'b': U(3)})['status'], 'unknown')
        self.assertEqual(evaluate_condition('ceil_div(a, b) == c', {'a': U(9), 'c': U(3)})['status'], 'unknown')

    def test_min_and_max_require_matching_domains(self):
        x = {'a': dict(type='Int', value=1, domain='clk'), 'b': dict(type='Int', value=2, domain='clk2'),
             'c': dict(type='Int', value=1, domain='clk')}
        self.assertEqual(evaluate_condition('min(a, b) == c', x)['diagnostics'][-1]['code'], 'DOMAIN_MISMATCH')
        self.assertEqual(evaluate_condition('max(a, b) == c', x)['diagnostics'][-1]['code'], 'DOMAIN_MISMATCH')
        self.assertEqual(evaluate_condition('min(a, a) == c', x)['status'], 'value')

    def test_cycle_quantities_need_the_same_domain(self):
        x = {'a': Q(1, 'cycle', 'clk'), 'b': Q(1, 'cycle', 'clk2'), 'c': Q(1, 'cycle', 'clk')}
        self.assertEqual(evaluate_condition('a == b', x)['diagnostics'][-1]['code'], 'DOMAIN_MISMATCH')
        self.assertTrue(evaluate_condition('a == c', x)['value']['value'])

    def test_bitwise_not_is_not_executed_in_conditions(self):
        self.assertEqual(evaluate_condition('~a === a', {'a': bits('01')})['status'], 'unsupported')


if __name__ == '__main__':
    unittest.main()

class InvalidExpressionSourceTest(unittest.TestCase):
    def test_non_text_is_not_executed_or_parsed(self):
        for source in (None, 42, {"kind": "bool"}):
            result = engine.evaluate_spec_expression(source)
            self.assertEqual((result["status"], codes(result)), ("error", ["INVALID_SOURCE"]))
