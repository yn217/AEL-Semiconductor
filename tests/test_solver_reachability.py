from pathlib import Path
import sys
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from bounded_solver import solve, reach
import solver_reachability as sr
from test_bounded_solver import chain, task


def keyed(t, **extra):
    return dict(t, snapshotId='S1', profileId='P1', **extra)


SLOW = dict(id='L', kind='satisfiability', maxAssignments=10 ** 12, timeoutMs=60000,
            variables={'a': dict(type='Bits', width=16), 'b': dict(type='Bits', width=16)}, queries=['false'])


class WitnessTests(unittest.TestCase):
    def test_reach_witness_becomes_labelled_time_series_in_separate_lane(self):
        m = chain(3)
        table = sr.witness_table(m, reach(m))
        self.assertEqual((table['lane'], table['origin'], table['simulated'], table['evidence']),
                         ('solver_witness', 'solver', False, False))
        self.assertEqual([r['n'] for r in table['rows']], [0, 1, 2, 3])
        self.assertEqual([r['time'] for r in table['rows']], [0, 1, 2, 3])

    def test_solve_witness_and_no_witness(self):
        t = task('gap', ['x < 3', 'x > 3'])
        self.assertEqual(sr.witness_table(t, solve(t))['rows'], [dict(time=0, x=3)])
        u = task('overlap', ['x < 4', 'x >= 4'])
        self.assertIsNone(sr.witness_table(u, solve(u)))

    def test_valid_witness_passes_and_tampered_becomes_error(self):
        t = task('gap', ['x < 3', 'x > 3'])
        r = solve(t)
        self.assertEqual(sr.validate_witness(t, r)['status'], 'sat')
        for bad in (dict(x=2), dict(x=99), dict(x=True), {}):
            got = sr.validate_witness(t, dict(r, witness=bad))
            self.assertEqual(got['status'], 'error', bad)
            self.assertIn('WITNESS_MODEL_MISMATCH', [d['code'] for d in got['diagnostics']])

    def test_tampered_reach_path_is_error(self):
        m = chain(3)
        r = reach(m)
        self.assertEqual(sr.validate_witness(m, r)['status'], 'sat')
        for path in ([dict(n=0), dict(n=2), dict(n=3)], [dict(n=1), dict(n=2), dict(n=3)],
                     [dict(n=0), dict(n=1)], []):
            self.assertEqual(sr.validate_witness(m, dict(r, witness=path))['status'], 'error', path)

    def test_assumption_violation_in_witness_is_error(self):
        t = task('satisfiability', ['x < 8'], assumptions=[dict(id='A', expr='x > 5', reviewState='approved')])
        r = solve(t)
        self.assertEqual(sr.validate_witness(t, r)['status'], 'sat')
        self.assertEqual(sr.validate_witness(t, dict(r, witness=dict(x=1)))['status'], 'error')


class CacheTests(unittest.TestCase):
    def test_key_has_all_components_and_changes_with_each(self):
        base = keyed(task('gap', ['x < 3', 'x > 3']), bound=2,
                     assumptions=[dict(id='A', expr='x < 7', reviewState='approved')])
        key = sr.cache_key(base)
        self.assertEqual(len(key), 8)
        variants = [dict(base, snapshotId='S2'), dict(base, profileId='P2'), dict(base, modelDigest='m'),
                    dict(base, assumptions=[dict(id='A', expr='x < 6', reviewState='approved')]),
                    dict(base, queries=['x < 3', 'x > 4']), dict(base, bound=3)]
        for v in variants:
            self.assertNotEqual(sr.cache_key(v), key)
        self.assertNotEqual(sr.cache_key(base, 'enum-2'), key)
        with self.assertRaises(ValueError):
            sr.cache_key(task('gap', ['x < 3']))

    def test_hit_miss_and_isolation(self):
        cache, t = sr.ReachabilityCache(), keyed(task('gap', ['x < 3', 'x > 3']))
        self.assertIsNone(cache.get(t))
        self.assertTrue(cache.put(t, solve(t)))
        self.assertEqual(cache.get(t)['status'], 'sat')
        self.assertIsNone(cache.get(dict(t, snapshotId='S2')))
        self.assertIsNone(cache.get(dict(t, profileId='P2')))
        self.assertEqual(cache.invalidate('S1'), 1)

    def test_timeout_unknown_error_canceled_are_never_cached(self):
        cache = sr.ReachabilityCache()
        t = keyed(task('overlap', ['x < 4', 'x >= 4'], maxAssignments=2))
        r = solve(t)
        self.assertEqual(r['status'], 'timeout')
        for status in ('timeout', 'unknown', 'error', 'canceled', 'unsupported'):
            self.assertFalse(cache.put(t, dict(r, status=status)))
        self.assertIsNone(cache.get(t))
        self.assertTrue(cache.put(t, dict(r, status='unsat')))

    def test_other_solver_version_not_stored(self):
        cache, t = sr.ReachabilityCache(), keyed(task('gap', ['x < 3', 'x > 3']))
        self.assertFalse(cache.put(t, dict(solve(t), solverVersion='other')))


class ExclusionTests(unittest.TestCase):
    def test_unreachable_is_review_required_candidate_only(self):
        m = chain(2)
        c = sr.exclusion_candidate(m, reach(m))
        self.assertEqual((c['requiresHumanReview'], c['excluded'], c['reviewState'], c['scope']),
                         (True, False, 'pending', 'bounded'))
        self.assertIsNone(sr.exclusion_candidate(chain(3), reach(chain(3))))
        self.assertIsNone(sr.exclusion_candidate(m, dict(reach(m), status='unknown')))
        self.assertIsNone(sr.exclusion_candidate(m, dict(reach(m), status='timeout')))


class WorkerTests(unittest.TestCase):
    def test_completes_normally(self):
        got = sr.run_cancellable('solve', task('gap', ['x < 3', 'x > 3']))
        self.assertEqual((got['status'], got['witness']), ('sat', dict(x=3)))

    def test_cancel_stops_worker_and_saves_partial(self):
        slow = keyed(SLOW)
        cache, flag = sr.ReachabilityCache(), threading.Event()
        threading.Timer(1.5, flag.set).start()
        started = time.monotonic()
        got = sr.run_cancellable('solve', slow, cancel=flag.is_set, cache=cache)
        self.assertLess(time.monotonic() - started, 20)
        self.assertEqual((got['status'], got['partial'], got['workerStopped']), ('canceled', True, True))
        self.assertIsNone(got['witness'])
        self.assertEqual(len(cache.partials), 1)
        self.assertIsNone(cache.get(slow))

    def test_hard_timeout_is_not_unsat(self):
        got = sr.run_cancellable('solve', SLOW, hard_timeout_s=1.0)
        self.assertEqual((got['status'], got['workerStopped']), ('timeout', True))


if __name__ == '__main__':
    unittest.main()
