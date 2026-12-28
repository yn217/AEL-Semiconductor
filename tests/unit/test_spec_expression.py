from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from spec_expression import (acceptance_references, acceptance_search_limits, describe_acceptance,
                             parse_condition, parse_expected, parse_timing)


class SpecExpressionTest(unittest.TestCase):
    def test_search_references_preserve_roles_and_acceptance(self):
        cases = [dict(id='AC-1', condition='empty && rd_en', expected='accept=0',
                      timing='sample[n]', observables=['accept']),
                 dict(id='AC-2', condition='empty', expected='ptr=0',
                      timing='post[n]', observables=['ptr'])]
        refs = acceptance_references(cases, [describe_acceptance(ac) for ac in cases])
        self.assertEqual(refs['empty'], dict(roles=['condition'], acceptanceIds=['AC-1', 'AC-2']))
        self.assertEqual(refs['accept'], dict(roles=['expected', 'observable'], acceptanceIds=['AC-1']))
        self.assertEqual(refs['rd_en']['roles'], ['condition'])
        cases[0]['condition'] = 'unknown natural language'
        refs = acceptance_references(cases, [describe_acceptance(ac) for ac in cases])
        self.assertNotIn('unknown', refs)

    def test_scalar_bitwise_precedence(self):
        root = parse_condition('a || b | c ^ d & ~e == f')
        self.assertEqual(root['kind'], 'or')
        bit_or = root['right']
        self.assertEqual(bit_or['kind'], 'bit_or')
        self.assertEqual(bit_or['right']['kind'], 'bit_xor')
        bit_and = bit_or['right']['right']
        self.assertEqual(bit_and['kind'], 'bit_and')
        self.assertEqual(bit_and['right']['kind'], 'eq')
        self.assertEqual(bit_and['right']['left']['kind'], 'bit_not')

    def test_precedence_and_spans(self):
        text = ' !empty && (count >= 2 || ready == 1\'b1) '
        root = parse_condition(text)
        self.assertEqual(root['kind'], 'and')
        self.assertEqual(root['left']['kind'], 'not')
        group = root['right']
        self.assertEqual(group['operand']['kind'], 'or')
        self.assertEqual(group['operand']['left']['kind'], 'ge')
        self.assertEqual(text.encode()[group['startByte']:group['endByte']].decode(),
                         '(count >= 2 || ready == 1\'b1)')

    def test_utf8_whitespace_and_error_offsets_are_byte_based(self):
        text = '\u3000a\u3000&&\u3000b'
        tree = parse_condition(text)
        self.assertEqual(text.encode()[tree['right']['startByte']:tree['right']['endByte']], b'b')
        bad = parse_condition(text + '\u7a7a')
        self.assertEqual(bad['diagnosticSpan'], dict(startByte=len(text.encode()), endByte=len(text.encode())+3))

    def test_unknown_is_preserved(self):
        for text in ('', 'a = 1', 'a &&', '(a', "1'bF", 'a + * b', 'a +', '\u7a7aの場合'):
            with self.subTest(text=text):
                result = parse_condition(text)
                self.assertEqual(result['kind'], 'unknown')
                self.assertEqual(result['endByte'], len(text.encode()))
        self.assertEqual(parse_condition('!' * 40 + 'a')['kind'], 'unknown')

    def test_no_type_inference(self):
        root = parse_condition("x != 8'hff")
        self.assertEqual(root['left']['type'], 'unknown')
        self.assertEqual(root['right']['text'], "8'hff")

    def test_expected_and_timing_are_conservative(self):
        expected = parse_expected(" rd_accept = 1'b0 ")
        self.assertEqual(expected['kind'], 'observed_equality')
        self.assertEqual(expected['target']['text'], 'rd_accept')
        self.assertEqual(parse_expected('rd_accept=0、pointer hold')['kind'], 'unknown')
        self.assertEqual(parse_expected("q=1'bF")['kind'], 'unknown')
        timing = parse_timing('sample[n] / post[n] according to specs/fifo.md')
        self.assertEqual([p['phase'] for p in timing['phases']], ['sample', 'post'])
        self.assertEqual(timing['referenceState'], 'unresolved')
        self.assertEqual(timing['clock'], 'unknown')
        self.assertEqual(parse_timing('next cycle')['kind'], 'unknown')

    def test_acceptance_preserves_exceptions_without_resolving(self):
        result = describe_acceptance(dict(id='AC-1', condition='empty && rd_en', expected='rd_accept=0',
            timing='sample[n]', exceptions=['reset precedence']))
        self.assertEqual(result['tree']['kind'], 'and')
        self.assertEqual(result['exceptions'][0]['kind'], 'unresolved')
        self.assertEqual(result['reviewState'], 'candidate')

    def test_search_limits_preserve_uninterpreted_fields(self):
        description = describe_acceptance(dict(id='AC', condition='空の場合', expected='pointer hold',
                                               timing='next cycle', exceptions=['reset']))
        self.assertEqual(acceptance_search_limits(description), ['condition_unparsed', 'expected_unparsed',
                         'timing_unresolved', 'exceptions_unresolved'])
