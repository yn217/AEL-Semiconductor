from pathlib import Path
import copy
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from rule_program import check_rule_program, check_rule_program_json
from spec_expression import parse_condition


def binding(kind, width=None, phase='sampled', offset=0):
    type_ref = dict(kind=kind) if width is None else dict(kind=kind, width=width)
    return dict(symbolRef='sym', phase=phase, cycleOffset=offset, typeRef=type_ref)


BASE = dict(version='rule-1', ruleId='R1', profileId='P', componentRef='fifo', domainRef='clk',
            kind='forbid_event', condition='rst && full && wr_req', assertion='!wr_accept',
            bindings=dict(rst=binding('Bool'), full=binding('Bool', phase='pre_sample'),
                          wr_req=binding('Bool'), wr_accept=binding('Bool'),
                          occ=binding('UInt'), data=binding('Bits', 8), bit=binding('Bits', 1)))


def program(**changes):
    p = copy.deepcopy(BASE)
    p.update(changes)
    return p


def codes(result):
    return [d['code'] for d in result['diagnostics']]


class BindingBoundaryTest(unittest.TestCase):
    def test_invalid_alias_symbol_and_offset(self):
        p = program()
        p['bindings'][4] = binding('Bool')
        p['bindings']['rst']['symbolRef'] = ''
        self.assertIn('invalid_alias', codes(check_rule_program(p)))
        self.assertIn('invalid_binding', codes(check_rule_program(p)))
        p = program()
        p['bindings']['rst']['cycleOffset'] = 0.0
        self.assertIn('unsupported_cycle_offset', codes(check_rule_program(p)))

    def test_oversized_bits_are_rejected(self):
        p = program()
        p['bindings']['data']['typeRef']['width'] = 4097
        self.assertIn('invalid_type_ref', codes(check_rule_program(p)))


class ParseDiagnosticsTest(unittest.TestCase):
    def test_unknown_token_unsupported_operator_syntax_error_are_distinct(self):
        self.assertEqual(parse_condition('a # b')['code'], 'unknown_token')
        self.assertEqual(parse_condition('空')['code'], 'unknown_token')
        for text, op in (('a + b', '+'), ('a = 1', '='), ('a << 1', '<<'), ('a ? b : c', '?'), ('~&a', '~&')):
            with self.subTest(text=text):
                result = parse_condition(text, arithmetic=False)
                self.assertEqual(result['code'], 'unsupported_operator')
                self.assertIn(op, result['reason'])
        for text in ('', 'a &&', '(a', 'a b'):
            with self.subTest(text=text):
                self.assertEqual(parse_condition(text)['code'], 'syntax_error')

    def test_other_codes_and_span(self):
        self.assertEqual(parse_condition("1'bF")['code'], 'invalid_literal')
        self.assertEqual(parse_condition('a' * 5000)['code'], 'limit_exceeded')
        self.assertEqual(parse_condition('!' * 40 + 'a')['code'], 'limit_exceeded')
        result = parse_condition('ab + c', arithmetic=False)
        self.assertEqual((result['diagnosticSpan']['startByte'], result['diagnosticSpan']['endByte']), (3, 4))

    def test_valid_expression_has_no_diagnostic(self):
        self.assertNotIn('code', parse_condition('a && b'))


class RuleProgramTest(unittest.TestCase):
    def test_normal_program_accepted(self):
        self.assertEqual(check_rule_program(BASE), dict(status='ok', stage='capability', diagnostics=[]))
        for cond, assertion in (('occ == 0', 'data === data'), ('true_ok && 1 == 1'.replace('true_ok', 'rst'), 'occ >= 0 && occ <= 8'),
                                ('bit == 1\'b1', '~data == data')):
            with self.subTest(cond=cond):
                self.assertEqual(check_rule_program(program(condition=cond, assertion=assertion))['status'], 'ok')

    def test_parse_stage_distinguishes_three_causes(self):
        self.assertEqual(codes(check_rule_program(program(condition='rst # full'))), ['unknown_token'])
        self.assertEqual(codes(check_rule_program(program(assertion='occ * 2 == 0'))), ['unsupported_operator'])
        self.assertEqual(codes(check_rule_program(program(condition='rst &&'))), ['syntax_error'])

    def test_type_mismatches(self):
        for cond in ('rst && occ', 'bit && rst', 'data == bit', 'occ == data', 'rst == occ',
                     'rst < full', '!occ', '~rst', "data === occ", 'data == 1', 'rst + occ == occ',
                     'data < data', 'bit >= bit'):
            with self.subTest(cond=cond):
                result = check_rule_program(program(condition=cond))
                self.assertEqual(result['stage'], 'typecheck')
                self.assertEqual(codes(result)[0], 'type_mismatch')
        result = check_rule_program(program(assertion='occ'))
        self.assertEqual(codes(result), ['type_mismatch'])
        self.assertEqual(result['diagnostics'][0]['field'], 'assertion')

    def test_typecheck_runs_even_when_condition_is_constant_false(self):
        result = check_rule_program(program(condition='rst && !rst', assertion='occ && rst'))
        self.assertEqual(codes(result), ['type_mismatch'])

    def test_bind_errors(self):
        self.assertEqual(codes(check_rule_program(program(condition='rst && ghost'))), ['unresolved_alias'])
        bad = program()
        bad['bindings']['bad-alias'] = binding('Bool')
        bad['bindings']['空'] = binding('Bool')
        self.assertEqual(codes(check_rule_program(bad)), ['invalid_alias', 'invalid_alias'])
        bad = program()
        bad['bindings']['rst'] = binding('Bool', phase='whenever')
        self.assertEqual(codes(check_rule_program(bad)), ['invalid_phase'])
        bad['bindings']['rst'] = binding('Bits', 0)
        self.assertEqual(codes(check_rule_program(bad)), ['invalid_type_ref'])
        bad['bindings']['rst'] = dict(phase='sampled')
        self.assertEqual(codes(check_rule_program(bad)), ['invalid_binding'])

    def test_capability_rejects_other_edge(self):
        bad = program()
        bad['bindings']['full'] = binding('Bool', offset=-1)
        result = check_rule_program(bad)
        self.assertEqual((result['stage'], codes(result)), ('capability', ['unsupported_cycle_offset']))

    def test_wrapper_errors(self):
        self.assertEqual(codes(check_rule_program([])), ['invalid_wrapper'])
        missing = program()
        del missing['domainRef']
        self.assertEqual(codes(check_rule_program(missing)), ['missing_field'])
        self.assertEqual(codes(check_rule_program(program(kind='cover'))), ['unsupported_kind'])
        self.assertEqual(codes(check_rule_program(program(version='rule-2'))), ['unsupported_version'])
        self.assertEqual(codes(check_rule_program(program(condition=['x']))), ['invalid_wrapper'])

    def test_bits_signedness_is_part_of_the_type(self):
        p = program()
        p['bindings']['sdata'] = dict(symbolRef='s', phase='sampled', cycleOffset=0,
                                      typeRef=dict(kind='Bits', width=8, signedness='signed'))
        p['condition'] = "sdata == 8'sh0"
        self.assertEqual(check_rule_program(p)['status'], 'ok')
        for cond in ('sdata == data', "sdata == 8'h0", "data == 8'sh0", 'sdata == 8'):
            with self.subTest(cond=cond):
                p2 = copy.deepcopy(p)
                p2['condition'] = cond
                self.assertEqual(codes(check_rule_program(p2)), ['type_mismatch'])

    def test_literal_budget_is_enforced(self):
        self.assertEqual(check_rule_program(program(assertion="4096'd0 == 4096'd0"))['status'], 'ok')
        self.assertEqual(codes(check_rule_program(program(assertion="4097'd0 == 4097'd0"))), ['limit', 'limit'])
        self.assertEqual(codes(check_rule_program(program(assertion='occ == ' + '1' * 1025))), ['limit'])

    def test_wrapper_id_fields_must_be_non_empty_text(self):
        self.assertEqual(codes(check_rule_program(program(ruleId=''))), ['invalid_wrapper'])
        self.assertEqual(codes(check_rule_program(program(domainRef=3))), ['invalid_wrapper'])

    def test_parse_error_precedes_bind_errors(self):
        result = check_rule_program(program(condition='ghost #'))
        self.assertEqual((result['stage'], codes(result)), ('parse', ['unknown_token']))

    def test_contract_forms_accepted(self):
        for cond, assertion in (('true', 'occ == occ + 1 - 0'), ('rst && true', 'false'),
                                ("data === 8'hff", '~data === data')):
            with self.subTest(cond=cond, assertion=assertion):
                self.assertEqual(check_rule_program(program(condition=cond, assertion=assertion))['status'], 'ok')

    def test_unsupported_forms_are_reported_not_raised(self):
        for expr in ('prev(occ) == occ', 'wrap_inc(data, occ) == data', 'occ == -1', '-occ == occ',
                     'data & bit == bit', 'occ / 2 == 0'):
            with self.subTest(expr=expr):
                result = check_rule_program(program(assertion=expr))
                self.assertEqual((result['status'], result['stage'], codes(result)),
                                 ('rejected', 'parse', ['unsupported_operator']))

    def test_duplicate_key_is_rejected_from_json(self):
        text = '{"version": "rule-1", "bindings": {"rst": %s, "rst": %s}}' % (
            json.dumps(binding('Bool')), json.dumps(binding('Bool')))
        self.assertEqual(codes(check_rule_program_json(text)), ['duplicate_key'])
        self.assertEqual(check_rule_program_json(json.dumps(BASE))['status'], 'ok')

    def test_deep_json_nesting_is_reported_not_raised(self):
        self.assertEqual(codes(check_rule_program_json('[' * 100000)), ['limit'])


if __name__ == '__main__':
    unittest.main()
