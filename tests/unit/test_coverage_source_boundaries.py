import sqlite3
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import coverage_sources
import extraction_perspectives
import perspective_workbench
import source_map_projection
from unit.test_source_coverage_ledger import scope, entry, unit


class CoverageSourceBoundaryTest(unittest.TestCase):
    def test_perspective_metric_and_map_share_recorded_results(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / ".sael" / "coverage"
            directory.mkdir(parents=True)
            s = scope([unit("P1")], [entry("E1", occurrenceId="O1")], generation=1, storeVersion=1)
            db = sqlite3.connect(directory / "perspectives.sqlite3")
            db.executescript(perspective_workbench.SCHEMA)
            lib = extraction_perspectives.common_library()
            before, _ = coverage_sources.describe(root, s, "binding", "COV-004", {})
            result = dict(scopeId="COV", occurrenceId="O1", perspectiveId="PER-001", perspectiveRevision=1,
                          inputDigest="h", processingState="COMPLETE", disposition="EXTRACTED",
                          reviewState="PENDING", requirementRefs=["R1"],
                          sourceEvidence=[dict(quote="read", locatorRef="L1")])
            perspective_workbench.import_results(db, s, lib, [result], dict(O1=dict(hash="h", text="read")))
            db.close()
            after, read = coverage_sources.describe(root, s, "binding", "COV-004", {})
            self.assertNotEqual(before["token"], after["token"])
            self.assertEqual(after["total"], 30)
            self.assertTrue(read(0, 1)[0]["processed"])
            self.assertFalse(read(1, 1)[0]["processed"])
            token = source_map_projection.page(s)["mapSnapshotId"]
            detail = source_map_projection.obligations(root, s, token, "E1")
            self.assertEqual((detail["expectedCount"], detail["processedCount"], detail["approvedCount"]), (30, 1, 0))
            self.assertEqual(detail["perspectives"][0]["result"]["requirementRefs"], ["R1"])
            s["storeVersion"] = 2
            with self.assertRaises(ValueError):
                source_map_projection.obligations(root, s, token, "E1")

    def test_source_metric_uses_leaf_elements_and_detects_changed_evidence(self):
        s = scope([unit("P1", count=1)], [entry("container"), entry("leaf", parentId="container")],
                  generation=1, storeVersion=1)
        desc, read = coverage_sources.describe(".", s, "binding", "COV-003", {})
        self.assertEqual(desc["total"], 1)
        self.assertEqual(read(0, 1)[0]["id"], "leaf")
        s["entries"][1]["processingState"] = "FAILED"
        updated, _ = coverage_sources.describe(".", s, "binding", "COV-003", {})
        self.assertNotEqual(desc["token"], updated["token"])


if __name__ == "__main__":
    unittest.main()
