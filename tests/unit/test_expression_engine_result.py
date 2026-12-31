import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import expression_model as m
import expr_eval


def bits(value, signed=False):
    return dict(type='Bits', width=len(value), signed=signed, bits=value)


class EvalResultTests(unittest.TestCase):
    def test_enum_and_quantity_result_preserve_type_metadata(self):
        for literal in (dict(type='Enum', value='IDLE', enumRef='state_t'),
                        dict(type='Quantity', value='12345678901234567890', unit='cycles')):
            with self.subTest(literal=literal):
                result = m.eval_result(dict(status='value', value=literal, inputDigest='test'))
                self.assertEqual(result['value'], literal)
                self.assertContractOk(result)

    def assertContractOk(self, result):
        self.assertEqual(m.result_problems(result), [])

    def test_int_value_is_decimal_string_with_type_ref(self):
        result = m.eval_result(expr_eval.evaluate_condition('1 + 2'))
        self.assertContractOk(result)
        self.assertEqual((result['status'], result['value'], result['typeRef']),
                         ('value', dict(type='Int', value='3'), 'Int'))

    def test_uint_value_is_decimal_string_without_width(self):
        result = m.eval_result(expr_eval.evaluate_condition('clog2(8)'))
        self.assertContractOk(result)
        self.assertEqual((result['value'], result['typeRef']), (dict(type='UInt', value='3'), 'UInt'))

    def test_bool_value_keeps_boolean(self):
        result = m.eval_result(expr_eval.evaluate_condition('a == b', dict(a=dict(type='Bool', value=True),
                                                                          b=dict(type='Bool', value=True))))
        self.assertContractOk(result)
        self.assertEqual(result['value'], dict(type='Bool', value=True))

    def test_bits_value_uses_digits_and_logic_states(self):
        result = m.eval_result(expr_eval.evaluate_condition('a', dict(a=bits('1010'))))
        self.assertContractOk(result)
        self.assertEqual(result['value'], dict(type='Bits', width=4, signed=False, digits='1010', logicStates=False))

    def test_unobserved_ref_is_unknown_with_dependency(self):
        result = m.eval_result(expr_eval.evaluate_condition('a == b', dict(a=dict(type='Bool', value=True))))
        self.assertContractOk(result)
        self.assertEqual((result['status'], result['diagnosticRefs'], result['dependencyRefs']),
                         ('unknown', ['UNOBSERVED:b'], ['b']))
        self.assertNotIn('value', result)

    def test_observed_four_state_result_remains_value(self):
        result = m.eval_result(expr_eval.evaluate_condition('a', dict(a=bits('1x'))))
        self.assertContractOk(result)
        self.assertEqual(result['status'], 'value')
        self.assertEqual(result['value'], dict(type='Bits', width=2, signed=False,
                                                digits='1x', logicStates=True))

    def test_limit_status_is_kept_with_diagnostic(self):
        result = m.eval_result(expr_eval.evaluate_condition("9999999'h1"))
        self.assertContractOk(result)
        self.assertEqual((result['status'], result['diagnosticRefs']), ('limit', ['WIDTH_LIMIT']))

    def test_cancelled_is_refused_not_mapped(self):
        raw = expr_eval.evaluate_condition('1 + 2', cancelled=lambda: True)
        with self.assertRaises(ValueError):
            m.eval_result(raw)

    def test_input_digest_is_carried_over(self):
        raw = expr_eval.evaluate_condition('1 + 2')
        self.assertEqual(m.eval_result(raw)['inputDigest'], raw['inputDigest'])


if __name__ == '__main__':
    unittest.main()
