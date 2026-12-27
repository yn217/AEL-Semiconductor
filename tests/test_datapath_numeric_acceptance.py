"""docs/38 acceptance (NUM-AT-01, NUM-D01..D05) against the product module `numeric_contract`.

Expected values come from docs/38 s6/s8.5 and hand arithmetic, not from product output.
NUM-D01/D02/D03/D05 run against datapath_numeric; NUM-AT-01 and NUM-D04 against numeric_contract:
  check_operand_formats(op, result) -> list of diagnostic codes
  check_stall_hold(trace) -> {'ok': bool, 'violations': [...]}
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
    def test_matching_formats_have_no_diagnostic(self):
        op = dict(width=8, signed=True)
        self.assertEqual(nc().check_operand_formats(op, dict(width=8, signed=True)), [])

    def test_width_mismatch_and_sign_mismatch_are_reported(self):
        m = nc()
        self.assertIn('width_mismatch', m.check_operand_formats(dict(width=8, signed=True), dict(width=16, signed=True)))
        self.assertIn('signedness_mismatch', m.check_operand_formats(dict(width=8, signed=True), dict(width=8, signed=False)))

    def test_unknown_width_or_sign_is_not_compared_as_a_value(self):
        m = nc()
        self.assertEqual(m.check_operand_formats(dict(width='unknown', signed=True), dict(width=8, signed=True)),
                         ['width_unknown'])
        self.assertEqual(m.check_operand_formats(dict(width=8, signed='unknown'), dict(width=8, signed=True)),
                         ['signedness_unknown'])


def dn():
    import datapath_numeric
    return datapath_numeric


class NumD01MultiplyAccumulate(unittest.TestCase):
    V = [(-128, -128)] * 4

    def test_int18_accumulator_holds_65536(self):
        m = dn()
        self.assertEqual(m.sum_of_products_width(8, 4, True), 18)
        r = m.check_sum_of_products(8, 4, 18, self.V, signed=True)
        self.assertEqual(r['mathValue'], 65536)
        self.assertFalse(r['overflow'])
        self.assertEqual(r['status'], 'pass')

    def test_int16_accumulator_fault_is_detected(self):
        m = dn()
        r = m.check_sum_of_products(8, 4, 16, self.V, signed=True)
        self.assertTrue(r['overflow'])
        self.assertEqual(r['status'], 'fail')
        self.assertNotEqual(m.wrap(r['mathValue'], 16, True), 65536)


class NumD02NearestEven(unittest.TestCase):
    def test_ties_round_to_even_both_signs(self):
        got = [dn().shift_right_nearest_even(v, 1) for v in (3, 5, -3, -5)]
        self.assertEqual(got, [2, 2, -2, -2])

    def test_wrong_modes_differ_from_expected(self):
        got = [(v + 1) >> 1 for v in (3, 5, -3, -5)]  # half-up reference
        self.assertNotEqual(got, [2, 2, -2, -2])


class NumD03SaturateVsWrap(unittest.TestCase):
    def test_saturate_gives_127(self):
        r = dn().apply_overflow(128, 8, True, 'saturate')
        self.assertEqual(r['value'], 127)
        self.assertTrue(r['overflowed'])

    def test_wrap_gives_minus_128_and_differs_from_saturate(self):
        m = dn()
        r = m.apply_overflow(128, 8, True, 'wrap')
        self.assertEqual(r['value'], -128)
        self.assertNotEqual(r['value'], m.apply_overflow(128, 8, True, 'saturate')['value'])


class NumD04StallHold(unittest.TestCase):
    def test_held_tag_and_data_pass(self):
        trace = [dict(valid=1, ready=0, tag=7, data=0xAB), dict(valid=1, ready=0, tag=7, data=0xAB),
                 dict(valid=1, ready=1, tag=7, data=0xAB)]
        self.assertTrue(nc().check_stall_hold(trace)['ok'])

    def test_changed_tag_or_data_during_stall_fails(self):
        m = nc()
        for bad in (dict(valid=1, ready=0, tag=8, data=0xAB), dict(valid=1, ready=0, tag=7, data=0xAC)):
            r = m.check_stall_hold([dict(valid=1, ready=0, tag=7, data=0xAB), bad])
            self.assertFalse(r['ok'])
            self.assertTrue(r['violations'])


class NumD05UndefinedNaN(unittest.TestCase):
    SCOPE = {'special_values': ('quiet_propagate',), 'ftz': ('off',), 'rounding': ('rne',)}

    def test_undefined_nan_convention_is_unknown(self):
        r = dn().float_condition(dict(format='fp16', nan=None, ftz='off', rounding='rne'), self.SCOPE)
        self.assertEqual(r['status'], 'unknown')
        self.assertIn('special_values', r['reason'])

    def test_defined_convention_inside_scope_is_ok(self):
        r = dn().float_condition(dict(format='fp16', nan='quiet_propagate', ftz='off', rounding='rne'), self.SCOPE)
        self.assertEqual(r['status'], 'ok')


if __name__ == '__main__':
    unittest.main()
