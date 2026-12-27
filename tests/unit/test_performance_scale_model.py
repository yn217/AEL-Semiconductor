import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import model_loader as ml

GB = 1024 ** 3


def profile(**kw):
    p = {'id': 'p1', 'fixtureDigest': 'sha256:' + 'a' * 64,
         'hardware': {'cpuCores': 8, 'ramBytes': 32 * GB, 'storage': 'NVMe SSD'},
         'os': 'Windows 11', 'browser': 'Chromium 120', 'buildDigest': 'b1', 'cacheMode': 'cold',
         'operations': ['open'], 'repeatCount': 30, 'seed': 1}
    p.update(kw)
    return p


def doc():
    return {'version': '0.24-candidate', 'profiles': [profile()],
            'measurements': [{'operationId': 'open', 'elapsedMs': 12.5, 'result': 'ok', 'diagnostics': []}],
            'budgets': [{'scope': 'ui', 'metric': 'p95_ms', 'policy': 'fail', 'sourceRequirementRef': '05'}]}


class PerformanceScaleModel(unittest.TestCase):
    def test_valid_and_nulls(self):
        r = ml.load_performance_scale_candidate(doc())
        m = r['measurements'][0]
        self.assertIsNone(m['peakCoreRssBytes'])
        self.assertIsNone(m['peakBrowserMemoryBytes'])
        self.assertIsNone(m['transferredBytes'])
        self.assertIsNone(r['budgets'][0]['limit'])

    def test_targets(self):
        self.assertEqual(ml.P0_TARGETS['initial_interactive_p95_ms'], 1500)
        self.assertEqual(ml.P0_TARGETS['cached_select_to_counterpart_p95_ms'], 150)
        self.assertEqual(ml.P0_TARGETS['uncached_10k_line_open_p95_ms'], 500)
        self.assertEqual(ml.BASELINE_FIXTURE, {'requirements': 10000, 'links': 50000, 'rtlLines': 1000000})

    def test_rejections(self):
        mutations = [
            lambda d: d['profiles'][0].pop('seed'),
            lambda d: d['profiles'][0].update(cacheMode='mixed'),
            lambda d: d['profiles'][0].update(repeatCount=0),
            lambda d: d['profiles'][0].update(fixtureDigest='xyz'),
            lambda d: d['measurements'][0].update(elapsedMs=-1),
            lambda d: d['measurements'][0].update(peakCoreRssBytes=-5),
            lambda d: d['measurements'][0].update(extra=1),
            lambda d: d['measurements'][0].pop('result'),
            lambda d: d['budgets'][0].pop('sourceRequirementRef'),
            lambda d: d.update(version='9'),
            lambda d: d['profiles'].append(copy.deepcopy(d['profiles'][0])),
        ]
        for i, mutate in enumerate(mutations):
            d = doc()
            mutate(d)
            with self.subTest(i=i), self.assertRaises(ValueError):
                ml.load_performance_scale_candidate(d)

    def test_explicit_null_memory_ok(self):
        d = doc()
        d['measurements'][0]['peakBrowserMemoryBytes'] = None
        r = ml.load_performance_scale_candidate(d)
        self.assertIsNone(r['measurements'][0]['peakBrowserMemoryBytes'])

    def test_standard_environment(self):
        self.assertEqual(set(ml.standard_environment_check(profile()).values()), {'met'})
        r = ml.standard_environment_check(profile(hardware={'cpuCores': 4}, os='macOS', browser='Firefox'))
        self.assertEqual((r['cpuCores'], r['ramBytes'], r['os'], r['storage'], r['browser']),
                         ('unmet', 'unknown', 'unmet', 'unknown', 'unmet'))
        self.assertEqual(ml.standard_environment_check(profile(hardware={}))['cpuCores'], 'unknown')

    def test_differences(self):
        a = profile()
        self.assertEqual(ml.environment_differences(a, copy.deepcopy(a)), {})
        b = profile(cacheMode='warm', hardware={'cpuCores': 16, 'ramBytes': 32 * GB, 'storage': 'NVMe SSD'})
        self.assertEqual(set(ml.environment_differences(a, b)), {'cacheMode', 'hardware.cpuCores'})

    def test_profile_persist_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'profile.json'
            ml.save_benchmark_profile(path, profile())
            self.assertEqual(ml.load_benchmark_profile(path), profile())

    def test_profile_persist_rejects_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'profile.json'
            with self.assertRaises(ValueError):
                ml.save_benchmark_profile(path, profile(cacheMode='mixed'))
            self.assertFalse(path.exists())
            path.write_text('{"id": "p1"}', encoding='utf-8')
            with self.assertRaises(ValueError):
                ml.load_benchmark_profile(path)

    def test_compare_environment_reports_differences(self):
        same = ml.compare_environment(profile(), profile())
        self.assertTrue(same['comparable'])
        self.assertEqual(same['differences'], {})
        other = ml.compare_environment(profile(), profile(os='Linux', buildDigest='b2'))
        self.assertFalse(other['comparable'])
        self.assertEqual(set(other['differences']), {'os', 'buildDigest'})
        self.assertEqual(other['standardEnvironment']['os'], 'met')

    def test_initial_indexing_is_separate_and_unknown(self):
        self.assertEqual(ml.operation_goal_state('initial_indexing'),
                         {'operationId': 'initial_indexing', 'goalMs': None, 'state': 'unknown'})
        self.assertEqual(ml.operation_goal_state('open_10k_file')['goalMs'], 500)
        self.assertEqual(ml.operation_goal_state('select_counterpart')['goalMs'], 150)
        self.assertEqual(ml.operation_goal_state('initial_display')['goalMs'], 1500)
        self.assertEqual(ml.operation_goal_state('no_such_op')['state'], 'unknown')

    def test_plan_separates_initial_indexing(self):
        import performance_summary as ps
        plan = ps.p0_measurement_plan(fixture_digest='sha256:aa')
        self.assertNotIn('initial_indexing', [o['operationId'] for o in plan['operations']])
        self.assertEqual(plan['separateOperations'][0]['goalMs'], None)
        goalless = ps.summarize_trials([{'state': 'success', 'elapsedMs': 5, 'correctness': True}] * 30,
                                       required_count=30, goal_ms=None)
        self.assertEqual(goalless['verdict'], 'no_goal')


if __name__ == '__main__':
    unittest.main()
