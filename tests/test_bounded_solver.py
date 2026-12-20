from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bounded_solver
from bounded_solver import solve
from expr_eval import evaluate_condition

X = dict(type='Int', min=0, max=7)


def task(kind, queries, **extra):
    return dict(id='T', kind=kind, variables={'x': X}, queries=queries, **extra)


class BoundedSolverTests(unittest.TestCase):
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
        for query in ('x + 1 < 4', 'y < 4', 'x'):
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
        with patch.object(bounded_solver, '_values', side_effect=AssertionError('materialized')):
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

    def test_input_digest_is_stable_and_changes_with_inputs(self):
        a, b = solve(task('gap', ['x < 3', 'x > 3'])), solve(task('gap', ['x < 3', 'x > 3']))
        self.assertEqual(a['inputDigest'], b['inputDigest'])
        self.assertNotEqual(a['inputDigest'], solve(task('gap', ['x < 3', 'x > 4']))['inputDigest'])


if __name__ == '__main__':
    unittest.main()
