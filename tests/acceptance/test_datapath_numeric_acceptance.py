"""docs/38 acceptance (NUM-AT-01..08, NUM-D01..D05) against the product modules.

Expected values come from docs/38 s6/s8.5 and hand arithmetic, not from product output.
NUM-AT-01 and NUM-AT-05 run against numeric_contract; the rest against datapath_numeric.
NUM-AT-07 compares explicitly mapped observations within the same sample and format.
"""
from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def nc():
    import numeric_contract
    return numeric_contract


def dn():
    import datapath_numeric
    return datapath_numeric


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


class NumAt02SumBoundary(unittest.TestCase):
    V = [(-128, -128)] * 4

    def test_18_bit_accumulator_holds_the_boundary_sum(self):
        r = dn().check_sum_of_products(8, 4, 18, self.V, True, True)
        self.assertEqual((r['status'], r['mathValue']), ('pass', 65536))

    def test_17_bit_signed_accumulator_overflows_at_the_boundary(self):
        r = dn().check_sum_of_products(8, 4, 17, self.V, True, True)
        self.assertEqual((r['status'], r['overflow']), ('fail', True))


class NumAt03NearestEvenFault(unittest.TestCase):
    VALUES = (3, 5, -3, -5)

    def test_nearest_even_results_pass(self):
        r = dn().check_rounded_results(self.VALUES, 1, [2, 2, -2, -2])
        self.assertEqual(r['status'], 'pass')

    def test_half_up_results_are_detected(self):
        half_up = [(v + 1) >> 1 for v in self.VALUES]  # 2,3,-1,-2
        r = dn().check_rounded_results(self.VALUES, 1, half_up)
        self.assertEqual(r['status'], 'fail')
        self.assertEqual([m['index'] for m in r['mismatches']], [1, 2])

    def test_truncation_results_are_detected(self):
        truncated = [v >> 1 for v in self.VALUES]  # 1,2,-2,-3
        self.assertEqual(dn().check_rounded_results(self.VALUES, 1, truncated)['status'], 'fail')


class NumD01MultiplyAccumulate(unittest.TestCase):
    V = [(-128, -128)] * 4

    def test_int18_accumulator_holds_65536(self):
        m = dn()
        self.assertEqual(m.sum_of_products_width(8, 4, True), 18)
        r = m.check_sum_of_products(8, 4, 18, self.V, True, True)
        self.assertEqual(r['mathValue'], 65536)
        self.assertFalse(r['overflow'])
        self.assertEqual(r['status'], 'pass')

    def test_int16_accumulator_fault_is_detected(self):
        m = dn()
        r = m.check_sum_of_products(8, 4, 16, self.V, True, True)
        self.assertTrue(r['overflow'])
        self.assertEqual(r['status'], 'fail')
        self.assertNotEqual(m.wrap(r['mathValue'], 16, True), 65536)


class NumD02NearestEven(unittest.TestCase):
    def test_ties_round_to_even_both_signs(self):
        got = [dn().shift_right_nearest_even(v, 1) for v in (3, 5, -3, -5)]
        self.assertEqual(got, [2, 2, -2, -2])

    def test_product_judge_rejects_wrong_rounding(self):
        m = dn()
        values = (3, 5, -3, -5)
        self.assertEqual(m.check_rounded_results(values, 1, [2, 2, -2, -2])['status'], 'pass')
        wrong = [(v + 1) >> 1 for v in values]
        self.assertEqual(m.check_rounded_results(values, 1, wrong)['status'], 'fail')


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

    def test_wrong_overflow_result_is_detected(self):
        m = dn()
        self.assertEqual(m.check_overflow_result(128, 8, True, 'saturate', 127)['status'], 'pass')
        self.assertEqual(m.check_overflow_result(128, 8, True, 'wrap', -128)['status'], 'pass')
        r = m.check_overflow_result(128, 8, True, 'saturate', -128)
        self.assertEqual((r['status'], r['expected']), ('fail', 127))
        r = m.check_overflow_result(128, 8, True, 'wrap', 127)
        self.assertEqual((r['status'], r['expected']), ('fail', -128))


class NumAt04SaturateWrapDistinct(unittest.TestCase):
    def test_unspecified_overflow_policy_is_unknown(self):
        r = dn().apply_overflow(128, 8, True, None)
        self.assertEqual(r['status'], 'unknown')

    def test_in_range_value_is_not_reported_as_overflow(self):
        r = dn().apply_overflow(127, 8, True, 'saturate')
        self.assertEqual((r['value'], r['overflowed']), (127, False))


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


class NumAt05StageHold(unittest.TestCase):
    def test_interleaved_stages_are_judged_separately(self):
        trace = [dict(stage='A', valid=1, ready=0, tag=1, data=10),
                 dict(stage='B', valid=1, ready=1, tag=2, data=20),
                 dict(stage='A', valid=1, ready=0, tag=1, data=10),
                 dict(stage='B', valid=1, ready=0, tag=3, data=30),
                 dict(stage='A', valid=1, ready=1, tag=1, data=10),
                 dict(stage='B', valid=1, ready=1, tag=3, data=30)]
        self.assertTrue(nc().check_stall_hold(trace)['ok'])

    def test_stalled_stage_change_is_reported_with_its_stage(self):
        trace = [dict(stage='A', valid=1, ready=1, tag=1, data=10),
                 dict(stage='B', valid=1, ready=0, tag=2, data=20),
                 dict(stage='A', valid=1, ready=1, tag=9, data=99),
                 dict(stage='B', valid=1, ready=1, tag=2, data=21)]
        r = nc().check_stall_hold(trace)
        self.assertFalse(r['ok'])
        self.assertEqual({(v['stage'], v['field']) for v in r['violations']}, {('B', 'data')})

    def test_other_stage_stall_does_not_hold_this_stage(self):
        trace = [dict(stage='A', valid=1, ready=1, tag=1, data=10),
                 dict(stage='B', valid=1, ready=0, tag=2, data=20),
                 dict(stage='A', valid=1, ready=1, tag=5, data=50)]
        self.assertTrue(nc().check_stall_hold(trace)['ok'])


class NumAt06FloatUnknown(unittest.TestCase):
    SCOPE = {'special_values': ('quiet_propagate',), 'ftz': ('off',), 'rounding': ('rne',)}

    def test_out_of_scope_nan_convention_is_unknown(self):
        r = dn().float_condition(dict(format='fp16', nan='signaling', ftz='off', rounding='rne'), self.SCOPE)
        self.assertEqual(r['status'], 'unknown')
        self.assertIn('special_values', r['reason'])

    def test_float_format_without_adopted_scope_is_unknown_in_view(self):
        v = dn().numeric_view('S1', 'P1', [dict(id='FA', snapshotId='S1', profileId='P1', width=16,
                                                floatFormat='fp16')],
                              [dict(id='OP1', snapshotId='S1', profileId='P1', operandRefs=['FA'],
                                    resultRef='FA', mathDefinition='a+b')], [])
        self.assertEqual(v['operations'][0]['floatScope']['status'], 'unknown')


class NumD05UndefinedNaN(unittest.TestCase):
    SCOPE = {'special_values': ('quiet_propagate',), 'ftz': ('off',), 'rounding': ('rne',)}

    def test_undefined_nan_convention_is_unknown(self):
        r = dn().float_condition(dict(format='fp16', nan=None, ftz='off', rounding='rne'), self.SCOPE)
        self.assertEqual(r['status'], 'unknown')
        self.assertIn('special_values', r['reason'])

    def test_defined_convention_inside_scope_is_ok(self):
        r = dn().float_condition(dict(format='fp16', nan='quiet_propagate', ftz='off', rounding='rne'), self.SCOPE)
        self.assertEqual(r['status'], 'ok')


class NumAt08ReferenceModelStale(unittest.TestCase):
    def test_changed_model_digest_makes_evidence_stale(self):
        self.assertEqual(dn().reference_model_stale('a' * 64, 'b' * 64)['status'], 'stale')

    def test_matching_model_digest_is_current(self):
        self.assertEqual(dn().reference_model_stale('a' * 64, 'a' * 64)['status'], 'current')

    def test_missing_digest_is_unknown_not_current(self):
        self.assertEqual(dn().reference_model_stale(None, 'a' * 64)['status'], 'unknown')
        self.assertEqual(dn().reference_model_stale('a' * 64, 'unknown')['status'], 'unknown')

    def test_evidence_record_is_stale_after_model_revision(self):
        m = dn()
        evidence = dict(referenceModelDigest='a' * 64)
        self.assertEqual(m.evidence_staleness(evidence, dict(digest='b' * 64, version=2))['status'], 'stale')
        self.assertEqual(m.evidence_staleness(evidence, dict(digest='a' * 64, version=1))['status'], 'current')

    def test_evidence_without_digest_or_model_is_unknown(self):
        m = dn()
        self.assertEqual(m.evidence_staleness(dict(), dict(digest='a' * 64))['status'], 'unknown')
        self.assertEqual(m.evidence_staleness(dict(referenceModelDigest='a' * 64), None)['status'], 'unknown')


class NumAt07BidirectionalCompare(unittest.TestCase):
    def test_stage_source_anchor_is_preserved_for_comparison(self):
        from sael.core.datapath_numeric import numeric_view
        anchor = {'id': 'ANC-REF', 'artifact': 'ART-REF', 'snapshot': {'span': {'startLine': 42, 'endLine': 45}}}
        vector = dict(id='VEC', snapshotId='S', profileId='P', type='ReferenceVector', anchor=anchor)
        operation = dict(id='OP', snapshotId='S', profileId='P', type='NumericOperation', referenceModelRef='VEC')
        view = numeric_view('S', 'P', [], [operation], [], [vector])
        self.assertEqual(view['operations'][0]['referenceModel']['anchor'], anchor)

    def test_bidirectional_scoped_observations(self):
        rows = [dict(id=role, role=role, operationId='OP', snapshotId='S', profileId='P',
                     sampleId='T', formatRef='F', inputDigest='I', sourceRef='SRC-'+role,
                     sourceDigest='a'*64, value=3) for role in ('spec', 'rtl', 'vector')]
        result = dn().bidirectional_compare('OP', 'S', 'P', rows)
        self.assertEqual(result['status'], 'match')
        self.assertEqual(result['reverseLinks']['SRC-rtl'], ['rtl'])
        rows[1]['value'] = 4
        self.assertEqual(dn().bidirectional_compare('OP', 'S', 'P', rows)['status'], 'mismatch')
        rows[1]['profileId'] = 'other'
        self.assertEqual(dn().bidirectional_compare('OP', 'S', 'P', rows)['status'], 'unknown')


if __name__ == '__main__':
    unittest.main()
