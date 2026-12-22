from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from datapath_numeric_exploration import numeric_candidates, round_shift_nearest_even, coverage_summary

SPEC = dict(operand=dict(width=8, signed=True), result=dict(width=16, signed=True), accumulateLengths=[1, 4, 5],
            rounding=dict(shift=1, mode='nearest_even'), lanes=2, overflowPolicy='saturate',
            sourceAnchors=['A-1'], obligationMap={'boundary_value': ['OB-1'], 'rounding_tie': ['OB-2']},
            pipeline=dict(stallRule=dict(hold=True, tag='held', valid='held')))


def pick(items, kind, **scope):
    return [c for c in items if c['kind'] == kind and all(c['scope'].get(k) == v for k, v in scope.items())]


class NumericExplorationTest(unittest.TestCase):
    def test_nearest_even(self):  # NUM-D02
        self.assertEqual([round_shift_nearest_even(v, 1) for v in (3, 5, -3, -5)], [2, 2, -2, -2])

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

    def test_mask_lane(self):
        masks = {c['scope']['mask'] for c in pick(numeric_candidates(SPEC), 'mask_lane')}
        self.assertEqual(masks, {0, 1, 2, 3})

    def test_pipeline_channels_are_separate_and_unstated_unknown(self):  # NUM-D04
        items = numeric_candidates(SPEC)
        stall = pick(items, 'accept_stall')[0]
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


if __name__ == '__main__':
    unittest.main()
