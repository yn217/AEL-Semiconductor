from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from extraction_compare import (build_scope, check_guards, common_guard_conflict, compare_one_to_many, compare_many_to_one,
                                compare_pair, comparison_state, find_candidates, metrics)


def item(i, guard, action=None, **kw):
    return dict(id=i, guard=guard, action={'write_accept': 1} if action is None else action, **kw)


class ExtractionCompareTest(unittest.TestCase):
    def test_group_does_not_equate_different_unformalized_constraints(self):
        left = item('A', 'wr', unformalized='unless reset')
        right = item('B', 'wr', unformalized='unless timeout')
        result = compare_one_to_many(left, [right])
        self.assertEqual(result['status'], 'DIFFERENT')
        self.assertIn('DIF-015', result['differences'])

    def test_and_order_is_structural_and_reordering_is_not_hidden_difference(self):
        r = compare_pair(item('A', 'a && b'), item('B', 'b && a'))
        self.assertEqual(r['differences'], ['DIF-001'])
        r = compare_pair(item('A', '!(!a || !b)'), item('B', 'a && b'))
        self.assertEqual(r['differences'], ['DIF-002'])

    def test_reset_guard_difference_has_counterexample_without_declaring_error(self):
        a = item('A', '!full && !reset && wr_req')
        b = item('B', '!full && wr_req')
        r = compare_pair(a, b)
        self.assertEqual(r['differences'], ['DIF-006'])
        self.assertEqual(r['direction'], 'RIGHT_GUARD_BROADER')
        self.assertEqual(r['formalCheck']['counterexample'], dict(full=0, reset=1, wr_req=1))
        self.assertEqual(r['reviewState'], 'PENDING')
        swapped = compare_pair(b, a)
        self.assertEqual(swapped['differences'], ['DIF-007'])

    def test_guard_difference_is_distinct_from_action_conflict(self):
        same_guard = compare_pair(item('A', 'x', dict(acc=1)), item('B', 'x', dict(acc=0)))
        self.assertEqual(same_guard['differences'], ['DIF-008'])
        disjoint = common_guard_conflict(item('A', 'x', dict(acc=1)), item('B', '!x', dict(acc=0)))
        self.assertEqual(disjoint['status'], 'UNSAT')
        r = compare_pair(item('A', 'x', dict(acc=1)), item('B', '!x', dict(acc=0)))
        self.assertNotIn('DIF-008', r['differences'])

    def test_unspecified_is_not_zero(self):
        r = compare_pair(item('A', 'x', dict(acc=0)), item('B', 'x', dict(acc=0, hold=1)))
        self.assertIn('DIF-015', r['differences'])
        r = compare_pair(item('A', 'x', dict(p='HOLD')), item('B', 'x', dict(p='PROHIBIT')))
        self.assertIn('DIF-008', r['differences'])

    def test_vacuous_assumptions_do_not_give_equivalence(self):
        r = check_guards('a', 'b', ['c', '!c'])
        self.assertEqual(r['status'], 'VACUOUS')
        r = check_guards('a && !a', 'b && !b')
        self.assertEqual(r['status'], 'VACUOUS')
        self.assertIn('DIF-015', compare_pair(item('A', 'a', {}), item('B', 'b', {}), ['c', '!c'])['differences'])
        self.assertEqual(check_guards('a', 'b', ['a == 1'])['status'], 'UNSUPPORTED')

    def test_assumption_can_make_difference_disappear_and_is_recorded(self):
        r = check_guards('a && !reset', 'a', ['!reset'])
        self.assertEqual(r['status'], 'EQUIVALENT')
        self.assertEqual(r['assumptions'], ['!reset'])

    def test_unsupported_and_oversized_are_not_equal(self):
        self.assertEqual(check_guards('a | b', 'a | b')['status'], 'UNSUPPORTED')
        self.assertEqual(check_guards("a == 4'bx", 'a')['status'], 'UNSUPPORTED')
        wide = ' && '.join('s%d' % i for i in range(17))
        self.assertEqual(check_guards(wide, wide)['status'], 'UNSUPPORTED')

    def test_timing_numeric_evidence_origin_negation(self):
        base = item('A', 'x', timing=dict(min=2, max=4, clock='clk'), numeric=dict(signed=True, width=8),
                    evidence=['E1'], origin='AI-A')
        other = dict(base, id='B', timing=dict(min=0, max=4, clock='clk'), numeric=dict(signed=False, width=8),
                     evidence=['E2'], origin='AI-B', negated=True)
        r = compare_pair(base, other)
        self.assertEqual(r['differences'], ['DIF-009', 'DIF-011', 'DIF-012', 'DIF-013', 'DIF-014'])

    def test_one_to_two_decomposition_and_missing_wraparound(self):
        a = item('A', 'wr && !last || wr && last', dict(ptr='UPDATE'))
        b1 = item('B1', 'wr && !last', dict(ptr='UPDATE'))
        b2 = item('B2', 'wr && last', dict(ptr='UPDATE'))
        ok = compare_one_to_many(a, [b1, b2])
        self.assertEqual(ok['status'], 'DECOMPOSITION_CANDIDATE')
        self.assertEqual(ok['differences'], ['DIF-005'])
        gap = compare_one_to_many(a, [b1])
        self.assertEqual(gap['status'], 'DIFFERENT')
        self.assertEqual(gap['uncoveredCounterexample'], dict(last=1, wr=1))
        bad = compare_one_to_many(a, [b1, dict(b2, action=dict(ptr='HOLD'))])
        self.assertIn('DIF-008', bad['differences'])
        self.assertEqual(bad['actionMismatch'], ['B2'])

    def test_group_check_preserves_timing_and_rejects_vacuous_parts(self):
        a = item('A', 'wr', timing={'min': 2, 'max': 4})
        b1 = item('B1', 'wr && last', timing={'min': 2, 'max': 4})
        b2 = item('B2', 'wr && !last', timing={'max': 4})
        r = compare_one_to_many(a, [b1, b2])
        self.assertEqual(r['status'], 'DIFFERENT')
        self.assertIn('DIF-009', r['differences'])
        self.assertEqual(compare_many_to_one([b1, b2], a)['relation'], 'N_TO_ONE')
        self.assertEqual(compare_one_to_many(a, [b1], ['x', '!x'])['status'], 'VACUOUS')
        self.assertEqual(compare_one_to_many(a, [dict(b1, guard='x && !x')])['status'], 'UNRESOLVED')
        self.assertEqual(compare_one_to_many(a, [dict(b1, guard='x == 1')])['status'], 'UNSUPPORTED')

    def test_typed_values_and_unformalized_text_are_preserved(self):
        r = compare_pair(item('A', 'x', {'a': True}, unformalized='unless reset'),
                         item('B', 'x', {'a': 1}, unformalized=''))
        self.assertIn('DIF-008', r['differences'])
        self.assertIn('DIF-015', r['differences'])
        self.assertEqual(common_guard_conflict(item('A', 'x'), item('B', 'x'), ['a', '!a'])['status'], 'VACUOUS')

    def test_candidates_do_not_cross_obligations(self):
        a = item('A', 'x', sourceRange='s', obligations=['O1'])
        b = item('B', 'x', sourceRange='s', obligations=['O2'])
        self.assertEqual(find_candidates([a], [b], ['O1', 'O2'])['pairs'], [])

    def test_changed_action_target_remains_comparison_candidate(self):
        a = dict(id='A', sourceRange='S', obligations=['O1'], action={'write_ptr': 1})
        b = dict(id='B', sourceRange='S', obligations=['O1'], action={'read_ptr': 1})
        result = find_candidates([a], [b], ['O1'])
        self.assertEqual(result['pairs'], [('A', 'B')])

    def test_scope_excludes_unreturned_partial_unassigned_and_stale(self):
        meta = dict(snapshot='S1', sourceRevision='r1', viewRevision='v1', contract='c1')
        ps = dict(O1='RETURNED', O2='RETURNED', O3='PARTIAL', O4='OUT_OF_ASSIGNMENT')
        qs = dict(O1='RETURNED', O3='RETURNED', O4='RETURNED', O5='RETURNED')
        scope = build_scope(meta, ['O1', 'O2', 'O3', 'O4', 'O5'], ps, qs)
        self.assertEqual(scope['comparable'], ['O1'])
        self.assertEqual(scope['excluded']['O2'], dict(A='RETURNED', B='NOT_RETURNED'))
        self.assertEqual(scope['excluded']['O3']['A'], 'PARTIAL')
        newer = build_scope(dict(meta, sourceRevision='r2'), ['O1'], ps, qs)
        self.assertNotEqual(scope['scopeDigest'], newer['scopeDigest'])
        cmp_ = dict(scopeDigest=scope['scopeDigest'], state='PROPOSED')
        self.assertEqual(comparison_state(cmp_, scope['scopeDigest']), 'PROPOSED')
        self.assertEqual(comparison_state(cmp_, newer['scopeDigest']), 'STALE')

    def test_candidates_one_sided_only_inside_comparable_and_truncation_is_unresolved(self):
        lefts = [item('A1', 'x', sourceRange='s1', obligations=['O1']),
                 item('A2', 'y', sourceRange='s2', obligations=['O1']),
                 item('A3', 'y', dict(q=1), sourceRange='s9', obligations=['O2'])]
        rights = [item('B1', 'x', sourceRange='s1', obligations=['O1']),
                  item('B2', 'z', dict(q=1), sourceRange='s7', obligations=['O3'])]
        r = find_candidates(lefts, rights, ['O1'])
        self.assertEqual(r['status'], 'COMPLETE')
        self.assertEqual(r['pairs'], [('A1', 'B1')])
        self.assertEqual([x['ref'] for x in r['leftOnly']], ['A2'])
        self.assertEqual(r['rightOnly'], [])
        many = [item('A%d' % i, 'x', sourceRange='s', obligations=['O1']) for i in range(3)]
        t = find_candidates(many, [item('B', 'x', sourceRange='s', obligations=['O1'])], ['O1'], limit=2)
        self.assertEqual(t['status'], 'SEARCH_INCOMPLETE')
        self.assertEqual([x['state'] for x in t['leftOnly']], ['UNRESOLVED'])

    def test_zero_denominator_is_null(self):
        self.assertIsNone(metrics(dict(comparable=0, compared=0))['comparableCoverage'])
        self.assertEqual(metrics(dict(comparable=4, compared=1))['comparableCoverage'], 0.25)


if __name__ == '__main__':
    unittest.main()
