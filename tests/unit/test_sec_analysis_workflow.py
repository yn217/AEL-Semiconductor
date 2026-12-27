import unittest
import tempfile
from pathlib import Path

import document_structure
import source_identity
import source_identity_import
import spec_inventory
from sec_analysis_workflow import preview, registered_documents


class SecAnalysisWorkflowTest(unittest.TestCase):
    def test_unreviewed_reference_and_bounded_cases_remain_open(self):
        bundle = dict(scopeId="S", snapshotDigest="snap", revision="r1",
            documents={"D": dict(revisionId="r1", elements=[
                dict(occurrenceId="o1", sourceId="s1", kind="section", label="1",
                     text="Section 2 and Section 9"),
                dict(occurrenceId="o2", sourceId="s2", kind="section", label="2", text="Reset")])},
            revisionConstraints={"D": "r1"}, startOccurrence="o1",
            domains=[dict(id="rst", type="bool")], targets=["accept"],
            sequence=dict(stages=["transfer"], inserts=["reset"]),
            formalRequests=[{"kind": "sat"}])
        report = preview(bundle)
        self.assertFalse(report["semanticCompletenessProven"])
        self.assertEqual(report["references"]["coverage"]["discovered"], 2)
        self.assertEqual(len(report["references"]["coverage"]["unresolved"]), 1)
        self.assertEqual(report["formal"][0]["result"], "NOT_RUN")
        self.assertTrue(report["conditions"]["boundedOnly"])
        self.assertEqual(len(report["sequenceObligations"]), 3)
        self.assertTrue(report["requeue"]["plans"])
        self.assertFalse(report["referenceMetric"]["complete"])

    def test_duplicate_occurrence_rejected(self):
        doc = dict(revisionId="r", elements=[
            dict(occurrenceId="o", sourceId="s", kind="section", label="1", text="")])
        with self.assertRaises(ValueError):
            preview(dict(scopeId="S", snapshotDigest="snap", revision="r", documents={"A": doc, "B": doc}))

    def test_registered_source_adapter_rejects_changed_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "specs").mkdir()
            source = root / "specs" / "fifo.md"
            source.write_text("# 1 FIFO\n\nSection 2 applies.\n\n# 2 Reset\n", encoding="utf8")
            inv = spec_inventory.run(root)
            doc = inv["documents"][0]
            structure = document_structure.decompose(source, document_id=doc["documentId"],
                revision_id=doc["revisionId"], expected_hash=doc["sha256"], out_dir=root / "structures")
            elements = source_identity_import.structure_elements(structure)
            ledger = source_identity.SourceLedger(root / "identity.sqlite")
            try:
                revision = (doc["revisionId"], source_identity.manifest_digest(elements))
                ledger.commit(ledger.preview(doc["documentId"], revision, elements, doc["sha256"]), elements, doc["sha256"])
            finally:
                ledger.close()
            docs = registered_documents(root, "structures", "identity.sqlite", inv["snapshotId"])
            report = preview(dict(scopeId="S", snapshotDigest=inv["snapshotId"], revision=doc["revisionId"],
                                  documents=docs, revisionConstraints={doc["documentId"]: doc["revisionId"]}))
            self.assertEqual(report["references"]["coverage"]["discovered"], 1)
            source.write_text("# Changed", encoding="utf8")
            with self.assertRaises(ValueError):
                registered_documents(root, "structures", "identity.sqlite", inv["snapshotId"])
