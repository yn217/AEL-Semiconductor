import json
from pathlib import Path
import unittest

from sael.ai.ai_quality_ip_oracle import evaluate_catalog_vectors
from sael.project.resources import RESOURCE_ROOT


class CatalogVectors(unittest.TestCase):
    def test_source_pinned_local_controls(self):
        report = evaluate_catalog_vectors()
        rows = {r['scenarioId']: r for r in report['results']}
        self.assertEqual(set(rows), {f'SF-{i:02}' for i in range(1, 6)} | {'AF-01', 'AF-02'})
        self.assertTrue(all(r['localComparison']['status'] == 'pass' for r in rows.values()))
        self.assertEqual(rows['SF-02']['status'], 'unknown')
        self.assertEqual(rows['AF-01']['status'], 'unknown')
        self.assertEqual(len(report['missingScenarios']), 26)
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
