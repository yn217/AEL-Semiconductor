"""Acceptance tests for docs/90 (SYS-90-01..04, EXPR-D01..D09), issue #286.

Expected values are written from the spec text (docs/90 §8.4/§8.6), not copied from
evaluator output. Unimplemented behaviour fails; nothing is skipped or xfail'ed.
"""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import expr_eval
from expr_eval import evaluate_condition as run

CASES = json.loads((ROOT / 'tests/contracts/analysis-engine-cases.json').read_text(encoding='utf8'))


def bits(text, signed=False):
    return dict(type='Bits', width=len(text), signed=signed, bits=text)


def boolean(v):
    return dict(type='Bool', value=v)


def codes(result):
    return [d['code'] for d in result['diagnostics']]


def val(result):
    if result['status'] != 'value':
        return None
    v = result['value']
    return v['value'] if v['type'] in ('Bool', 'Int', 'UInt') else v


class OracleSensitivity(unittest.TestCase):
    def test_known_faults_fail_the_specification_assertions(self):
        # Deliberately substitute incorrect results at the public entry point.
        cases = [
            (ExprD01, 'test_int_255_plus_1_is_256', dict(status='value', value=dict(type='Int', value=0))),
            (ExprD02, 'test_division_truncates_toward_zero', dict(status='value', value=dict(type='Int', value=-3))),
            (ExprD03, 'test_logical_equality_with_xz_is_unknown', dict(status='value', value=boolean(True))),
        ]
        for cls, method, wrong in cases:
            with self.subTest(method=method), patch.object(sys.modules[__name__], 'run', return_value=wrong):
                with self.assertRaises(AssertionError):
                    getattr(cls(method), method)()


class ExprD01(unittest.TestCase):
    def test_int_255_plus_1_is_256(self):
        r = run('255 + 1')
        self.assertEqual((r['status'], val(r)), ('value', 256))

    def test_bits_arithmetic_is_unsupported_not_wrapped(self):
        self.assertEqual(run("8'hff + 8'h01")['status'], 'unsupported')


class ExprD02(unittest.TestCase):
    def test_division_truncates_toward_zero(self):
        r = run('-7 / 3')
        self.assertEqual((r['status'], val(r)), ('value', -2))

    def test_remainder_takes_dividend_sign(self):
        r = run('-7 % 3')
        self.assertEqual((r['status'], val(r)), ('value', -1))

    def test_bits_division_and_remainder_are_unsupported_not_truncated(self):
        for text in ("8'h07 / 8'h02", "8'h07 % 8'h02"):
            r = run(text)
            self.assertEqual((r['status'], codes(r)[-1]), ('unsupported', 'BITS_ARITHMETIC'), text)
            self.assertNotIn('value', r, text)

    def test_positive_dividend_with_negative_divisor(self):
        self.assertEqual(val(run('7 / -3')), -2)
        self.assertEqual(val(run('7 % -3')), 1)

    def test_negative_dividend_by_zero_is_error(self):
        for text in ('-7 / 0', '-7 % 0'):
            r = run(text)
            self.assertEqual(r['status'], 'error', text)
            self.assertNotIn('value', r, text)


class ExprD03(unittest.TestCase):
    def test_case_equality_self_compare_is_true(self):
        r = run("4'b10xz === 4'b10xz")
        self.assertEqual((r['status'], val(r)), ('value', True))

    def test_logical_equality_with_xz_is_unknown(self):
        self.assertEqual(run("4'b10xz == 4'b10xz")['status'], 'unknown')

    def test_case_equality_distinguishes_x_from_z(self):
        r = run("4'b10xz === 4'b10zx")
        self.assertEqual((r['status'], val(r)), ('value', False))


class ExprD04(unittest.TestCase):
    def test_bits_not_implicitly_truthy(self):
        for text in ('x && y', '!x'):
            r = run(text, dict(x=bits('1'), y=boolean(True)))
            self.assertEqual(r['status'], 'error', text)

    def test_bool_operands_are_accepted(self):
        r = run('x && y', dict(x=boolean(True), y=boolean(False)))
        self.assertEqual((r['status'], val(r)), ('value', False))

    def test_bool_equals_bits_rejected(self):
        self.assertEqual(run("x == 1'b1", dict(x=boolean(True)))['status'], 'error')


class ExprD05(unittest.TestCase):
    def test_unobserved_ref_differs_from_x_value(self):
        unobserved = run("x == 4'hf")
        four_state = run("x == 4'hf", dict(x=bits('11xz')))
        self.assertEqual((unobserved['status'], codes(unobserved)), ('unknown', ['UNOBSERVED']))
        self.assertEqual((four_state['status'], codes(four_state)), ('unknown', ['FOUR_STATE']))

    def test_known_value_is_decided(self):
        r = run("x == 4'hf", dict(x=bits('1111')))
        self.assertEqual((r['status'], val(r)), ('value', True))


class ExprD06(unittest.TestCase):
    def test_clog2_zero_is_error(self):
        self.assertEqual(run('clog2(0)')['status'], 'error')

    def test_clog2_valid(self):
        r = run('clog2(5)')
        self.assertEqual((r['status'], val(r)), ('value', 3))

    def test_division_by_zero_is_error(self):
        self.assertEqual(run('5 / 0')['status'], 'error')

    def test_wrap_inc_out_of_range_is_error(self):
        self.assertEqual(run('wrap_inc(8, 8)')['status'], 'error')

    def test_wrap_inc_in_range_wraps(self):
        r = run('wrap_inc(7, 8)')
        self.assertEqual((r['status'], val(r)), ('value', 0))


class ExprD07(unittest.TestCase):
    @staticmethod
    def cyc(domain):
        return dict(type='Int', value=1, domain=domain)

    def test_cross_domain_cycle_addition_rejected(self):
        r = run('a + b', dict(a=self.cyc('clk_a'), b=self.cyc('clk_b')))
        self.assertEqual(r['status'], 'error')

    def test_same_domain_cycle_addition_accepted(self):
        r = run('a + b', dict(a=self.cyc('clk_a'), b=self.cyc('clk_a')))
        self.assertEqual((r['status'], val(r)), ('value', 2))

    def test_cross_domain_through_min_max_rejected(self):
        r = run('max(a, a) + max(b, b)', dict(a=self.cyc('clk_a'), b=self.cyc('clk_b')))
        self.assertEqual((r['status'], codes(r)[-1]), ('error', 'DOMAIN_MISMATCH'))

    def test_cross_domain_inside_min_rejected(self):
        r = run('min(a, b)', dict(a=self.cyc('clk_a'), b=self.cyc('clk_b')))
        self.assertEqual((r['status'], codes(r)[-1]), ('error', 'DOMAIN_MISMATCH'))

    def test_cross_domain_through_min_max_comparison_rejected(self):
        r = run('max(a, a) == max(b, b)', dict(a=self.cyc('clk_a'), b=self.cyc('clk_b')))
        self.assertEqual((r['status'], codes(r)[-1]), ('error', 'DOMAIN_MISMATCH'))

    def test_same_domain_through_min_max_accepted_and_keeps_domain(self):
        bindings = dict(a=self.cyc('clk_a'), b=self.cyc('clk_a'))
        r = run('max(a, a) + max(b, b)', bindings)
        self.assertEqual((r['status'], val(r)), ('value', 2))
        self.assertEqual(r['value']['domain'], 'clk_a')

    def test_cross_domain_through_ceil_div_rejected(self):
        r = run('ceil_div(a, a) + ceil_div(b, b)', dict(a=self.cyc('clk_a'), b=self.cyc('clk_b')))
        self.assertEqual((r['status'], codes(r)[-1]), ('error', 'DOMAIN_MISMATCH'))

    def test_cross_domain_through_wrap_inc_rejected(self):
        r = run('wrap_inc(a, 8) == wrap_inc(b, 8)', dict(a=self.cyc('clk_a'), b=self.cyc('clk_b')))
        self.assertEqual((r['status'], codes(r)[-1]), ('error', 'DOMAIN_MISMATCH'))

    def test_cross_domain_arguments_of_ceil_div_rejected(self):
        r = run('ceil_div(a, b)', dict(a=self.cyc('clk_a'), b=self.cyc('clk_b')))
        self.assertEqual((r['status'], codes(r)[-1]), ('error', 'DOMAIN_MISMATCH'))

    def test_same_domain_through_ceil_div_accepted_and_keeps_domain(self):
        bindings = dict(a=self.cyc('clk_a'), b=self.cyc('clk_a'))
        r = run('ceil_div(a, a) + ceil_div(b, b)', bindings)
        self.assertEqual((r['status'], val(r)), ('value', 2))
        self.assertEqual(r['value']['domain'], 'clk_a')

    def test_function_result_keeps_domain_for_later_comparison(self):
        bindings = dict(a=self.cyc('clk_a'), b=self.cyc('clk_b'))
        r = run('clog2(a) == clog2(b)', bindings)
        self.assertEqual((r['status'], codes(r)[-1]), ('error', 'DOMAIN_MISMATCH'))


class ExprD08(unittest.TestCase):
    def test_disallowed_function_rejected(self):
        self.assertIn(run('system(1)')['status'], ('error', 'unsupported'))

    def test_allowed_function_is_evaluated(self):
        r = run('min(1, 2) == 1')
        self.assertEqual((r['status'], val(r)), ('value', True))

    def test_huge_ast_hits_limit(self):
        text = ' && '.join(['x'] * expr_eval.MAX_NODES)
        self.assertEqual(run(text, dict(x=boolean(True)))['status'], 'limit')

    def test_deep_nesting_hits_limit(self):
        text = '(' * 200 + 'x' + ')' * 200
        self.assertEqual(run(text, dict(x=boolean(True)))['status'], 'limit')

    def test_small_ast_is_not_limited(self):
        self.assertEqual(run('x && x', dict(x=boolean(True)))['status'], 'value')


class ExprD09(unittest.TestCase):
    def test_conflicting_simultaneous_writes_not_auto_resolved(self):
        r = expr_eval.resolve_updates([dict(target='q', value=1), dict(target='q', value=2)])
        self.assertIn(r['status'], ('error', 'unknown'))
        self.assertNotIn('value', r)

    def test_conflict_hidden_among_other_writes_is_still_rejected(self):
        r = expr_eval.resolve_updates([dict(target='p', value=1), dict(target='q', value=2), dict(target='q', value=3)])
        self.assertEqual(r['status'], 'error')
        self.assertNotIn('value', r)

    def test_non_conflicting_writes_apply_from_same_pre_state(self):
        r = expr_eval.resolve_updates([dict(target='p', value=1), dict(target='q', value=2)])
        self.assertEqual((r['status'], r['value']), ('value', dict(p=1, q=2)))

    def test_no_writes_yields_empty_post_state(self):
        self.assertEqual(expr_eval.resolve_updates([])['value'], {})


class Sys9001(unittest.TestCase):
    def test_8bit_unsigned_255_plus_1_8bit_vs_extended(self):
        self.assertEqual(val(run('255 + 1')), 256)
        r = run("8'hff + 8'h01")
        self.assertEqual((r['status'], codes(r)[-1]), ('unsupported', 'BITS_ARITHMETIC'))
        self.assertNotIn('value', r)

    def test_x_comparison(self):
        self.assertEqual(run("x == 4'h0", dict(x=bits('00x0')))['status'], 'unknown')
        self.assertIs(val(run("x == 4'h0", dict(x=bits('0000')))), True)

    def test_signed_comparison(self):
        self.assertIs(val(run('x < y', dict(x=bits('1111', True), y=bits('0001', True)))), True)
        self.assertIs(val(run('x < y', dict(x=bits('1111'), y=bits('0001')))), False)

    def test_ordered_comparison_with_x_is_unknown(self):
        r = run('x < y', dict(x=bits('1x'), y=bits('01')))
        self.assertEqual((r['status'], codes(r)), ('unknown', ['FOUR_STATE']))

    def test_signed_and_unsigned_mixed_comparison_rejected(self):
        r = run('x < y', dict(x=bits('1111', True), y=bits('0001')))
        self.assertEqual(r['status'], 'error')

    def test_unknown_or_mismatched_width_rejected(self):
        self.assertEqual(run("x == 8'hff", dict(x=bits('1111')))['status'], 'error')
        bad = dict(type='Bits', width=None, signed=False, bits='11')
        self.assertEqual(run('x == y', dict(x=bad, y=bits('11')))['status'], 'error')


class Sys9002(unittest.TestCase):
    @staticmethod
    def tagged(snapshot, profile):
        return dict(bits('1'), snapshotId=snapshot, profileId=profile)

    def test_mixed_snapshot_or_profile_rejected(self):
        self.assertTrue(hasattr(expr_eval, 'evaluate_in_context'), 'no EvalContext API')
        ctx = dict(snapshotId='s1', profileId='p1')
        for other in (('s2', 'p1'), ('s1', 'p2')):
            r = expr_eval.evaluate_in_context('x == y', ctx, dict(x=self.tagged(*other), y=self.tagged('s1', 'p1')))
            self.assertEqual(r['status'], 'error', other)

    def test_same_snapshot_and_profile_accepted(self):
        self.assertTrue(hasattr(expr_eval, 'evaluate_in_context'), 'no EvalContext API')
        r = expr_eval.evaluate_in_context('x == y', dict(snapshotId='s1', profileId='p1'),
                                          dict(x=self.tagged('s1', 'p1'), y=self.tagged('s1', 'p1')))
        self.assertEqual(r['status'], 'value')

    def test_product_condition_path_rejects_mixed_snapshot(self):
        ctx = dict(snapshotId='s1', profileId='p1')
        r = run('x == y', dict(x=self.tagged('s2', 'p1'), y=self.tagged('s1', 'p1')), context=ctx)
        self.assertEqual((r['status'], codes(r)), ('error', ['CONTEXT_MISMATCH']))

    def test_product_condition_path_accepts_matching_context(self):
        ctx = dict(snapshotId='s1', profileId='p1')
        r = run('x == y', dict(x=self.tagged('s1', 'p1'), y=self.tagged('s1', 'p1')), context=ctx)
        self.assertEqual((r['status'], val(r)), ('value', True))

    def test_mixed_snapshot_without_context_rejected(self):
        for other in (('s2', 'p1'), ('s1', 'p2')):
            r = run('x == y', dict(x=self.tagged(*other), y=self.tagged('s1', 'p1')))
            self.assertEqual((r['status'], codes(r)), ('error', ['CONTEXT_MISMATCH']), other)

    def test_same_snapshot_without_context_accepted(self):
        r = run('x == y', dict(x=self.tagged('s1', 'p1'), y=self.tagged('s1', 'p1')))
        self.assertEqual((r['status'], val(r)), ('value', True))

    def test_mixed_snapshot_inside_function_argument_rejected(self):
        ctx = dict(snapshotId='s1', profileId='p1')
        r = run('min(x, y) == 0', dict(x=dict(type='Int', value=1, snapshotId='s2'),
                                       y=dict(type='Int', value=0, snapshotId='s1')), context=ctx)
        self.assertEqual(r['status'], 'error')


class Sys9003(unittest.TestCase):
    def test_failure_and_unsupported_are_explicit_and_not_value(self):
        for text, status in (("8'hff + 8'h01", 'unsupported'), ('a ? b : c', 'unsupported'), ('5 / 0', 'error')):
            r = run(text)
            self.assertEqual(r['status'], status, text)
            self.assertNotIn('value', r, text)

    def test_input_bindings_are_not_mutated(self):
        b = dict(x=bits('11xz'))
        before = json.dumps(b, sort_keys=True)
        run("x == 4'hf", b)
        run('x +', b)
        self.assertEqual(json.dumps(b, sort_keys=True), before)

    def test_cancellation_is_reported_distinctly(self):
        r = run('1 + 2', cancelled=lambda: True)
        self.assertEqual((r['status'], codes(r)), ('cancelled', ['CANCELLED']))
        self.assertNotIn('value', r)

    def test_no_cancellation_request_evaluates_normally(self):
        r = run('1 + 2', cancelled=lambda: False)
        self.assertEqual((r['status'], val(r)), ('value', 3))

    def test_context_mismatch_leaves_bindings_unchanged(self):
        b = dict(x=dict(bits('1'), snapshotId='s2', profileId='p1'), y=dict(bits('1'), snapshotId='s1', profileId='p1'))
        before = json.dumps(b, sort_keys=True)
        r = expr_eval.evaluate_in_context('x == y', dict(snapshotId='s1', profileId='p1'), b)
        self.assertEqual(r['status'], 'error')
        self.assertEqual(json.dumps(b, sort_keys=True), before)

    def test_non_typed_binding_is_explicit_error_not_exception(self):
        ctx = dict(snapshotId='s1', profileId='p1')
        r = expr_eval.evaluate_in_context('x', ctx, {'x': 1})
        self.assertEqual((r['status'], codes(r)), ('error', ['BAD_BINDING']))

    def test_cancelled_evaluation_leaves_bindings_unchanged(self):
        b = dict(x=bits('11xz'))
        before = json.dumps(b, sort_keys=True)
        r = run("x == 4'hf", b, cancelled=lambda: True)
        self.assertEqual(r['status'], 'cancelled')
        self.assertEqual(json.dumps(b, sort_keys=True), before)

    def test_error_result_leaves_bindings_unchanged(self):
        b = dict(x=bits('1'), y=bits('11'))
        before = json.dumps(b, sort_keys=True)
        r = run('x == y', b)
        self.assertEqual(r['status'], 'error')
        self.assertEqual(json.dumps(b, sort_keys=True), before)

    def test_successful_evaluation_has_no_failure_diagnostic(self):
        r = run('x == y', dict(x=bits('1'), y=bits('1')))
        self.assertEqual((r['status'], r['diagnostics']), ('value', []))


class Sys9004(unittest.TestCase):
    def test_oracle_cases_are_fixed_data_covering_core_ids(self):
        ids = {c['id'] for c in CASES['expression']}
        for want in ('EXPR-D01-A', 'EXPR-D02-A', 'EXPR-D03-A', 'EXPR-D06-A'):
            self.assertIn(want, ids)

    def test_every_oracle_case_runs_and_matches(self):
        failures = []
        for case in CASES['expression']:
            r = run(case['expr'])
            if expr_eval.oracle_verdict(case, r) != 'pass':
                failures.append((case['id'], r['status'], case['expected']))
        self.assertEqual(failures, [])

    def test_oracle_mismatch_value_is_fail(self):
        case = dict(id='X', expected=dict(status='value', value=3))
        r = run('1 + 1')
        self.assertEqual(expr_eval.oracle_verdict(case, r), 'fail')

    def test_oracle_status_mismatch_is_fail(self):
        case = dict(id='X', expected=dict(status='error'))
        self.assertEqual(expr_eval.oracle_verdict(case, run('1 + 1')), 'fail')

    def test_oracle_match_is_pass_only_with_digest(self):
        case = dict(id='X', expected=dict(status='value', value=2))
        r = run('1 + 1')
        self.assertEqual(expr_eval.oracle_verdict(case, r), 'pass')
        self.assertEqual(expr_eval.oracle_verdict(case, dict(r, inputDigest='')), 'not_run')

    def test_result_carries_input_digest_for_evidence(self):
        first = run("x == 4'hf", dict(x=bits('1111')))['inputDigest']
        self.assertEqual(len(first), 64)
        self.assertEqual(first, run("x == 4'hf", dict(x=bits('1111')))['inputDigest'])
        self.assertNotEqual(first, run("x == 4'hf", dict(x=bits('0000')))['inputDigest'])

    def test_input_digest_changes_with_expression_text_and_context(self):
        bindings = dict(x=bits('1111'))
        base = expr_eval.evaluate_condition("x == 4'hf", bindings, context=dict(snapshotId='s1'))['inputDigest']
        other_text = expr_eval.evaluate_condition("x != 4'h0", bindings, context=dict(snapshotId='s1'))['inputDigest']
        other_ctx = expr_eval.evaluate_condition("x == 4'hf", bindings, context=dict(snapshotId='s2'))['inputDigest']
        self.assertNotEqual(base, other_text)
        self.assertNotEqual(base, other_ctx)

    def test_unexecuted_contract_is_not_a_pass(self):
        self.assertEqual(expr_eval.oracle_verdict(CASES['expression'][0], None), 'not_run')


if __name__ == '__main__':
    unittest.main()
