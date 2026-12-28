"""Regression cases for source binding and denominator integrity."""
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import document_structure
import spec_inventory
import extraction_perspectives
import perspective_workbench
import source_coverage_ledger as coverage


class SourceBoundaryTest(unittest.TestCase):
    def test_identical_bytes_do_not_replace_another_document_manifest(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source.md'
            source.write_text('# Reset\nReset blocks writes.\n', encoding='utf8')
            out = root / 'structures'
            a = document_structure.decompose(source, document_id='D1', revision_id='R1', out_dir=out)
            b = document_structure.decompose(source, document_id='D2', revision_id='R1', out_dir=out)
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            paths = [document_structure.existing_manifest_path(out, d, 'R1', digest) for d in ('D1', 'D2')]
            self.assertNotEqual(*paths)
            self.assertEqual([json.loads(p.read_text(encoding='utf8'))['documentId'] for p in paths], ['D1', 'D2'])
            document_structure.publish_manifest(out, a, 'FINAL')
            with self.assertRaisesRegex(ValueError, 'Conflicting'):
                document_structure.publish_manifest(out, dict(b, documentId='D1', elements=[]), 'FINAL')
            self.assertEqual(json.loads(paths[0].read_text(encoding='utf8'))['elements'], a['elements'])

    def test_inventory_rejects_changed_source_after_parsing(self):
        with TemporaryDirectory() as tmp:
            (Path(tmp) / 'spec.md').write_text('hello\n', encoding='utf8')
            with patch.object(spec_inventory, 'checked_hash', side_effect=[('a' * 64, 6), ('b' * 64, 6)]):
                result = spec_inventory.inspect(tmp, 'spec.md')
            self.assertEqual(result['status'], 'STALE')
            self.assertIn('CHANGED_DURING_READ', [d['code'] for d in result['diagnostics']])

    def test_missing_unit_prevents_fixed_denominator(self):
        scope = dict(coverageScopeId='C', projectId='P', snapshotId='S', profileId='P',
                     inventoryDigest='I', decompositionDigest='D', policyVersion='1', denominatorState='FIXED',
                     documents=[dict(sourceId='D', registration='REGISTERED', expectedUnitCount=2)],
                     units=[dict(sourceId='D', unitRef='U', kind='page', decomposition='COMPLETE', elementCount=0)],
                     entries=[])
        result = coverage.aggregate(scope)
        self.assertEqual(result['scope']['denominatorState'], 'PROVISIONAL')
        self.assertEqual(result['documentsWithUnitCountMismatch'], ['D'])
        self.assertIn(dict(ref='D', category='DOCUMENT_UNIT_COUNT_MISMATCH', expected=2, observed=1),
                      coverage.find_unprocessed(scope)['items'])
        self.assertEqual(coverage.ratio(19999, 20000, 'FIXED', 'D')['percent'], 99.99)

    def test_import_cannot_approve_its_own_candidate(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript(perspective_workbench.SCHEMA)
        scope = dict(coverageScopeId='S', generation=1,
                     entries=[dict(occurrenceId='O', sourceId='D', processingRole='PRIMARY')])
        result = dict(scopeId='S', occurrenceId='O', perspectiveId='PER-001', perspectiveRevision=1,
                      inputDigest='hash', processingState='COMPLETE', disposition='EXTRACTED',
                      requirementRefs=['R'], sourceEvidence=[dict(quote='read', locatorRef='L')], reviewState='APPROVED')
        with self.assertRaisesRegex(ValueError, 'independent human review'):
            perspective_workbench.import_results(db, scope, extraction_perspectives.common_library(), [result],
                                                 dict(O=dict(hash='hash', text='read')))
        self.assertEqual(db.execute('SELECT COUNT(*) FROM results').fetchone()[0], 0)

    def test_text_evidence_cannot_be_verified_without_text(self):
        result = dict(occurrenceId='O', perspectiveId='PER-001', perspectiveRevision=1, inputDigest='hash',
                      processingState='COMPLETE', disposition='EXTRACTED', requirementRefs=['R'],
                      sourceEvidence=[dict(quote='read', locatorRef='L')], reviewState='PENDING')
        checked = extraction_perspectives.check_results(
            'S', [dict(occurrenceId='O', role='PRIMARY')], extraction_perspectives.common_library(), [result],
            input_digests={'O': 'hash'}, source_texts={'O': None})
        self.assertIn('source_text_unavailable', checked['invalid'][0]['errors'])


if __name__ == '__main__':
    unittest.main()
