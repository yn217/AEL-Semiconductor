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
