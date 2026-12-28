import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from performance_summary import summarize_trials


class PerformanceSummaryTests(unittest.TestCase):
    def test_scale_summary_requires_explicit_correctness(self):
        from workbench_scale import summarize
        self.assertEqual(summarize([1, 2])['assessment']['counts']['unverified'], 2)
        checked = summarize([1, 2], correctness_verified=True)['assessment']
        self.assertEqual(checked['counts']['success'], 2)
        self.assertEqual(checked['p95Ms'], 2)
        self.assertEqual(checked['verdict'], 'no_goal')

    def test_nearest_rank_and_goal(self):
        trials = [dict(state='success', elapsedMs=i, correctness=True) for i in range(1, 31)]
        result = summarize_trials(trials, required_count=30, goal_ms=29)
        self.assertEqual((result['p50Ms'], result['p95Ms'], result['p99Ms']), (15, 29, 30))
        self.assertEqual(result['verdict'], 'pass')
        self.assertEqual(summarize_trials(trials, required_count=30, goal_ms=28)['verdict'], 'fail')

    def test_failed_missing_and_unverified_trials_cannot_pass(self):
        trials = [dict(state='success', elapsedMs=1, correctness=True),
                  dict(state='timeout'), dict(state='success', elapsedMs=0)]
        result = summarize_trials(trials, required_count=30, goal_ms=150)
        self.assertEqual(result['verdict'], 'incomplete')
        self.assertEqual(result['counts']['unverified'], 1)
        self.assertEqual(result['counts']['timeout'], 1)
        self.assertIsNone(result['p95Ms'])
        self.assertEqual(result['verifiedSuccessStatistics']['p95Ms'], 1)
        self.assertEqual(summarize_trials([], required_count=30)['verdict'], 'not_measured')

    def test_invalid_measurements(self):
        for elapsed in (-1, float('nan'), float('inf'), True):
            with self.subTest(elapsed=elapsed), self.assertRaises(ValueError):
                summarize_trials([dict(state='success', elapsedMs=elapsed)], required_count=1)
        with self.assertRaises(ValueError):
            summarize_trials([dict(state='timeout')] * 2, required_count=1)


if __name__ == '__main__':
    unittest.main()
