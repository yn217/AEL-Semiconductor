import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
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


if __name__ == '__main__':
    unittest.main()
