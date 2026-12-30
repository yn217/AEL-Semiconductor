from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from rule_dsl import check_rule, parse_expression, resolve_rule


def prog(condition, assertion, **extra):
    b = lambda t, p='sampled': dict(symbolRef='x', phase=p, cycleOffset=0, typeRef=t)
    base = dict(version='rule-1', ruleId='R', profileId='P', componentRef='C', domainRef='D', kind='forbid_event',
                condition=condition, assertion=assertion,
                bindings=dict(rst=b('Bool'), full=b('Bool', 'pre_sample'), wr_req=b('Bool'), wr_accept=b('Bool'),
                              post_occ=b('UInt', 'post_update'), pre_occ=b('UInt', 'pre_sample'),
                              depth=b('UInt'), post_data=b('Bits<8>'), pre_data=b('Bits<8>', 'pre_sample'),
                              wide=b('Bits<16>')))
    base.update(extra)
    return base


def codes(p):
    return [d['code'] for d in check_rule(p)['diagnostics']]


class RuleDslTest(unittest.TestCase):
    def test_symbol_catalog_resolution(self):
        p = prog('rst', 'true')
        p['bindings'] = {'rst': dict(symbolRef='RST', typeRef='Bool', phase='sampled', cycleOffset=0)}
        symbol = dict(typeRef='Bool', profileId='P', componentRef='C', domainRef='D', phases=['sampled'])
        self.assertEqual(resolve_rule(p, {'RST': symbol})['status'], 'resolved')
        self.assertEqual(resolve_rule(p, {})['diagnostics'][0]['code'], 'unresolved_symbol')
        bad = resolve_rule(p, {'RST': dict(symbol, typeRef='UInt', domainRef='other', phases=[])})
        self.assertEqual({d['code'] for d in bad['diagnostics']},
                         {'symbol_scope_mismatch', 'symbol_type_mismatch', 'symbol_phase_unavailable'})

    def test_fifo_candidates_accepted(self):
        for c, a in [('rst && full && wr_req', '!wr_accept'),
                     ('true', 'post_occ >= 0 && post_occ <= depth'),
                     ('rst', 'post_data === pre_data'),
                     ('rst', 'post_occ == pre_occ + 1 - 0')]:
            self.assertEqual(check_rule(prog(c, a)), dict(status='accepted', diagnostics=[]), (c, a))

    def test_unknown_token(self):
        self.assertEqual(codes(prog('rst @ full', 'true')), ['unknown_token'])

    def test_unsupported_operators(self):
        for op in ('rst & full', 'post_occ * 2 == 0', 'rst ? full : rst', 'post_occ << 1 == 0'):
            self.assertEqual(codes(prog(op, 'true')), ['unsupported_operator'], op)

    def test_type_mismatch(self):
        for expr in ('rst == post_occ', 'post_occ && rst', '!post_occ', 'post_data === wide',
                     'rst === full', 'rst + 1 == 1', 'post_occ', '~rst', 'post_occ === post_occ'):
            self.assertEqual(codes(prog('true', expr)), ['type_mismatch'], expr)

    def test_binding_and_wrapper_errors(self):
        self.assertEqual(codes(prog('nope', 'true')), ['unbound_alias'])
        self.assertEqual(codes(prog('true', 'true', version='rule-2')), ['unsupported_version'])
        self.assertEqual(codes(prog('true', 'true', kind='free')), ['unsupported_kind'])
        p = prog('true', 'true')
        p['bindings']['rst']['cycleOffset'] = -1
        self.assertIn('unsupported_cycle_offset', codes(p))
        p = prog('true', 'true')
        p['bindings']['rst']['phase'] = 'later'
        self.assertIn('bad_phase', codes(p))

    def test_syntax_and_limits(self):
        self.assertEqual(codes(prog('(rst', 'true')), ['syntax'])
        self.assertEqual(codes(prog('rst &&', 'true')), ['syntax'])
        self.assertEqual(codes(prog('(' * 40 + 'rst' + ')' * 40, 'true')), ['limit'])
        self.assertEqual(check_rule('x')['status'], 'rejected')

    def test_no_code_execution_and_spans(self):
        self.assertEqual(codes(prog('__import__("os")', 'true')), ['unknown_token'])
        tree = parse_expression('a && b')
        self.assertEqual((tree['startByte'], tree['endByte']), (0, 6))

    def test_width_literal_and_bit_not_accepted(self):
        for c, a in [('post_data === 8\'hff', 'true'), ('~post_data === post_data', 'true'),
                     ('rst', 'post_occ == pre_occ + depth - 0')]:
            self.assertEqual(check_rule(prog(c, a))['status'], 'accepted', (c, a))

    def test_invalid_width_literal_and_width_mismatch(self):
        self.assertEqual(codes(prog('rst == 1\'bF', 'true')), ['invalid_literal'])
        self.assertEqual(codes(prog('wide === 8\'hff', 'true')), ['type_mismatch'])

    def test_unary_minus_and_function_calls_are_unsupported(self):
        for expr in ('depth == -1', '-depth == depth', 'prev(pre_occ) == pre_occ',
                     'wrap_inc(pre_data, depth) == pre_data'):
            self.assertEqual(codes(prog('true', expr)), ['unsupported_operator'], expr)

    def test_missing_cycle_offset_is_rejected(self):
        p = prog('true', 'true')
        del p['bindings']['rst']['cycleOffset']
        self.assertEqual(codes(p), ['unsupported_cycle_offset'])


if __name__ == '__main__':
    unittest.main()

class RuleDslMalformedBindingTest(unittest.TestCase):
    def test_width_and_offset_budgets(self):
        p = prog('true', 'true')
        p['bindings']['rst']['typeRef'] = 'Bits<4097>'
        self.assertIn('limit', codes(p))
        p = prog('true', 'true')
        p['bindings']['rst']['cycleOffset'] = 0.0
        self.assertIn('unsupported_cycle_offset', codes(p))
        self.assertIn('limit', codes(prog('9' * 1025 + ' == 0', 'true')))

    def test_non_string_alias_is_rejected(self):
        p = prog('true', 'true')
        p['bindings'][7] = p['bindings']['rst']
        self.assertIn('bad_alias', codes(p))
