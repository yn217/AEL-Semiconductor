from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import bounded_solver
from bounded_solver import solve, reach, SolverCache
from expr_eval import evaluate_condition

X = dict(type='Int', min=0, max=7)


def task(kind, queries, **extra):
    return dict(id='T', kind=kind, variables={'x': X}, queries=queries, **extra)


class BoundedSolverTests(unittest.TestCase):
    def test_reach_target_scan_can_be_canceled(self):
        calls = []
        def cancel():
            calls.append(True)
            return len(calls) >= 3
        model = dict(id='R', states={'n': dict(type='Bool')}, initial=['n == n'],
                     transition=['n == n'], target='n', bound=0)
        result = reach(model, cancel=cancel)
        self.assertEqual(result['status'], 'canceled')
        self.assertEqual(result['exploredThrough'], -1)

    def test_acceptance_vectors_sol_d01_to_d04(self):
        self.assertEqual(solve(task('overlap', ['x < 4', 'x >= 4']))['status'], 'unsat')  # D02: no overlap
        self.assertEqual(solve(task('gap', ['x < 4', 'x >= 4']))['status'], 'unsat')      # D02: no hole
        gap = solve(task('gap', ['x < 3', 'x > 3']))                                       # D03: hole at 3
        self.assertEqual((gap['status'], gap['witness']), ('sat', dict(x=3)))
        self.assertEqual(solve(task('inclusion', ['x < 2', 'x < 4']))['status'], 'unsat')  # D04: directional
        self.assertEqual(solve(task('inclusion', ['x < 4', 'x < 2']))['witness'], dict(x=2))
        contradictory = solve(task('gap', ['x < 4', 'x >= 4'],
                                   assumptions=[dict(id='A1', expr='x > 9', reviewState='approved')]))
        self.assertEqual((contradictory['status'], contradictory['assumptionStatus']), ('unsat', 'inconsistent'))
        self.assertIn('EMPTY_LEGAL_REGION', [d['code'] for d in contradictory['diagnostics']])  # D01: not a PASS

    def test_results_match_a_brute_force_oracle_and_witnesses_re_evaluate(self):
        for a in range(0, 9):
            for b in range(0, 9):
                p, q = f'x < {a}', f'x >= {b}'
                points = range(8)
                oracle = {'overlap': any(i < a and i >= b for i in points),
                          'gap': any(not (i < a or i >= b) for i in points),
                          'equivalence': any((i < a) != (i >= b) for i in points)}
                for kind, expected in oracle.items():
                    got = solve(task(kind, [p, q]))
                    self.assertEqual(got['status'], 'sat' if expected else 'unsat', (kind, a, b))
                    if expected:
                        bind = dict(x=dict(type='Int', value=got['witness']['x']))
                        flags = [evaluate_condition(t, bind)['value']['value'] for t in (p, q)]
                        self.assertTrue({'overlap': all(flags), 'gap': not any(flags),
                                         'equivalence': flags[0] != flags[1]}[kind])

    def test_unapproved_assumptions_are_not_used(self):
        for state in ('candidate', 'proposed', None):
            got = solve(task('satisfiability', ['x < 4'], assumptions=[dict(id='A', expr='x > 9', reviewState=state)]))
            self.assertEqual(got['status'], 'sat')
            self.assertEqual(got['usedAssumptions'], [])
            self.assertIn('ASSUMPTION_UNAPPROVED', [d['code'] for d in got['diagnostics']])

    def test_undecided_evaluations_are_unknown_never_unsat(self):
        for query in ('x << 1 < 4', 'y < 4', 'x'):
            got = solve(task('satisfiability', [query]))
            self.assertEqual(got['status'], 'unknown', query)
            self.assertIn('UNDECIDED', [d['code'] for d in got['diagnostics']])
        # An undecided legal-region predicate must not look like an empty (inconsistent) region.
        got = solve(task('satisfiability', ['x < 4'], domain=['y < 1']))
        self.assertEqual((got['status'], got['assumptionStatus']), ('unknown', 'unknown'))
        # A satisfying point found before an undecided one still wins; scope stays bounded.
        self.assertEqual(solve(task('satisfiability', ['x < 4']))['scope'], 'bounded')

    def test_budget_exhaustion_is_timeout_not_unsat(self):
        big = dict(id='T', kind='satisfiability', variables={'x': dict(type='Int', min=0, max=10**6)},
                   queries=['x < 0'], maxAssignments=1000)
        got = solve(big)
        self.assertEqual((got['status'], got['assumptionStatus']), ('timeout', 'unknown'))
        self.assertIn('SEARCH_SPACE_LIMIT', [d['code'] for d in got['diagnostics']])
        # A huge domain is rejected from its arithmetic size, before any value list is built.
        with patch.object(bounded_solver, '_combinations', side_effect=AssertionError('enumerated')):
            huge = solve(dict(id='T', kind='satisfiability', variables={'x': dict(type='Int', min=0, max=10**12)},
                              queries=['x < 0'], maxAssignments=10))
        self.assertEqual(huge['status'], 'timeout')
        self.assertEqual(huge['searchSpace'], 10**12 + 1)
        clock = iter([0.0, 0.0] + [100.0] * 50)
        with patch.object(bounded_solver.time, 'monotonic', lambda: next(clock)):
            slow = solve(dict(task('satisfiability', ['x < 0']), timeoutMs=10))
        self.assertEqual(slow['status'], 'timeout')
        self.assertNotEqual(slow['status'], 'unsat')

    def test_bits_bool_and_invalid_tasks(self):
        bits = dict(id='T', kind='satisfiability', variables={'b': dict(type='Bits', width=4)},
                    queries=["b == 4'hA"])
        self.assertEqual(solve(bits)['witness'], dict(b='1010'))
        flag = dict(id='T', kind='overlap', variables={'f': dict(type='Bool'), 'g': dict(type='Bool')},
                    queries=['f && g', '!f'])
        self.assertEqual(solve(flag)['status'], 'unsat')
        for bad in (dict(kind='sat'), dict(kind='overlap', queries=['x < 1']), dict(kind='inclusion', queries=['a', 'b', 'c'])):
            with self.assertRaises(ValueError):
                solve(dict(dict(id='T', variables={'x': X}, queries=[]), **bad))
        with self.assertRaises(ValueError):
            solve(dict(id='T', kind='satisfiability', variables={'x': dict(type='Real')}, queries=['x']))
        with self.assertRaises(ValueError):
            solve(dict(id='T', kind='satisfiability', variables={'b': dict(type='Bits', width=40)}, queries=['b']))

    def test_repeated_undecided_diagnostics_are_bounded(self):
        diagnostics = []
        for _ in range(100):
            self.assertIsNone(bounded_solver._truth('missing == 0', {}, diagnostics))
        self.assertEqual(len(diagnostics), 65)
        self.assertEqual(diagnostics[-1]['code'], 'DIAGNOSTICS_TRUNCATED')

    def test_large_domain_is_lazy_and_first_witness_is_available(self):
        wide = dict(id='large', kind='satisfiability', variables={'x': dict(type='Int', min=0, max=10**12)},
                    queries=['x == 0'], maxAssignments=10**12 + 1, timeoutMs=1000)
        result = solve(wide)
        self.assertEqual((result['status'], result['witness'], result['scanned']), ('sat', {'x': 0}, 1))

    def test_input_digest_is_stable_and_changes_with_inputs(self):
        a, b = solve(task('gap', ['x < 3', 'x > 3'])), solve(task('gap', ['x < 3', 'x > 3']))
        self.assertEqual(a['inputDigest'], b['inputDigest'])
        self.assertNotEqual(a['inputDigest'], solve(task('gap', ['x < 3', 'x > 4']))['inputDigest'])


def edges_text(edges):
    return ' || '.join(f'(n == {a} && next_n == {b})' for a, b in edges) or '(n == 0 && n == 1)'


def chain(bound, target='n == 3', init='n == 0', edges=((0, 1), (1, 2), (2, 3)), **extra):
    return dict(id='R', states={'n': dict(type='Int', min=0, max=5)}, initial=[init],
                transition=[edges_text(edges)], target=target, bound=bound, **extra)


class BoundedReachabilityTests(unittest.TestCase):
    def test_sol_d05_unreached_at_k2_reached_at_k3_with_a_checkable_path(self):
        two, three = reach(chain(2)), reach(chain(3))
        self.assertEqual((two['status'], two['scope']), ('unsat', 'bounded'))
        self.assertEqual((three['status'], three['length']), ('sat', 3))
        self.assertEqual([w['n'] for w in three['witness']], [0, 1, 2, 3])
        # The witness is re-checked against the stated model, not just returned.
        edges = {(0, 1), (1, 2), (2, 3)}
        pairs = list(zip(three['witness'], three['witness'][1:]))
        self.assertTrue(all((a['n'], b['n']) in edges for a, b in pairs))
        self.assertEqual(reach(chain(5))['length'], 3)  # a path shorter than k is not missed

    def test_sol_d06_initial_state_that_is_the_target_is_reached_at_k0(self):
        got = reach(chain(0, target='n == 0'))
        self.assertEqual((got['status'], got['length'], got['witness']), ('sat', 0, [dict(n=0)]))
        self.assertEqual(reach(chain(0))['status'], 'unsat')  # k=0 and target not initial

    def test_results_match_a_breadth_first_oracle_on_small_graphs(self):
        import random
        rng = random.Random(7)
        for _ in range(40):
            edges = {(rng.randrange(5), rng.randrange(5)) for _ in range(rng.randrange(0, 8))}
            target = rng.randrange(5)
            dist = {0: 0}
            frontier = [0]
            while frontier:
                nxt = []
                for a in frontier:
                    for x, y in edges:
                        if x == a and y not in dist:
                            dist[y] = dist[a] + 1
                            nxt.append(y)
                frontier = nxt
            for k in range(0, 6):
                got = reach(chain(k, target=f'n == {target}', edges=sorted(edges)))
                expected = target in dist and dist[target] <= k
                self.assertEqual(got['status'], 'sat' if expected else 'unsat', (sorted(edges), target, k))
                if expected:
                    self.assertEqual(got['length'], dist[target])

    def test_inputs_choose_the_transition_and_undecided_models_are_unknown(self):
        model = dict(id='R', states={'n': dict(type='Int', min=0, max=2)}, inputs={'go': dict(type='Bool')},
                     initial=['n == 0'], transition=['go && n == 0 && next_n == 2'], target='n == 2', bound=1)
        self.assertEqual(reach(model)['status'], 'sat')
        model['transition'] = ['!go && n == 0 && next_n == 2 && go']
        self.assertEqual(reach(model)['status'], 'unsat')
        arithmetic = chain(3)
        arithmetic['transition'] = ['next_n == n << 1']  # shift is outside the evaluator: undecided, not unreachable
        got = reach(arithmetic)
        self.assertEqual(got['status'], 'unknown')
        self.assertIn('UNDECIDED', [d['code'] for d in got['diagnostics']])

    def test_budget_assumptions_and_invalid_models(self):
        big = chain(3)
        big['states'] = {'n': dict(type='Int', min=0, max=10**6)}
        self.assertEqual(reach(dict(big, maxAssignments=100))['status'], 'timeout')
        blocked = chain(3, assumptions=[dict(id='A', expr='next_n != 2', reviewState='approved')])
        self.assertEqual(reach(blocked)['status'], 'unsat')
        ignored = chain(3, assumptions=[dict(id='A', expr='next_n != 2', reviewState='candidate')])
        self.assertEqual(reach(ignored)['status'], 'sat')
        self.assertIn('ASSUMPTION_UNAPPROVED', [d['code'] for d in reach(ignored)['diagnostics']])
        for bad in (dict(bound=-1), dict(bound=65), dict(bound=True), dict(states={})):
            with self.assertRaises(ValueError):
                reach(dict(chain(3), **bad))
        with self.assertRaises(ValueError):
            reach(dict(chain(3), inputs={'n': dict(type='Bool')}))  # names must not collide
        for reserved in ({'states': {'n': dict(type='Int', min=0, max=1), 'next_n': dict(type='Int', min=0, max=1)}},
                         {'inputs': {'next_n': dict(type='Bool')}}):
            with self.assertRaises(ValueError):
                reach(dict(chain(3), **reserved))  # next_* would be overwritten by the next-state binding

    def test_undefined_initial_or_transition_does_not_start_and_is_not_completed(self):
        for key, code in (('initial', 'INITIAL_STATE_UNDEFINED'), ('transition', 'TRANSITION_UNDEFINED')):
            for bad in ([], None):
                model = chain(3)
                if bad is None:
                    del model[key]
                else:
                    model[key] = bad
                got = reach(model)
                self.assertEqual((got['status'], got['started']), ('unknown', False), (key, bad))
                self.assertIn(code, [d['code'] for d in got['diagnostics']])

    def test_initial_set_empty_by_predicate_is_unknown_not_unsat(self):
        empty = reach(dict(chain(3), initial=['n == 99']))
        self.assertEqual(empty['status'], 'unknown')
        self.assertIn('INITIAL_SET_EMPTY', [d['code'] for d in empty['diagnostics']])
        self.assertEqual(reach(chain(3))['status'], 'sat')

    def test_contradictory_approved_assumptions_are_unknown_not_unsat(self):
        model = dict(chain(3), assumptions=[dict(id='A', expr='n == 1', reviewState='approved'),
                                            dict(id='B', expr='n == 2', reviewState='approved')],
                     assumptionRefs=['A', 'B'])
        got = reach(model)
        self.assertEqual((got['status'], got['assumptionStatus']), ('unknown', 'inconsistent'))
        self.assertIn('ASSUMPTION_NOT_CONSISTENT', [d['code'] for d in got['diagnostics']])
        # no transitions needed at k=0, but an undefined initial set still blocks even there
        self.assertEqual(reach(dict(chain(0, target='n == 0'), transition=[]))['status'], 'sat')
        self.assertEqual(reach(dict(chain(0, target='n == 0'), initial=[]))['status'], 'unknown')
        self.assertEqual(reach(dict(chain(2), target=''))['status'], 'unknown')

    def test_transition_model_metadata_is_kept_and_multiple_domains_are_unsupported(self):
        got = reach(chain(3, domainRef='D1', sourceLayer='spec', assumptionRefs=['A1'],
                          assumptions=[dict(id='A1', expr='n >= 0', reviewState='approved')]))
        self.assertEqual((got['status'], got['domainRef'], got['sourceLayer'], got['assumptionRefs']),
                         ('sat', 'D1', 'spec', ['A1']))
        self.assertEqual(reach(chain(3, domainRef=['D1', 'D2']))['status'], 'unsupported')

    def test_initial_state_enumeration_obeys_deadline(self):
        model = dict(id='large', states={'x': dict(type='Int', min=0, max=10**12)},
                     initial=['x == 0'], target='x == 1', bound=0,
                     maxAssignments=10**12 + 1, timeoutMs=0)
        result = reach(model)
        self.assertEqual(result['status'], 'timeout')
        self.assertIn('TIMEOUT', [d['code'] for d in result['diagnostics']])

    def test_a_huge_state_space_is_limited_even_at_bound_zero(self):
        wide = dict(id='R', states={'a': dict(type='Int', min=0, max=3000), 'b': dict(type='Int', min=0, max=3000)},
                    initial=['a == 0'], transition=['a == 0'], target='a == 1', bound=0, timeoutMs=500)
        with patch.object(bounded_solver, '_combinations', side_effect=AssertionError('enumerated')):
            got = reach(wide)
        self.assertEqual(got['status'], 'timeout')
        self.assertIn('SEARCH_SPACE_LIMIT', [d['code'] for d in got['diagnostics']])
        self.assertEqual(got['stateSpace'], 3001 * 3001)


class SolverCacheTests(unittest.TestCase):
    def setUp(self):
        self.task = dict(task('gap', ['x < 3', 'x > 3']), snapshotId='S1', profileId='default')

    def test_sol_d08_results_are_reused_only_for_the_same_snapshot_profile_version_and_input(self):
        cache, calls = SolverCache(), []

        def counting(t):
            calls.append(t['snapshotId'])
            return solve(t)

        first = cache.solve(self.task, counting)
        again = cache.solve(self.task, counting)
        self.assertEqual((first['cached'], again['cached'], len(calls)), (False, True, 1))
        self.assertEqual(again['witness'], first['witness'])
        for change in (dict(snapshotId='S2'), dict(profileId='other'), dict(queries=['x < 3', 'x > 4']),
                       dict(maxAssignments=999)):
            self.assertFalse(cache.solve(dict(self.task, **change), counting)['cached'], change)
        with patch.object(bounded_solver, 'SOLVER_VERSION', 'enum-2'):
            self.assertIsNone(cache.get(self.task))  # another solver version is never served

    def test_timeout_and_unknown_are_never_cached_and_stale_entries_can_be_dropped(self):
        cache = SolverCache()
        slow = dict(self.task, maxAssignments=1)
        self.assertEqual(cache.solve(slow)['status'], 'timeout')
        self.assertIsNone(cache.get(slow))
        self.assertFalse(cache.solve(slow)['cached'])
        unknown = dict(self.task, queries=['x << 1 < 3', 'x > 3'])
        self.assertEqual(cache.solve(unknown)['status'], 'unknown')
        self.assertIsNone(cache.get(unknown))
        cache.solve(self.task)
        cache.solve(dict(self.task, snapshotId='S2'))
        self.assertEqual(cache.invalidate(snapshot_id='S1'), 1)
        self.assertIsNone(cache.get(self.task))
        self.assertIsNotNone(cache.get(dict(self.task, snapshotId='S2')))

    def test_callers_cannot_corrupt_stored_results(self):
        cache = SolverCache()
        first = cache.solve(self.task)
        first['witness']['evil'] = 1
        first['diagnostics'].append('X')
        first['usedAssumptions'].append('X')
        second = cache.solve(self.task)
        self.assertEqual(second['witness'], dict(x=3))
        self.assertEqual((second['diagnostics'], second['usedAssumptions']), ([], []))
        second['witness']['evil'] = 2
        self.assertEqual(cache.get(self.task)['witness'], dict(x=3))

    def test_tasks_without_snapshot_or_profile_are_refused_and_the_cache_is_bounded(self):
        cache = SolverCache(max_entries=2)
        with self.assertRaises(ValueError):
            cache.solve(task('gap', ['x < 3', 'x > 3']))
        for n in range(4):
            cache.solve(dict(self.task, queries=[f'x < {n}', 'x > 6']))
        self.assertEqual(len(cache._items), 2)


if __name__ == '__main__':
    unittest.main()
