from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bounded_solver import solve, SolverCache
from model_loader import load_solver_query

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
