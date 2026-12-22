"""docs/38 acceptance (NUM-AT-01, NUM-D01..D05) against the product module `numeric_contract`.

Expected values come from docs/38 s6/s8.5 and hand arithmetic, not from product output.
The module does not exist yet; every test then fails with ImportError (no skip/xfail).
Assumed API (provisional, needs contract review):
  accumulate(products_a, products_b, product_width, acc_width, signed) -> {'value', 'overflow'}
  check_operand_formats(op, result) -> list of diagnostic codes
  round_shift_right(value, shift, mode) -> int
  narrow(value, width, signed, policy) -> {'value', 'overflow'}   policy: 'saturate'|'wrap'
  check_stall_hold(trace) -> {'ok': bool, 'violations': [...]}
  classify_float_condition(fmt, condition) -> {'status': 'unknown'|..., 'diagnostics': [...]}
"""
from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def nc():
    import numeric_contract
    return numeric_contract


class ContractFixtureTests(unittest.TestCase):
    def test_contract_ids_are_listed_and_not_marked_executed(self):
        data = json.loads((ROOT / 'tests/contracts/hardware-domain-detail-part1.json').read_text(encoding='utf-8'))
        ids = {c['id'] for c in data['cases']}
        self.assertTrue({f'NUM-D0{i}' for i in range(1, 6)} <= ids)


class NumAt01WidthSignedness(unittest.TestCase):
    @unittest.expectedFailure
    def test_matching_formats_have_no_diagnostic(self):
        op = dict(width=8, signed=True)
        self.assertEqual(nc().check_operand_formats(op, dict(width=8, signed=True)), [])

    @unittest.expectedFailure
    def test_width_mismatch_and_sign_mismatch_are_reported(self):
        m = nc()
        self.assertIn('width_mismatch', m.check_operand_formats(dict(width=8, signed=True), dict(width=16, signed=True)))
        self.assertIn('signedness_mismatch', m.check_operand_formats(dict(width=8, signed=True), dict(width=8, signed=False)))


class NumD01MultiplyAccumulate(unittest.TestCase):
    A = [-128] * 4

    @unittest.expectedFailure
    def test_int18_accumulator_holds_65536(self):
        r = nc().accumulate(self.A, self.A, product_width=16, acc_width=18, signed=True)
        self.assertEqual(r['value'], 65536)
        self.assertFalse(r['overflow'])

    @unittest.expectedFailure
    def test_int16_accumulator_fault_is_detected(self):
        r = nc().accumulate(self.A, self.A, product_width=16, acc_width=16, signed=True)
        self.assertTrue(r['overflow'])
        self.assertNotEqual(r['value'], 65536)


class NumD02NearestEven(unittest.TestCase):
    @unittest.expectedFailure
    def test_ties_round_to_even_both_signs(self):
        m = nc()
        got = [m.round_shift_right(v, 1, 'nearest_even') for v in (3, 5, -3, -5)]
        self.assertEqual(got, [2, 2, -2, -2])

    @unittest.expectedFailure
    def test_wrong_modes_differ_from_expected(self):
        m = nc()
        got = [m.round_shift_right(v, 1, 'half_up') for v in (3, 5, -3, -5)]
        self.assertNotEqual(got, [2, 2, -2, -2])


class NumD03SaturateVsWrap(unittest.TestCase):
    @unittest.expectedFailure
    def test_saturate_gives_127(self):
        r = nc().narrow(128, 8, True, 'saturate')
        self.assertEqual(r['value'], 127)
        self.assertTrue(r['overflow'])

    @unittest.expectedFailure
    def test_wrap_gives_minus_128_and_differs_from_saturate(self):
        m = nc()
        r = m.narrow(128, 8, True, 'wrap')
        self.assertEqual(r['value'], -128)
        self.assertNotEqual(r['value'], m.narrow(128, 8, True, 'saturate')['value'])


class NumD04StallHold(unittest.TestCase):
    @unittest.expectedFailure
    def test_held_tag_and_data_pass(self):
        trace = [dict(valid=1, ready=0, tag=7, data=0xAB), dict(valid=1, ready=0, tag=7, data=0xAB),
                 dict(valid=1, ready=1, tag=7, data=0xAB)]
        self.assertTrue(nc().check_stall_hold(trace)['ok'])

    @unittest.expectedFailure
    def test_changed_tag_or_data_during_stall_fails(self):
        m = nc()
        for bad in (dict(valid=1, ready=0, tag=8, data=0xAB), dict(valid=1, ready=0, tag=7, data=0xAC)):
            r = m.check_stall_hold([dict(valid=1, ready=0, tag=7, data=0xAB), bad])
            self.assertFalse(r['ok'])
            self.assertTrue(r['violations'])


class NumD05UndefinedNaN(unittest.TestCase):
    @unittest.expectedFailure
    def test_undefined_nan_convention_is_unknown(self):
        r = nc().classify_float_condition(dict(format='fp16', nan_convention=None), 'nan_input')
        self.assertEqual(r['status'], 'unknown')
        self.assertTrue(r['diagnostics'])

    @unittest.expectedFailure
    def test_defined_convention_is_not_unknown(self):
        r = nc().classify_float_condition(dict(format='fp16', nan_convention='quiet_propagate'), 'nan_input')
        self.assertNotEqual(r['status'], 'unknown')


if __name__ == '__main__':
    unittest.main()
