from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from types import SimpleNamespace
from datapath_numeric_exploration import numeric_candidates, round_shift_nearest_even, coverage_summary
from interaction_cases import register_numeric_candidates, numeric_interaction_candidates
from coverage_report import map_numeric_candidates
from datapath_numeric import round_shift_nearest_even as shift_each_product

SPEC = dict(operand=dict(width=8, signed=True), result=dict(width=16, signed=True), accumulateLengths=[1, 4, 5],
            operation='sum_of_products',
            rounding=dict(shift=1, mode='nearest_even'), lanes=2, overflowPolicy='saturate',
            sourceAnchors=['A-1'], obligationMap={'boundary_value': ['OB-1'], 'rounding_tie': ['OB-2']},
            pipeline=dict(stallRule=dict(hold=True, tag='held', valid='held')))


def pick(items, kind, **scope):
    return [c for c in items if c['kind'] == kind and all(c['scope'].get(k) == v for k, v in scope.items())]


class NumericExplorationTest(unittest.TestCase):
    def test_accumulation_must_fit_negative_and_positive_bounds(self):
        spec = dict(operand=dict(width=8, signed=True), result=dict(width=17, signed=False), accumulateLengths=[4],
                    operation='sum_of_products')
        value = pick(numeric_candidates(spec), 'accumulate_length', length=4)[0]['expectations']['value']['value']
        self.assertEqual(value['worstCaseMagnitude'], 65536)
        self.assertFalse(value['fitsResult'])

    def test_nearest_even(self):  # NUM-D02
        self.assertEqual([round_shift_nearest_even(v, 1) for v in (3, 5, -3, -5)], [2, 2, -2, -2])

    def test_float_special_candidates_only_for_stated_values(self):
        items = numeric_candidates(dict(float=dict(specialValues=['nan', 'subnormal', 'signed_zero'])))
        self.assertEqual(sorted(c['scope']['value'] for c in pick(items, 'float_special')),
                         ['nan', 'signed_zero', 'subnormal'])
        self.assertEqual(pick(numeric_candidates(dict(operand=dict(width=8, signed=True))), 'float_special'), [])
        for bad in (dict(float=dict(specialValues=['bogus'])), dict(float=dict(specialValues='nan'))):
            with self.assertRaises(ValueError):
                numeric_candidates(bad)

    def test_boundaries(self):
        items = numeric_candidates(SPEC)
        for name, v in (('min', -128), ('max', 127), ('zero', 0), ('plus_one', 1), ('minus_one', -1)):
            self.assertEqual(len(pick(items, 'boundary_value', name=name, value=v)), 1)

    def test_unsigned_minus_one_is_out_of_scope_with_reason(self):
        items = numeric_candidates(dict(SPEC, operand=dict(width=8, signed=False)))
        c = pick(items, 'boundary_value', name='minus_one')[0]
        self.assertEqual(c['explorationState'], 'out_of_scope')
        self.assertTrue(c['reason'])

    def test_tie_values_and_expected(self):
        items = numeric_candidates(SPEC)
        got = {c['scope']['input']: c['expectations']['value']['value'] for c in pick(items, 'rounding_tie', tieOffset=0)}
        self.assertEqual(got[3], 2)
        self.assertEqual(got[5], 2)
        self.assertEqual(got[-3], -2)
        self.assertEqual(got[1], 0)

    def test_rounding_mode_unstated_is_unknown(self):
        items = numeric_candidates(dict(SPEC, rounding=dict(shift=1)))
        self.assertTrue(all(c['expectations']['value']['state'] == 'unknown' for c in pick(items, 'rounding_tie')))

    def test_accumulate_catches_int16_for_four_products(self):  # NUM-D01
        v = pick(numeric_candidates(SPEC), 'accumulate_length', length=4)[0]['expectations']['value']['value']
        self.assertEqual(v['worstCaseMagnitude'], 65536)
        self.assertFalse(v['fitsResult'])

    def test_overflow_saturate_and_wrap_differ(self):  # NUM-D03
        spec = dict(SPEC, result=dict(width=8, signed=True))
        sat = pick(numeric_candidates(spec), 'overflow', name='above_max')[0]
        wrap = pick(numeric_candidates(dict(spec, overflowPolicy='wrap')), 'overflow', name='above_max')[0]
        self.assertEqual(sat['expectations']['value']['value'], 127)
        self.assertEqual(wrap['expectations']['value']['value'], -128)

    def test_overflow_policy_missing_is_unknown(self):
        spec = {k: v for k, v in SPEC.items() if k != 'overflowPolicy'}
        c = pick(numeric_candidates(spec), 'overflow', name='above_max')[0]
        self.assertEqual(c['expectations']['value']['state'], 'unknown')

    def test_sign_combinations_cover_all_extreme_pairs(self):  # NUM-D02 sign pairs
        items = pick(numeric_candidates(SPEC), 'sign_combination')
        got = {(c['scope']['a'], c['scope']['b']): c['expectations']['value']['value'] for c in items}
        self.assertEqual(got, {(-128, -128): 16384, (-128, 127): -16256, (127, -128): -16256, (127, 127): 16129})

    def test_carry_marks_addends_outside_operand_as_out_of_scope(self):
        unsigned = pick(numeric_candidates(dict(SPEC, operand=dict(width=8, signed=False))), 'carry')
        neg = [c for c in unsigned if c['scope']['b'] == -1]
        self.assertTrue(neg and all(c['explorationState'] == 'out_of_scope' and c['reason'] for c in neg))
        fits = {c['scope']['a'] + c['scope']['b']: c['expectations']['value']['value']['fitsResult']
                for c in pick(numeric_candidates(SPEC), 'carry')}
        self.assertEqual(fits[127 + 127], True)
        self.assertEqual(fits[-128 + -128], True)

    def test_continuous_input_and_lane_order_are_enumerated_without_guessed_values(self):
        items = numeric_candidates(SPEC)
        self.assertEqual({c['scope']['pattern'] for c in pick(items, 'continuous_input', length=4)},
                         {'all_max', 'all_min'})
        self.assertEqual(pick(items, 'continuous_input', length=4, pattern='all_max')[0]['expectations']['value']['value'],
                         4 * 127 * 127)
        lanes = pick(items, 'lane_order')
        self.assertEqual(sorted(c['scope']['lane'] for c in lanes), [0, 1])
        self.assertTrue(all(c['expectations']['value']['state'] == 'unknown' for c in lanes))

    def test_mask_lane(self):
        masks = {c['scope']['mask'] for c in pick(numeric_candidates(SPEC), 'mask_lane')}
        self.assertEqual(masks, {0, 1, 2, 3})

    def test_pipeline_channels_are_separate_and_unstated_unknown(self):  # NUM-D04
        items = numeric_candidates(SPEC)
        stall = pick(items, 'accept_stall', stall=1)[0]
        self.assertEqual(stall['expectations']['hold']['value'], True)
        self.assertEqual(stall['expectations']['tag']['value'], 'held')
        self.assertEqual(stall['expectations']['exception']['state'], 'unknown')
        flush = pick(items, 'valid_flush')[0]
        self.assertTrue(all(v['state'] == 'unknown' for v in flush['expectations'].values()))
        self.assertEqual(set(stall['expectations']), {'value', 'valid', 'tag', 'hold', 'exception'})

    def test_out_of_scope_needs_reason_and_is_distinct_from_unexplored(self):
        with self.assertRaises(ValueError):
            numeric_candidates(dict(SPEC, outOfScope=[dict(kind='mask_lane')]))
        items = numeric_candidates(dict(SPEC, outOfScope=[dict(kind='mask_lane', reason='no mask in profile')]))
        self.assertTrue(all(c['explorationState'] == 'out_of_scope' for c in pick(items, 'mask_lane')))
        self.assertTrue(all(c['explorationState'] == 'unexplored' for c in pick(items, 'boundary_value')))
        self.assertNotIn('explored', {c['explorationState'] for c in items})

    def test_obligation_mapping_and_unmapped(self):
        items = numeric_candidates(SPEC)
        self.assertEqual(pick(items, 'boundary_value')[0]['obligationRefs'], ['OB-1'])
        summary = coverage_summary(items)
        self.assertTrue({c['id'] for c in pick(items, 'mask_lane')} <= set(summary['unmappedToObligation']))

    def test_candidates_are_unreviewed_and_deterministic(self):
        a, b = numeric_candidates(SPEC), numeric_candidates(SPEC)
        self.assertEqual(a, b)
        self.assertTrue(all(c['reviewState'] == 'candidate' and c['generated'] for c in a))
        self.assertEqual(len({c['id'] for c in a}), len(a))

    def test_invalid_input(self):
        for bad in (dict(operand=dict(width=0, signed=True)), dict(lanes=0), dict(rounding=dict(shift=0)),
                    dict(accumulateLengths=[0], operand=dict(width=8, signed=True)),
                    dict(pipeline=dict(stallRule='x')), []):
            with self.assertRaises(ValueError):
                numeric_candidates(bad)


PROFILE_SPEC = dict(SPEC, version='v1', profiles={
    'p': dict(overflowPolicy='saturate', result=dict(width=8, signed=True)),
    'q': dict(overflowPolicy='wrap', result=dict(width=8, signed=True))})


def model(ids, profile='p'):
    obs = [dict(id=i, profileId=profile, requirementId='R', acceptanceId='A') for i in ids]
    obs.append(dict(id='OB-OLD', profileId=profile, requirementId='R', acceptanceId='A', lifecycle='deprecated'))
    return SimpleNamespace(profile=profile, by_kind={'VerificationObligation': obs})


class ProfileVersionTest(unittest.TestCase):
    def test_candidate_identity_includes_profile_and_version(self):
        spec = dict(PROFILE_SPEC, profiles={'p': {}, 'q': {}})
        p = numeric_candidates(spec, 'p')
        q = numeric_candidates(spec, 'q')
        newer = numeric_candidates(dict(spec, version='next'), 'p')
        self.assertNotEqual(p[0]['id'], q[0]['id'])
        self.assertNotEqual(p[0]['id'], newer[0]['id'])
        unknown = numeric_candidates(spec, 'missing')
        self.assertTrue(all(c['explorationState'] == 'unexplored' for c in unknown))

    def above(self, profile):
        items = numeric_candidates(PROFILE_SPEC, profile)
        return pick(items, 'overflow', name='above_max')[0]

    def test_profile_changes_expectation(self):
        self.assertEqual(self.above('p')['expectations']['value']['value'], 127)
        self.assertEqual(self.above('q')['expectations']['value']['value'], -128)
        self.assertEqual(self.above('q')['profileId'], 'q')

    def test_undefined_profile_is_unknown(self):
        for profile in ('zzz', None):
            items = numeric_candidates(PROFILE_SPEC, profile)
            self.assertTrue(items)
            for c in items:
                self.assertTrue(all(v['state'] == 'unknown' for v in c['expectations'].values()))
                self.assertTrue(c['profileUnknownReason'])

    def test_invalid_profiles(self):
        with self.assertRaises(ValueError):
            numeric_candidates(dict(SPEC, profiles=[]), 'p')
        with self.assertRaises(ValueError):
            numeric_candidates(dict(SPEC, profiles=dict(p=1)), 'p')

    def test_registration_filters_profile_and_version(self):
        items = numeric_candidates(PROFILE_SPEC, 'p')
        reg = register_numeric_candidates(items, 'p', 'v1')
        self.assertEqual(len(reg['registered']), len(items))
        self.assertFalse(reg['behaviorVerified'])
        other = register_numeric_candidates(items, 'q', 'v1')
        self.assertEqual({r['reason'] for r in other['rejected']}, {'profile_mismatch'})
        self.assertEqual(other['registered'], [])
        newer = register_numeric_candidates(items, 'p', 'v2')
        self.assertEqual({r['reason'] for r in newer['rejected']}, {'version_mismatch'})
        unk = register_numeric_candidates(numeric_candidates(PROFILE_SPEC, 'zzz'), 'zzz', 'v1')
        self.assertEqual({r['reason'] for r in unk['rejected']}, {'profile_unknown'})

    def test_registration_registers_combinations_and_keeps_scope_state(self):
        spec = dict(SPEC, outOfScope=[dict(kind='mask_lane', reason='n/a')])
        reg = register_numeric_candidates(numeric_candidates(spec, None), None)['registered']
        stall = [r for r in reg if r['kind'] == 'accept_stall'][0]
        self.assertEqual((stall['operands'], stall['arity']), (['accept', 'stall'], 2))
        self.assertIn('exception', stall['unknownChannels'])
        self.assertEqual({r['explorationState'] for r in reg if r['kind'] == 'mask_lane'}, {'out_of_scope'})
        with self.assertRaises(ValueError):
            register_numeric_candidates(reg and numeric_candidates(spec) * 2, None)

    def test_obligation_mapping_against_model(self):
        spec = dict(SPEC, outOfScope=[dict(kind='mask_lane', reason='n/a')],
                    obligationMap={'boundary_value': ['OB-1'], 'rounding_tie': ['OB-MISSING', 'OB-2'],
                                   'overflow': ['OB-OLD']})
        reg = register_numeric_candidates(numeric_candidates(spec, 'p'), 'p')['registered']
        res = map_numeric_candidates(model(['OB-1', 'OB-2', 'OB-3']), reg)
        by_kind = {r['id']: r['kind'] for r in reg}
        self.assertTrue(all(by_kind[i] == 'boundary_value' or by_kind[i] == 'rounding_tie' for i in res['mapped']))
        self.assertEqual({by_kind[i] for i in res['danglingRefs']}, {'rounding_tie', 'overflow'})
        self.assertEqual({by_kind[i] for i in res['unmapped']} - {'accumulate_length', 'accumulate_boundary', 'accept_stall',
                                                                    'valid_flush', 'reset_output', 'continuous_input',
                                                                    'sign_combination', 'carry', 'lane_order',
                                                                    'unstated_dimension'},
                         {'overflow'})
        self.assertEqual(res['profileMismatch'], [])
        self.assertTrue(all(by_kind[i] == 'mask_lane' for i in res['outOfScope']))
        self.assertFalse(set(res['outOfScope']) & set(res['unmapped']))
        self.assertEqual(res['obligationsWithoutCandidate'], ['OB-3'])

    def test_mapping_rejects_candidates_of_another_profile(self):
        reg = register_numeric_candidates(numeric_candidates(SPEC, 'p'), 'p')['registered']
        res = map_numeric_candidates(model(['OB-1', 'OB-2'], profile='other'), reg)
        self.assertEqual((res['mapped'], res['unmapped'], res['danglingRefs']), ({}, [], {}))
        self.assertEqual(sorted(res['profileMismatch']), sorted(r['id'] for r in reg))
        ok = map_numeric_candidates(model(['OB-1', 'OB-2'], profile='p'), reg)
        self.assertTrue(ok['mapped'])
        self.assertEqual(ok['profileMismatch'], [])
        other = SimpleNamespace(profile='p', by_kind={'VerificationObligation': [
            dict(id='OB-1', profileId='x', requirementId='R', acceptanceId='A')]})
        self.assertEqual(map_numeric_candidates(other, reg)['mapped'], {})

    def test_error_metric_and_zero_reference_are_enumerated(self):
        rel = numeric_candidates(dict(SPEC, errorBudget=dict(metric='rel', limit=1, zeroReferencePolicy='unknown')))
        self.assertEqual(len(pick(rel, 'error_metric', metric='rel')), 1)
        zero = pick(rel, 'zero_reference')
        self.assertEqual(len(zero), 1)
        self.assertTrue(all(c['expectations']['value']['state'] == 'unknown' for c in zero))
        abs_only = numeric_candidates(dict(SPEC, errorBudget=dict(metric='abs', limit=1)))
        self.assertEqual(pick(abs_only, 'zero_reference'), [])

    def test_invalid_error_budget_is_rejected(self):
        for bad in (dict(metric='mean'), dict(metric=None), 'abs'):
            with self.assertRaises(ValueError):
                numeric_candidates(dict(SPEC, errorBudget=bad))

    def test_rounding_without_operand_enumerates_no_negative_inputs(self):
        items = numeric_candidates(dict(rounding=dict(shift=1, mode='nearest_even'), sourceAnchors=['A-1']))
        inputs = [c['scope']['input'] for c in pick(items, 'rounding_tie')]
        self.assertTrue(inputs)
        self.assertTrue(all(v >= 0 for v in inputs))

    def test_missing_operation_leaves_sum_values_unknown(self):
        spec = {k: v for k, v in SPEC.items() if k != 'operation'}
        items = numeric_candidates(spec)
        for c in pick(items, 'accumulate_length') + pick(items, 'continuous_input'):
            self.assertEqual(c['expectations']['value']['state'], 'unknown')
            self.assertIsNone(c['expectations']['value']['value'])
        self.assertEqual({c['explorationState'] for c in pick(items, 'accumulate_length')}, {'unexplored'})

    def test_empty_spec_yields_unclassified_unknown(self):
        items = numeric_candidates({})
        self.assertEqual([c['kind'] for c in items], ['unclassified'])
        self.assertEqual(items[0]['explorationState'], 'unexplored')
        self.assertTrue(all(v['state'] == 'unknown' for v in items[0]['expectations'].values()))


class ShiftPlacementTest(unittest.TestCase):
    def test_per_product_quantization_differs_from_final_quantization(self):  # §6 truncation vs final
        pairs = [(1, 1)] * 4
        per_product = sum(shift_each_product(a * b, 1) for a, b in pairs)
        final = shift_each_product(sum(a * b for a, b in pairs), 1)
        self.assertEqual((per_product, final), (0, 2))


class NumericDecisionRowsTest(unittest.TestCase):
    TABLE = 'NUM-TABLE'

    def test_numeric_candidates_reach_decision_rows_without_out_of_scope(self):
        spec = dict(PROFILE_SPEC, outOfScope=[dict(kind='mask_lane', reason='n/a')])
        rows, registrations = numeric_interaction_candidates(self.TABLE, numeric_candidates(spec, 'p'), 'p', 'v1')
        self.assertTrue(rows)
        self.assertEqual(len({r['id'] for r in rows}), len(rows))
        self.assertTrue(all(r['verified'] is False and r['specificationState'] == 'unknown' for r in rows))
        self.assertFalse({r['candidateId'] for r in rows} & {c['id'] for c in pick(numeric_candidates(spec, 'p'), 'mask_lane')})
        self.assertEqual(set(registrations), {r['candidateId'] for r in rows})

    def test_candidates_of_undefined_profile_are_not_registered(self):
        rows, registrations = numeric_interaction_candidates(self.TABLE, numeric_candidates(PROFILE_SPEC, 'zzz'), 'zzz')
        self.assertEqual((rows, registrations), ([], {}))


class UnstatedRuleTest(unittest.TestCase):
    def test_accumulate_without_operand_is_listed_as_unknown(self):
        items = numeric_candidates({'accumulateLengths': [4], 'lanes': 1})
        acc = pick(items, 'accumulate_length', length=4)
        self.assertEqual(len(acc), 1)
        self.assertTrue(all(v['state'] == 'unknown' for v in acc[0]['expectations'].values()))
        self.assertEqual(len(pick(items, 'continuous_input', length=4)), 2)

    def test_result_overflow_uses_result_format_bounds(self):
        spec = dict(operand=dict(width=8, signed=True), result=dict(width=16, signed=True),
                    overflowPolicy='saturate', operation='sum_of_products')
        above = pick(numeric_candidates(spec), 'overflow', name='result_above_max')[0]
        self.assertEqual(above['scope']['mathematicalValue'], 32768)
        self.assertEqual(above['expectations']['value']['value'], 32767)
        self.assertEqual(above['obligationRefs'], [])

    def test_result_overflow_without_policy_is_unknown(self):
        spec = dict(result=dict(width=8, signed=True))
        c = pick(numeric_candidates(spec), 'overflow', name='result_below_min')[0]
        self.assertEqual(c['expectations']['value']['state'], 'unknown')

    def test_operation_unstated_leaves_arithmetic_unknown(self):
        spec = dict(operand=dict(width=8, signed=True), result=dict(width=16, signed=True))
        items = numeric_candidates(spec)
        for kind in ('sign_combination', 'carry', 'accumulate_length', 'continuous_input'):
            for c in pick(items, kind):
                self.assertEqual(c['expectations']['value']['state'], 'unknown', kind)
                self.assertIsNone(c['expectations']['value']['value'])

    def test_pipeline_unstated_yields_unknown_combinations(self):
        items = numeric_candidates(dict(operand=dict(width=8, signed=True)))
        for kind in ('accept_stall', 'valid_flush', 'reset_output'):
            cands = pick(items, kind)
            self.assertEqual(len(cands), 4)
            self.assertEqual({(c['scope'][c['combination']['operands'][0]], c['scope'][c['combination']['operands'][1]])
                              for c in cands}, {(0, 0), (0, 1), (1, 0), (1, 1)})
            for c in cands:
                self.assertTrue(all(v['state'] == 'unknown' for v in c['expectations'].values()))
                self.assertEqual(c['explorationState'], 'unexplored')

    def test_pipeline_stated_rule_applies_only_to_triggering_combinations(self):
        spec = dict(pipeline=dict(stallRule=dict(hold=True, tag='held', valid='held')))
        stalls = pick(numeric_candidates(spec), 'accept_stall')
        self.assertEqual(len(stalls), 4)
        applied = [c for c in stalls if c['scope']['stall'] == 1]
        self.assertEqual(len(applied), 2)
        self.assertTrue(all(c['expectations']['hold']['value'] is True for c in applied))
        self.assertTrue(all(c['expectations']['exception']['state'] == 'unknown' for c in applied))
        for c in stalls:
            if c['scope']['stall'] == 0:
                self.assertTrue(all(v['state'] == 'unknown' for v in c['expectations'].values()))
                self.assertEqual(c['explorationState'], 'unexplored')


class CompletenessTest(unittest.TestCase):
    def test_inner_boundaries_are_enumerated(self):
        items = numeric_candidates(SPEC)
        self.assertEqual(len(pick(items, 'boundary_value', name='min_plus_one', value=-127)), 1)
        self.assertEqual(len(pick(items, 'boundary_value', name='max_minus_one', value=126)), 1)

    def test_unstated_dimensions_remain_unexplored_unknown(self):
        items = numeric_candidates(dict(operand=dict(width=8, signed=True)))
        placeholders = pick(items, 'unstated_dimension')
        self.assertEqual({c['scope']['dimension'] for c in placeholders},
                         {'result', 'accumulateLengths', 'rounding', 'lanes', 'float', 'errorBudget'})
        for c in placeholders:
            self.assertEqual(c['explorationState'], 'unexplored')
            self.assertTrue(all(v['state'] == 'unknown' for v in c['expectations'].values()))
            self.assertTrue(c['reason'])
        self.assertEqual(pick(items, 'unstated_dimension', dimension='operand'), [])

    def test_stated_dimensions_have_no_placeholder(self):
        dims = {c['scope']['dimension'] for c in pick(numeric_candidates(SPEC), 'unstated_dimension')}
        self.assertEqual(dims, {'float', 'errorBudget'})

    def test_out_of_scope_kind_must_be_known_and_generated(self):
        with self.assertRaises(ValueError):
            numeric_candidates(dict(SPEC, outOfScope=[dict(kind='bogus', reason='x')]))
        with self.assertRaises(ValueError):
            numeric_candidates(dict(operand=dict(width=8, signed=True), outOfScope=[dict(kind='rounding_tie', reason='x')]))

    def test_flush_and_reset_rules_apply_only_to_triggering_combinations(self):
        spec = dict(pipeline=dict(flushRule=dict(hold=False), resetRule=dict(tag='cleared')))
        items = numeric_candidates(spec)
        flush = pick(items, 'valid_flush', flush=1)
        self.assertTrue(flush and all(c['expectations']['hold']['value'] is False for c in flush))
        self.assertTrue(all(c['expectations']['hold']['state'] == 'unknown' for c in pick(items, 'valid_flush', flush=0)))
        reset = pick(items, 'reset_output', reset=1)
        self.assertTrue(reset and all(c['expectations']['tag']['value'] == 'cleared' for c in reset))
        self.assertTrue(all(c['expectations']['tag']['state'] == 'unknown'
                            for c in pick(items, 'reset_output', reset=0)))

    def test_interaction_rows_keep_obligation_refs(self):
        rows, _ = numeric_interaction_candidates('NUM-TABLE', numeric_candidates(PROFILE_SPEC, 'p'), 'p', 'v1')
        by_candidate = {r['candidateId']: r for r in rows}
        boundary = pick(numeric_candidates(PROFILE_SPEC, 'p'), 'boundary_value')
        self.assertEqual(by_candidate[boundary[0]['id']]['obligationRefs'], ['OB-1'])


if __name__ == '__main__':
    unittest.main()
