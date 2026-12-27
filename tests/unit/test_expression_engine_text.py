"""Text-path tests for docs/90 §8.4 arithmetic and allow-listed functions (issue #284)."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from expr_eval import evaluate_condition as run
from spec_expression import parse_condition


def num(result):
    return result['value']['value']


def cyc(value, domain):
    return dict(type='Int', value=value, domain=domain)


class Arithmetic(unittest.TestCase):
    def test_basic_and_precedence(self):
        for text, want in (('2 + 3 * 4', 14), ('(2 + 3) * 4', 20), ('10 - 3 - 2', 5), ('-2 * -3', 6),
                           ('7 / 2', 3), ('7 % 4', 3), ('7 / -2', -3), ('7 % -2', 1),
                           ('-7 / -3', 2), ('-7 % -3', -1)):
            r = run(text)
            self.assertEqual((r['status'], num(r)), ('value', want), text)

    def test_arbitrary_precision(self):
        r = run('99999999999999999999 * 99999999999999999999')
        self.assertEqual(num(r), 99999999999999999999 ** 2)

    def test_division_by_zero_is_error(self):
        for text in ('1 / 0', '1 % 0', '1 / (2 - 2)'):
            r = run(text)
            self.assertEqual((r['status'], r['diagnostics'][-1]['code']), ('error', 'DIV_ZERO'), text)

    def test_bits_arithmetic_unsupported(self):
        for text in ("8'hff * 8'h02", "8'hff - 8'h01", "8'hff / 8'h01"):
            self.assertEqual(run(text)['status'], 'unsupported', text)

    def test_mixed_types_error_and_unobserved_unknown(self):
        self.assertEqual(run('1 + t', dict(t=dict(type='Bool', value=True)))['status'], 'error')
        r = run('a + 1 == 2')
        self.assertEqual((r['status'], r['diagnostics'][0]['code']), ('unknown', 'UNOBSERVED'))
        self.assertEqual(num(run('a + 1 == 2', dict(a=dict(type='Int', value=1)))) , True)

    def test_error_not_hidden_by_short_circuit(self):
        self.assertEqual(run('true_ || 1 / 0 == 1', dict(true_=dict(type='Bool', value=True)))['status'], 'error')

    def test_malformed_is_not_a_value(self):
        for text in ('1 +', '* 2', '1 + * 2', 'min(1,', 'min(1 2)'):
            self.assertEqual(run(text)['status'], 'unsupported', text)

    def test_unary_minus_is_a_value(self):
        self.assertEqual(num(run('- 7')), -7)


class Functions(unittest.TestCase):
    def test_values(self):
        for text, want in (('min(3, 1, 2)', 1), ('max(3, 1, 2)', 3), ('min(4)', 4), ('clog2(1)', 0),
                           ('clog2(8)', 3), ('clog2(9)', 4), ('ceil_div(7, 2)', 4), ('ceil_div(0, 3)', 0),
                           ('wrap_inc(0, 8)', 1), ('wrap_inc(7, 8)', 0), ('min(1 + 1, 5) * 2', 4)):
            r = run(text)
            self.assertEqual((r['status'], num(r)), ('value', want), text)

    def test_domain_errors(self):
        for text in ('clog2(0)', 'clog2(-1)', 'wrap_inc(8, 8)', 'wrap_inc(-1, 8)', 'wrap_inc(0, 0)',
                     'ceil_div(1, 0)', 'ceil_div(-1, 2)', 'min()', 'clog2(1, 2)'):
            self.assertEqual(run(text)['status'], 'error', text)

    def test_disallowed_function_unsupported(self):
        self.assertEqual(run('system(1)')['status'], 'unsupported')

    def test_unobserved_argument_is_unknown(self):
        self.assertEqual(run('clog2(n)')['status'], 'unknown')

    def test_is_known(self):
        self.assertEqual(num(run('is_known(x)', dict(x=dict(type='Bits', width=2, signed=False, bits='1x')))), False)
        self.assertEqual(num(run('is_known(x)', dict(x=dict(type='Bits', width=2, signed=False, bits='10')))), True)

    def test_uint_vs_int_comparison_is_type_mismatch(self):
        self.assertEqual(run('clog2(8) == 3')['status'], 'error')

    def test_call_refs_are_collected(self):
        tree = parse_condition('min(a, b + 1) == c')
        self.assertEqual(tree['kind'], 'eq')


class Domains(unittest.TestCase):
    def test_cycle_domain(self):
        self.assertEqual(run('a + b', dict(a=cyc(1, 'x'), b=cyc(1, 'y')))['status'], 'error')
        self.assertEqual(run('a + 1', dict(a=cyc(1, 'x')))['status'], 'error')
        r = run('a + b', dict(a=cyc(1, 'x'), b=cyc(2, 'x')))
        self.assertEqual((r['status'], num(r), r['value']['domain']), ('value', 3, 'x'))
        self.assertEqual(run('a < b', dict(a=cyc(1, 'x'), b=cyc(2, 'y')))['status'], 'error')


if __name__ == '__main__':
    unittest.main()
