"""Independent bounded fixtures for docs/96 benchmark qualification."""
import tests  # checkout bootstrap
import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from sael.analysis.performance_benchmark import BASE_FIXTURE, OPERATIONS, assess_p0
from sael.analysis.performance_scale import build_measurement, save_measurement_report


def fixture():
    identity = dict(snapshotId='S', profileId='P', fixtureDigest='F', buildDigest='B')
    env = dict(cpuCount=8, ramBytes=32 * 2**30, storage='SSD', browser='Chromium 120',
               os='Linux', buildDigest='B')
    profile = dict(identity, fixtureCounts=BASE_FIXTURE.copy(), environment=env,
                   oracleRef='oracle', reproductionRef='steps', evidenceRef='run-log')
    records = []
    for metric, mode, elapsed in (('initial_display', 'cold', 1500), ('selection', 'warm', 150),
                                  ('open', 'cold', 500)):
        trials = [dict(identity, operationId=OPERATIONS[metric], state='success', elapsedMs=elapsed,
                       correctness=True, cacheMode=mode) for _ in range(30)]
        records.append(build_measurement(metric, mode, trials, warmup_count=0,
                                         cache_clear_method='recorded procedure', environment=env))
    return profile, records


class BenchmarkQualificationTests(unittest.TestCase):
    def test_qualified_thresholds_and_recomputed_statistics(self):
        profile, records = fixture()
        self.assertEqual(assess_p0(profile, records)['verdict'], 'pass')
        records[1]['rawTrials'][0]['state'] = 'timeout'
        records[1]['summary']['verdict'] = 'pass'
        result = assess_p0(profile, records)
        self.assertEqual(result['verdict'], 'unknown')
        self.assertIsNone(result['operations']['selection']['summary']['p95Ms'])
        self.assertEqual(result['operations']['selection']['summary']['counts']['timeout'], 1)

    def test_scope_fixture_environment_and_oracle_are_required(self):
        for field, value in (('profileId', 'other'), ('fixtureDigest', 'other'), ('buildDigest', 'other')):
            profile, records = fixture()
            records[0][field] = value
            self.assertEqual(assess_p0(profile, records)['verdict'], 'unknown')
        for field in ('oracleRef', 'reproductionRef', 'evidenceRef', 'fixtureCounts'):
            profile, records = fixture()
            profile.pop(field)
            self.assertEqual(assess_p0(profile, records)['verdict'], 'unknown')
        profile, records = fixture()
        profile['environment'] = dict(profile['environment'], cpuCount=4)
        self.assertEqual(assess_p0(profile, records)['verdict'], 'unknown')

    def test_wrong_operation_and_mixed_trial_scopes_are_unqualified(self):
        profile, records = fixture()
        records[2]['rawTrials'][0]['operationId'] = 'open_file'
        self.assertEqual(assess_p0(profile, records)['verdict'], 'unknown')
        profile, records = fixture()
        records[2]['rawTrials'][0]['snapshotId'] = 'old'
        self.assertEqual(assess_p0(profile, records)['verdict'], 'unknown')
        with self.assertRaises(ValueError):
            build_measurement('open', 'cold', records[2]['rawTrials'], warmup_count=0,
                              cache_clear_method='fresh')

    def test_measured_failure_and_missing_measurement_are_distinct(self):
        profile, records = fixture()
        for trial in records[2]['rawTrials']:
            trial['elapsedMs'] = 501
        self.assertEqual(assess_p0(profile, records)['verdict'], 'fail')
        self.assertEqual(assess_p0(profile, [])['verdict'], 'unknown')

    def test_report_persists_profile_and_unknown_resource_measurements(self):
        profile, records = fixture()
        self.assertIsNone(records[0]['resources']['peakBrowserMemoryBytes']['max'])
        with TemporaryDirectory() as folder:
            path = save_measurement_report(Path(folder) / 'report.json', records, fixture_digest='F',
                                           benchmark_profile=profile)
            report = json.loads(path.read_text('utf-8'))
            self.assertEqual(report['benchmarkProfile']['oracleRef'], 'oracle')
            self.assertEqual(report['assessment']['verdict'], 'pass')
            with self.assertRaises(ValueError):
                save_measurement_report(path, records, fixture_digest='other', benchmark_profile=profile)


if __name__ == '__main__':
    unittest.main()
