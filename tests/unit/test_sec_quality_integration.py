import unittest
import tempfile

import mutation_workbench as mutation
import source_map_projection as projection
import coverage_dashboard as dashboard
import evaluation_workbench as evaluation
from ai_task_planner import digest, canonical
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_source_coverage_ledger import scope, entry, unit


class SecQualityIntegrationTest(unittest.TestCase):
    def test_dashboard_quality_is_document_scoped_and_excludes_holdout(self):
        with tempfile.TemporaryDirectory() as root:
            db = evaluation.db_open(root)
            for partition, sha in [('DEV', 'a'*64), ('HOLDOUT', 'b'*64), ('TUNE', 'c'*64)]:
                dataset = dict(partition=partition, documents=[dict(sha256=sha)])
                did = digest(dataset)
                db.execute('INSERT INTO objects VALUES (?,?,?,?,?)', ('dataset', did, canonical(dataset), 'a', 'b'))
                report = dict(datasetId=did, status='COMPLETE', configuration=dict(variant='BASE'),
                              score=dict(metrics={}), criticalMisses=[], criticalUnresolved=[])
                db.execute('INSERT INTO objects VALUES (?,?,?,?,?)', ('report', digest(report), canonical(report), 'system', None))
            db.close()
            result = dashboard.quality_reports(root, dict(documents=[dict(sha256='a'*64)]))
            self.assertEqual(len(result['reports']), 1)
            self.assertEqual(result['reports'][0]['partition'], 'DEV')
            hidden = dashboard.quality_reports(root, dict(documents=[dict(sha256='b'*64)]))
            self.assertEqual(hidden['reports'], [])
            self.assertEqual(result['freshness'], 'NOT_REVALIDATED')

    def test_mutation_outcome_requires_matched_unique_findings(self):
        report = dict(score=dict(matchedPredictions=['P1', 'P2'], unresolvedPredictions=[]))
        run = dict(predictions=[dict(id='P1'), dict(id='P2'), dict(id='P3')])
        pair = dict(expectedRef='G1', predictionId='P1')
        mutation.validate_outcome_matches('PARTIAL', ['G1', 'G2'], [pair], report, run)
        with self.assertRaises(ValueError):
            mutation.validate_outcome_matches('KILLED', ['G1', 'G2'], [pair], report, run)
        with self.assertRaises(ValueError):
            mutation.validate_outcome_matches('KILLED', ['G1'], [dict(pair, predictionId='P3')], report, run)
        with self.assertRaises(ValueError):
            mutation.validate_outcome_matches('PARTIAL', ['G1', 'G2'], [pair, pair], report, run)

    def test_map_filter_and_reference_index_preserve_results(self):
        s = scope(units=[unit('P1')], entries=[entry('E1'), entry('E2', disp='NO_REQUIREMENT',
                  reason='reviewed', sourcePosition='p1', review='APPROVED')])
        s.update(storeVersion=98765, generation=1)
        first = projection.page(s, layer='L05', state='NO_REQUIREMENT')
        second = projection.page(s, first['mapSnapshotId'], layer='L05', state='NO_REQUIREMENT')
        self.assertEqual(first['items'], second['items'])
        self.assertEqual([r['id'] for r in second['items']], ['E2'])
        self.assertEqual(projection.page(s, source='missing')['total'], 0)
        self.assertEqual(projection.locate(s, 'E2', limit=1)['offset'], 1)
