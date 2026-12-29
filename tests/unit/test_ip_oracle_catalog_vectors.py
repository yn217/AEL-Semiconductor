import json
from pathlib import Path
import unittest

from sael.ai.ai_quality_ip_oracle import evaluate_catalog_vectors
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
        for key in ('AW-07', 'MS-07', 'NC-07'):
            self.assertEqual(rows[key]['status'], 'unknown')
        self.assertEqual(report['missingScenarios'], [])
        self.assertEqual(report['rtlExecution'], 'not_run')

    def test_async_sample_and_simultaneous_faults(self):
        vectors = json.loads((RESOURCE_ROOT / 'tests/contracts/ip-oracle-local-vectors.json').read_text(
            encoding='utf8'))['vectors']
        selected = [v for v in vectors if v['scenarioId'] in ('AF-03', 'AF-06')]
        selected[0]['expected']['sampleChangedBits'] = 1
        selected[1]['expected']['queue'] = [41, 42]
        self.assertEqual([r['status'] for r in evaluate_catalog_vectors(selected)['results']], ['fail', 'fail'])

    def test_fault_and_stale_source(self):
        vectors = json.loads((RESOURCE_ROOT / 'tests/contracts/ip-oracle-local-vectors.json').read_text(
            encoding='utf8'))['vectors']
        vectors[0]['expected']['rdData'] = 33
        vectors[1]['sourceDigest'] = 'stale'
        report = evaluate_catalog_vectors(vectors[:2])
        self.assertEqual([r['status'] for r in report['results']], ['fail', 'unknown'])
        with self.assertRaises(ValueError):
            evaluate_catalog_vectors([vectors[0], vectors[0]])
