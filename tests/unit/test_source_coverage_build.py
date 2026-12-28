import tempfile
import unittest
from pathlib import Path

from document_structure import decompose
from spec_inventory import inspect
from source_identity import SourceLedger, manifest_digest
from source_identity_import import structure_elements
from source_coverage_build import build, identity_map
from source_coverage_ledger import aggregate


class SourceCoverageBuildTest(unittest.TestCase):
    def test_structure_kinds_and_unknown_regions_are_display_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'spec.md'
            path.write_text('# FIFO\n\n| A | B |\n| --- | --- |\n| 0 | 1 |\n', encoding='utf8')
            doc = inspect(root, path.name)
            manifest = decompose(path, document_id=doc['documentId'], revision_id=doc['revisionId'],
                                 expected_hash=doc['sha256'])
            elements = manifest['elements']
            ids = {e['localId']: dict(sourceId='S-' + e['localId'], occurrenceId='O-' + e['localId']) for e in elements}
            sample = next(e for e in elements if e['kind'] == 'TABLE_CELL')
            elements.append(dict(sample, localId='unknown-test', kind='UNKNOWN_REGION', reason='IMAGE_UNRECOGNIZED'))
            result = build(dict(documents=[doc]), {doc['documentId']: manifest}, {doc['documentId']: ids},
                           scope_id='scope', project='project', snapshot='snapshot', profile='profile')
            self.assertIn('TABLE_CELL', {e['kind'] for e in result['entries']})
            self.assertIn('TABLE_ROW', {e['kind'] for u in result['units'] for e in u['displayElements']})
            self.assertEqual(result['units'][0]['unknownRegions'][0]['reason'], 'IMAGE_UNRECOGNIZED')
            self.assertNotIn('UNKNOWN_REGION', {e['kind'] for e in result['entries']})

    def test_markdown_identity_and_missing_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'spec.md'
            source.write_text('# FIFO\n\nEmpty blocks reads.\n', encoding='utf8')
            doc = inspect(root, source.name)
            manifest = decompose(source, document_id=doc['documentId'], revision_id=doc['revisionId'],
                                 expected_hash=doc['sha256'])
            elements = structure_elements(manifest)
            store = SourceLedger(root / 'identity.sqlite')
            try:
                revision = (doc['revisionId'], manifest_digest(elements))
                preview = store.preview(doc['documentId'], revision, elements, doc['sha256'])
                store.commit(preview, elements, doc['sha256'])
                ids = identity_map(store.db, doc, manifest)
                args = dict(scope_id='scope', project='project', snapshot='snapshot', profile='profile')
                inventory = dict(documents=[doc])
                scope = build(inventory, {doc['documentId']: manifest}, {doc['documentId']: ids}, **args)
                self.assertTrue(scope['entries'])
                self.assertTrue(all(e['processingState'] == 'PENDING' for e in scope['entries']))
                self.assertEqual(scope['units'][0]['decomposition'], 'COMPLETE')
                self.assertEqual(aggregate(scope)['scope']['denominatorState'], 'PROVISIONAL')
                missing = build(inventory, {doc['documentId']: manifest}, {}, **args)
                self.assertEqual(missing['units'][0]['decomposition'], 'PARTIAL')
                inventory['unresolvedReferences'] = [dict(fromDocumentId=doc['documentId'], referenceText='missing.pdf')]
                unresolved = build(inventory, {doc['documentId']: manifest}, {doc['documentId']: ids}, **args)
                self.assertTrue(unresolved['documents'][0]['unresolvedReferences'])
                self.assertTrue(aggregate(unresolved)['documentInventory']['unresolvedReferences'])
                with self.assertRaises(ValueError):
                    build(dict(inventory, snapshotId='other'), {}, {}, **args)
            finally:
                store.close()
