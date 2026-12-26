from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bounded_solver import solve, SolverCache
from model_loader import load_solver_query
from solver_target import classify_expression, classify_task, classify_variable, solve_in_scope


def target_task(queries, variables=None, **extra):
    return dict(id='T', kind='satisfiability', variables=variables or dict(x=dict(type='Int', min=0, max=7)),
                queries=queries, **extra)


class TargetTests(unittest.TestCase):
    def test_explicit_four_state_or_unknown_signedness_is_not_enumerated(self):
        for declaration, code in ((dict(type='Bits', width=4, state='four'), 'FOUR_STATE'),
                                  (dict(type='Bits', width=4, fourState=True), 'FOUR_STATE'),
                                  (dict(type='Bits', width=4, signed='false'), 'SIGNEDNESS_UNKNOWN')):
            self.assertEqual(classify_variable(declaration)[0]['code'], code)
            result = solve_in_scope(target_task(['v == 1'], dict(v=declaration)))
            self.assertNotIn(result['status'], ('sat', 'unsat'))

    def test_supported_bool_bits_and_int_are_solved(self):
        variables = dict(b=dict(type='Bool'), v=dict(type='Bits', width=4), x=dict(type='Int', min=0, max=7))
        self.assertEqual(classify_variable(variables['v']), [])
        result = solve_in_scope(target_task(['x >= 4 && b'], variables))
        self.assertEqual(result['status'], 'sat')

    def test_unsupported_operations_are_not_binarized(self):
        for text, code in [('$random == 1', 'DYNAMIC_FUNCTION'), ('f(x) > 2', 'DYNAMIC_FUNCTION'),
                           ('x + 1 > 3', 'UNSUPPORTED_OPERATION'), ('x === 1', 'UNSUPPORTED_OPERATION')]:
            found = classify_expression(text, dict(x=dict(type='Int', min=0, max=7)))
            self.assertEqual(found['status'], 'unsupported', text)
            self.assertEqual(found['issues'][0]['code'], code, text)
            result = solve_in_scope(target_task([text]))
            self.assertEqual(result['status'], 'unsupported')
            self.assertIsNone(result['witness'])

    def test_four_state_is_unsupported(self):
        variables = dict(v=dict(type='Bits', width=4))
        self.assertEqual(classify_expression("v == 4'b01x1", variables)['issues'][0]['code'], 'FOUR_STATE')
        self.assertEqual(solve_in_scope(target_task(["v == 4'b01x1"], variables))['status'], 'unsupported')
        self.assertEqual(classify_variable(dict(type='Logic'))[0]['code'], 'FOUR_STATE')

    def test_unknown_widths_types_and_references_are_unknown(self):
        self.assertEqual(classify_variable(dict(type='Bits'))[0]['status'], 'unknown')
        self.assertEqual(classify_variable(dict(type='Bits', width=0))[0]['status'], 'unknown')
        self.assertEqual(classify_variable(dict(type='Bits', width=17))[0]['status'], 'unsupported')
        self.assertEqual(classify_variable(dict(type='Int', min=3, max=1))[0]['status'], 'unknown')
        self.assertEqual(classify_variable(dict())[0]['status'], 'unknown')
        self.assertEqual(solve_in_scope(target_task(['y == 1']))['status'], 'unknown')

    def test_unapproved_assumptions_are_excluded_and_not_classified(self):
        assumptions = [dict(id='A1', expr='$urandom == 1', reviewState='candidate')]
        found = classify_task(target_task(['x < 4'],assumptions=assumptions))
        self.assertEqual(found['status'], 'supported')
        self.assertEqual(found['excludedAssumptions'], ['A1'])

    def test_unsupported_takes_precedence_over_unknown_and_bad_kind_is_rejected(self):
        found = classify_task(target_task(['y == 1','x + 1 > 2']))
        self.assertEqual(found['status'], 'unsupported')
        with self.assertRaises(ValueError):
            solve_in_scope(dict(target_task(['x < 4']), kind='nonsense'))


X = dict(type='Int', min=0, max=7)


def task(kind, queries, **extra):
    return dict(id='T', kind=kind, snapshotId='S', profileId='P', variables={'x': X}, queries=queries, **extra)


def codes(result):
    return [d['code'] for d in result['diagnostics']]


class QueryCompositionTests(unittest.TestCase):
    def test_contradictory_assumption_blocks_downstream_coverage(self):
        bad = [dict(id='A', expr='x > 9', reviewState='approved')]
        for kind, q in (('gap', ['x < 4', 'x >= 4']), ('overlap', ['x < 4', 'x >= 4']), ('gap', [])):
            got = solve(task(kind, q, assumptions=bad))
            self.assertEqual((got['status'], got['assumptionStatus']), ('unsat', 'inconsistent'))
            self.assertFalse(got['downstreamCoverageAllowed'])
            self.assertIn('EMPTY_LEGAL_REGION', codes(got))
        self.assertTrue(solve(task('gap', ['x < 4', 'x >= 4']))['downstreamCoverageAllowed'])

    def test_empty_rule_set_or_is_false_so_gap_is_the_whole_region(self):
        got = solve(task('gap', [], domain=['x >= 5']))
        self.assertEqual((got['status'], got['witness']), ('sat', dict(x=5)))

    def test_overlap_is_pairwise_over_three_rules(self):
        got = solve(task('overlap', ['x < 2', 'x > 5', 'x == 1 || x == 6']))
        self.assertEqual(got['status'], 'sat')
        self.assertIn(got['witness']['x'], (1, 6))
        self.assertEqual(solve(task('overlap', ['x < 2', 'x > 5', 'x == 3']))['status'], 'unsat')

    def test_domain_and_approved_assumptions_restrict_the_region_only(self):
        self.assertEqual(solve(task('gap', ['x < 3', 'x > 3']))['witness'], dict(x=3))
        self.assertEqual(solve(task('gap', ['x < 3', 'x > 3'], domain=['x != 3']))['status'], 'unsat')
        got = solve(task('gap', ['x < 3', 'x > 3'], assumptions=[dict(id='A', expr='x != 3', reviewState='approved')]))
        self.assertEqual(got['status'], 'unsat')
        self.assertIn('inside', got['regionNote'])
        self.assertEqual(got['scope'], 'bounded')

    def test_equivalence_and_inclusion_are_xor_and_directional(self):
        self.assertEqual(solve(task('equivalence', ['x < 4', '!(x >= 4)']))['status'], 'unsat')
        self.assertEqual(solve(task('equivalence', ['x < 4', 'x < 3']))['witness'], dict(x=3))
        self.assertEqual(solve(task('inclusion', ['x < 2', 'x < 4']))['status'], 'unsat')
        self.assertEqual(solve(task('inclusion', ['x < 4', 'x < 2']))['witness'], dict(x=2))

    def test_expectation_conflict_needs_same_observation_type_and_time(self):
        def exp(value, obs='rd_data', typ='Int', time=0):
            return dict(observation=obs, type=typ, time=time, value=value)
        conds = ['x < 4', 'x > 2']
        got = solve(task('expectation_conflict', conds, expectations=[exp(1), exp(2)]))
        self.assertEqual((got['status'], got['witness']['x']), ('sat', 3))
        same = solve(task('expectation_conflict', conds, expectations=[exp(1), exp(1)]))
        self.assertEqual(same['status'], 'unknown')
        self.assertIn('NO_COMPARABLE_EXPECTATIONS', codes(same))
        for other in (exp(2, obs='wr_data'), exp(2, typ='Bool'), exp(2, time=1)):
            got = solve(task('expectation_conflict', conds, expectations=[exp(1), other]))
            self.assertEqual(got['status'], 'unknown')
            self.assertIn('EXPECTATION_NOT_COMPARABLE', codes(got))
        missing = solve(task('expectation_conflict', conds, expectations=[exp(1), dict(value=2)]))
        self.assertEqual(missing['status'], 'unknown')
        disjoint = solve(task('expectation_conflict', ['x < 2', 'x > 5'], expectations=[exp(1), exp(2)]))
        self.assertEqual(disjoint['status'], 'unsat')
        with self.assertRaises(ValueError):
            solve(task('expectation_conflict', conds))

    def test_undecided_never_becomes_unsat(self):
        got = solve(task('gap', ['y < 1']))
        self.assertEqual(got['status'], 'unknown')
        self.assertFalse(got['downstreamCoverageAllowed'])

    def test_profile_and_snapshot_differences_do_not_share_cache(self):
        cache, base = SolverCache(), task('gap', ['x < 3', 'x > 3'])
        self.assertFalse(cache.solve(base)['cached'])
        self.assertTrue(cache.solve(deepcopy(base))['cached'])
        self.assertFalse(cache.solve(dict(base, profileId='Q'))['cached'])
        self.assertFalse(cache.solve(dict(base, snapshotId='S2'))['cached'])


class CandidateSchemaTests(unittest.TestCase):
    def test_valid_candidates_load(self):
        load_solver_query(task('gap', []))
        load_solver_query(task('expectation_conflict', ['x < 4', 'x > 2'],
                               expectations=[dict(observation='o', type='Int', time=0, value=1)] * 2))

    def test_invalid_candidates_are_rejected(self):
        good = task('overlap', ['x < 4', 'x > 2'])
        bad = [dict(good, kind='reachability'), dict(good, queries=['x < 4']),
               dict(good, snapshotId=''), dict(good, extra=1),
               {k: v for k, v in good.items() if k != 'profileId'},
               dict(good, variables={'x': dict(type='Real')}),
               dict(good, variables={'b': dict(type='Bits', width=40)}),
               dict(good, kind='expectation_conflict'),
               dict(good, kind='expectation_conflict', expectations=[dict(value=1)]),
               dict(good, kind='inclusion', queries=['a', 'b', 'c']),
               dict(good, kind='satisfiability', queries=['a', 'b'])]
        for item in bad:
            with self.assertRaises(ValueError, msg=item):
                load_solver_query(item)


if __name__ == '__main__':
    unittest.main()
