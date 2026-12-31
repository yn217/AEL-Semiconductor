import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from sael.ai.ai_quality_ip_oracle import assess_catalog_observations, evaluate_catalog_vectors
from sael.project.resources import RESOURCE_ROOT


class CatalogVectors(unittest.TestCase):
    def test_source_pinned_local_controls(self):
        report = evaluate_catalog_vectors()
        rows = {r['scenarioId']: r for r in report['results']}
        self.assertEqual(len(rows), 33)
        self.assertTrue(all(r['localComparison']['status'] == 'pass' for key, r in rows.items()
                            if key not in {'AW-07', 'MS-07', 'NC-07'}))
        self.assertEqual(rows['SF-02']['status'], 'unknown')
        self.assertEqual(rows['AF-01']['status'], 'unknown')
        for key in ('AW-07', 'NC-07'):
            self.assertEqual(rows[key]['status'], 'unknown')
        for key in ('MS-02', 'MS-04', 'MS-05', 'MS-06', 'MS-07'):
            self.assertEqual(rows[key]['status'], 'pass')
        for key in ('AW-02', 'AW-03', 'AW-05', 'AW-06'):
            self.assertEqual(rows[key]['status'], 'pass')
        self.assertEqual(rows['MS-07']['additionalComparisons'][0]['status'], 'pass')
        self.assertEqual(report['missingScenarios'], [])
        self.assertEqual(report['rtlExecution'], 'not_run')

    def test_async_sample_and_simultaneous_faults(self):
        vectors = json.loads((RESOURCE_ROOT / 'tests/contracts/ip-oracle-local-vectors.json').read_text(
            encoding='utf8'))['vectors']
        selected = [v for v in vectors if v['scenarioId'] in ('AF-03', 'AF-06')]
        selected[0]['expected']['sampleChangedBits'] = 1
        selected[1]['expected']['queue'] = [41, 42]
        self.assertEqual([r['status'] for r in evaluate_catalog_vectors(selected)['results']], ['fail', 'fail'])

    def test_async_repeated_gray_values_do_not_establish_sample_order(self):
        from sael.verification.ip_oracle_contract import _async
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            _async(dict(sentGray=[0, 1, 3, 1, 0]),
                   dict(operation='receiver_sample', before=0, after=1))

    def test_mshr_pre_state_and_refill_faults(self):
        vectors = json.loads((RESOURCE_ROOT / 'tests/contracts/ip-oracle-local-vectors.json').read_text(
            encoding='utf8'))['vectors']
        selected = [v for v in vectors if v['scenarioId'] in ('MS-04', 'MS-05', 'MS-07')]
        selected[0]['expected']['entry']['waiters'] = [0]
        selected[1]['expected']['requestDecision'] = 'allocate'
        selected[2]['expected']['payload'] = [2, 0]
        self.assertEqual([r['status'] for r in evaluate_catalog_vectors(selected)['results']],
                         ['fail', 'fail', 'fail'])
        selected[2]['expected']['payload'] = [2, 99]
        selected[2]['additionalChecks'][0]['expected']['payload'] = [5, 0]
        self.assertEqual(evaluate_catalog_vectors(selected[2:])['results'][0]['status'], 'fail')

    def test_axi_routing_faults(self):
        vectors = json.loads((RESOURCE_ROOT / 'tests/contracts/ip-oracle-local-vectors.json').read_text(
            encoding='utf8'))['vectors']
        selected = [v for v in vectors if v['scenarioId'] in ('AW-02', 'AW-03', 'AW-05', 'AW-06')]
        selected[0]['additionalChecks'][0]['expected']['targetAwPayload'] = [0]
        selected[1]['additionalChecks'][0]['expected']['targetWValid'] = True
        selected[2]['additionalChecks'][0]['expected']['bValid'] = [False, True]
        selected[3]['additionalChecks'][0]['expected']['awReady'] = [True, False]
        self.assertEqual([r['status'] for r in evaluate_catalog_vectors(selected)['results']], ['fail'] * 4)

    def test_supplied_observations_are_pinned_and_complete(self):
        vectors = json.loads((RESOURCE_ROOT / 'tests/contracts/ip-oracle-local-vectors.json').read_text(
            encoding='utf8'))['vectors']
        vector = next(v for v in vectors if v['scenarioId'] == 'MS-07')
        args = dict(snapshot_id='S1', profile_id='default', source_digest_ref=vector['sourceDigest'])
        observations = [vector['expected'], vector['additionalChecks'][0]['expected']]
        assess = lambda obs, **kw: assess_catalog_observations('MS-07', obs, **(args | kw))
        self.assertEqual(assess(observations)['status'], 'pass')
        self.assertEqual(assess(observations[:1])['status'], 'unknown')
        self.assertEqual(assess(observations, source_digest_ref='stale')['status'], 'unknown')
        self.assertEqual(assess(observations, profile_id='other')['status'], 'unknown')
        bad = [observations[0], dict(observations[1], payload=[0])]
        self.assertEqual(assess(bad)['status'], 'fail')
        self.assertEqual(assess([observations[0], {}])['status'], 'unknown')

    def test_cli_assess_exit_codes(self):
        vectors = json.loads((RESOURCE_ROOT / 'tests/contracts/ip-oracle-local-vectors.json').read_text(
            encoding='utf8'))['vectors']
        vector = vectors[0]
        payload = dict(scenarioId=vector['scenarioId'], snapshotId='S1', profileId='default',
                       sourceDigest=vector['sourceDigest'], observations=[vector['expected']])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'input.json'
            for observations, code in (([vector['expected']], 0), ([dict(vector['expected'], rdData=99)], 1),
                                       ([{}], 2)):
                path.write_text(json.dumps(dict(payload, observations=observations)), encoding='utf8')
                run = subprocess.run([sys.executable, '-m', 'sael.ai.ai_quality_ip_oracle', 'assess', str(path)],
                                     capture_output=True, text=True, check=False)
                self.assertEqual(run.returncode, code, run.stderr)
                self.assertIn('status', json.loads(run.stdout))

    def test_cli_controls_preserves_unverified_scope(self):
        run = subprocess.run([sys.executable, '-m', 'sael.ai.ai_quality_ip_oracle', 'controls'],
                             capture_output=True, text=True, check=False)
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual(len(report['results']), 33)
        self.assertTrue(all(row['controlVerified'] for row in report['results']))
        self.assertTrue(any(row['status'] == 'unknown' for row in report['results']))
        self.assertEqual(report['rtlExecution'], 'not_run')

    def test_fault_and_stale_source(self):
        vectors = json.loads((RESOURCE_ROOT / 'tests/contracts/ip-oracle-local-vectors.json').read_text(
            encoding='utf8'))['vectors']
        vectors[0]['expected']['rdData'] = 33
        vectors[1]['sourceDigest'] = 'stale'
        report = evaluate_catalog_vectors(vectors[:2])
        self.assertEqual([r['status'] for r in report['results']], ['fail', 'unknown'])
        with self.assertRaises(ValueError):
            evaluate_catalog_vectors([vectors[0], vectors[0]])
