import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest

from document_structure import decompose
from extraction_perspectives import common_library
from perspective_workbench import SCHEMA, import_results
from source_identity import SourceLedger, manifest_digest
from source_identity_import import structure_elements
from spec_inventory import inspect


class ImageEvidenceTest(unittest.TestCase):
    def test_verified_image_and_location_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = b'<svg xmlns="http://www.w3.org/2000/svg"><rect width="2" height="2"/></svg>'
            (root / 'diagram.svg').write_bytes(image)
            source = root / 'spec.md'
            source.write_text('# FIFO\n\n![Timing](diagram.svg)\n', encoding='utf8')
            doc = inspect(root, source.name)
            manifest = decompose(source, document_id=doc['documentId'], revision_id=doc['revisionId'])
            elements = structure_elements(manifest)
            ledger = SourceLedger(root / 'identity.db')
            db = sqlite3.connect(':memory:')
            try:
                rev = (doc['revisionId'], manifest_digest(elements))
                ledger.commit(ledger.preview(doc['documentId'], rev, elements, doc['sha256']),
                              elements, doc['sha256'])
                oid, image_hash, locator = ledger.db.execute(
                    "SELECT o.occurrence_id,m.image_hash,o.locator FROM occurrences o "
                    "JOIN occurrence_media m ON m.occurrence_id=o.occurrence_id").fetchone()
                import json
                self.assertEqual(image_hash, hashlib.sha256(image).hexdigest())
                loc = json.loads(locator)
                scope = dict(coverageScopeId='S', generation=1,
                             entries=[dict(occurrenceId=oid, sourceId=oid, processingRole='PRIMARY')])
                binding = {oid: dict(hash=image_hash, text='', image=dict(hash=image_hash, locator=loc, occurrenceId=oid))}
                result = dict(scopeId='S', occurrenceId=oid, perspectiveId='PER-001', perspectiveRevision=1,
                              inputDigest=image_hash, processingState='COMPLETE', disposition='EXTRACTED',
                              requirementRefs=['REQ'], reviewState='PENDING',
                              sourceEvidence=[dict(imageHash=image_hash, locatorRef=oid, locator=loc)])
                db.executescript(SCHEMA)
                for evidence in (dict(result['sourceEvidence'][0], imageHash='bad'),
                                 dict(result['sourceEvidence'][0], locatorRef='other'),
                                 dict(result['sourceEvidence'][0], locator=dict(loc, startChar=999))):
                    with self.assertRaises(ValueError):
                        import_results(db, scope, common_library(), [dict(result, sourceEvidence=[evidence])], binding)
                self.assertEqual(import_results(db, scope, common_library(), [result], binding), 1)
            finally:
                db.close()
                ledger.close()
