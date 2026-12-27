import tempfile
import unittest
from pathlib import Path

import document_structure
import sec_source_audit
import source_identity
import source_identity_import
import spec_inventory


class SecSourceAuditTest(unittest.TestCase):
    def test_real_inventory_identity_and_changed_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "specs").mkdir()
            source = root / "specs" / "fifo.md"
            source.write_text("# FIFO\n\nEmpty blocks reads.\n", encoding="utf8")
            inventory = spec_inventory.run(root)
            doc = inventory["documents"][0]
            (root / "structures").mkdir()
            structure = document_structure.decompose(source, document_id=doc["documentId"],
                revision_id=doc["revisionId"], expected_hash=doc["sha256"], out_dir=root / "structures")
            elements = source_identity_import.structure_elements(structure)
            ledger = source_identity.SourceLedger(root / "identity.sqlite")
            try:
                revision = (doc["revisionId"], source_identity.manifest_digest(elements))
                preview = ledger.preview(doc["documentId"], revision, elements, doc["sha256"])
                ledger.commit(preview, elements, doc["sha256"])
            finally:
                ledger.close()
            result = sec_source_audit.inspect(root, "structures", "identity.sqlite")
            self.assertEqual(result["state"], "provisional")
            self.assertGreater(result["perspectiveCoverage"]["unprocessed"], 0)
            self.assertFalse(result["semanticCoverageProven"])
            candidate = dict(candidateId="C1", origin="EXPLICIT", reviewState="APPROVED",
                publicationState="PUBLISHED", scope=dict(ip="FIFO", profile="default", revisionId=doc["revisionId"]),
                sourceEvidence=[dict(occurrenceId="missing", locatorRef="missing",
                                     revisionId=doc["revisionId"], quote="invented")])
            checked = sec_source_audit.inspect(root, "structures", "identity.sqlite",
                candidates=[candidate], drafts=[{}], ip_scopes=[dict(scopeId="S1", status="unconfirmed",
                                                                      ipKinds=["FIFO"], occurrences=["missing"])])
            self.assertIn("source_evidence_unverified", checked["candidates"][0]["formalUseBlockers"])
            self.assertTrue(checked["atomicDrafts"][0]["findings"])
            self.assertTrue(checked["ipScopes"]["issues"])
            source.write_text("# Changed\n", encoding="utf8")
            changed = sec_source_audit.inspect(root, "structures", "identity.sqlite")
            self.assertIn("SOURCE_MISSING_OR_CHANGED:" + doc["documentId"], changed["diagnostics"])
            self.assertTrue(changed["sourceCoverage"]["unitsWithUnknownElementCount"])

    def test_missing_inventory_is_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(sec_source_audit.inspect(tmp, "structures", "identity.sqlite")["state"], "unknown")
