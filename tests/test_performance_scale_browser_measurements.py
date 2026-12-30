import tests  # checkout bootstrap
import unittest

from sael.analysis.performance_browser_measurements import browser_measurements
from performance_scale import build_measurement


CONDITIONS = {'cold': dict(warmupCount=0, cacheClearMethod='fresh context'),
              'warm': dict(warmupCount=3, cacheClearMethod='same context')}


def trial(operation='selection_highlight', mode='warm', state='success', **extra):
    return dict(operationId=operation, cacheMode=mode, state=state, elapsedMs=10,
                correct=state == 'success', snapshotId='S', profileId='P', **extra)


def report(*trials):
    return dict(snapshotId='S', profileId='P', rawTrials=list(trials))


class BrowserMeasurementTests(unittest.TestCase):
    def test_separates_modes_and_keeps_failed_and_timeout_trials(self):
        data = [trial(mode='cold') for _ in range(30)]
        data += [trial() for _ in range(28)] + [trial(state='timeout'), trial(state='interrupted')]
        records = browser_measurements(report(*data), CONDITIONS)['records']
        self.assertEqual([r['mode'] for r in records], ['cold', 'warm'])
        self.assertEqual(records[0]['summary']['verdict'], 'no_goal')
        self.assertEqual(records[1]['failedCount'], 2)
        self.assertEqual(records[1]['summary']['verdict'], 'incomplete')
        self.assertEqual(len(records[1]['rawTrials']), 30)

    def test_p95_and_only_exact_10k_open_count_toward_p0(self):
        data = [dict(trial('open_10k_file'), elapsedMs=i) for i in range(1, 31)]
        data += [trial('open_file')]
        result = browser_measurements(report(*data), CONDITIONS)
        self.assertEqual(result['records'][0]['summary']['p95Ms'], 29)
        self.assertEqual(result['otherOperations'], ['open_file'])

    def test_unknown_mode_or_revision_and_unrecorded_preparation_rejected(self):
        for item in (trial(mode='unknown'), dict(trial(), snapshotId='other'), dict(trial(), profileId='other')):
            with self.subTest(item=item), self.assertRaises(ValueError):
                browser_measurements(report(item), CONDITIONS)
        with self.assertRaises(ValueError):
            browser_measurements(report(trial()), {})
        with self.assertRaises(ValueError):
            build_measurement('selection', 'warm', [trial(mode='cold')], warmup_count=0, cache_clear_method='none')


if __name__ == '__main__':
    unittest.main()
