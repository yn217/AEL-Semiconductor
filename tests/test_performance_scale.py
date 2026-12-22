import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from performance_scale import build_measurement, group_by_condition


def ok(n=30):
    return [dict(state='success', elapsedMs=i, correctness=True) for i in range(1, n + 1)]


class PerformanceScaleTests(unittest.TestCase):
    def build(self, trials=None, **kw):
        args = dict(warmup_count=3, cache_clear_method='restart browser profile', goal_ms=29)
        args.update(kw)
        return build_measurement('selection', 'warm', ok() if trials is None else trials, **args)

    def test_normal_record(self):
        r = self.build(environment=dict(os='Windows 10'))
        self.assertEqual(r['summary']['p95Ms'], 29)
        self.assertEqual((r['summary']['p50Ms'], r['summary']['maxMs']), (15, 30))
        self.assertEqual((r['summary']['verdict'], r['failedCount']), ('pass', 0))
        self.assertEqual(len(r['rawTrials']), 30)
        self.assertEqual((r['warmupCount'], r['endEvent']), (3, 'opposite_highlight_for_correct_token'))

    def test_failures_not_hidden(self):
        r = self.build(ok(29) + [dict(state='timeout')])
        self.assertEqual((r['failedCount'], r['summary']['verdict']), (1, 'incomplete'))
        self.assertEqual(len(r['rawTrials']), 30)

    def test_fewer_than_30_incomplete_and_empty_not_measured(self):
        self.assertEqual(self.build(ok(10))['summary']['verdict'], 'incomplete')
        self.assertEqual(self.build([])['summary']['verdict'], 'not_measured')

    def test_missing_environment_flagged(self):
        self.assertFalse(self.build()['environmentRecorded'])

    def test_requires_warmup_and_cache_clear(self):
        for kw in (dict(warmup_count=None), dict(warmup_count=-1), dict(cache_clear_method=' ')):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.build(**kw)

    def test_rejects_mixed_modes_and_unknown_inputs(self):
        with self.assertRaises(ValueError):
            self.build(ok(2) + [dict(state='success', elapsedMs=1, correctness=True, mode='cold')])
        with self.assertRaises(ValueError):
            build_measurement('bogus', 'warm', [], warmup_count=0, cache_clear_method='x')
        with self.assertRaises(ValueError):
            build_measurement('open', 'hot', [], warmup_count=0, cache_clear_method='x')

    def test_group_keeps_cold_warm_separate(self):
        cold = build_measurement('open', 'cold', ok(), warmup_count=0, cache_clear_method='drop cache')
        warm = build_measurement('open', 'warm', ok(), warmup_count=3, cache_clear_method='none')
        self.assertEqual(len(group_by_condition([cold, warm])), 2)
        with self.assertRaises(ValueError):
            group_by_condition([cold, cold])


if __name__ == '__main__':
    unittest.main()
