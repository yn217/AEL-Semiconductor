from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from evidence_adapters import normalize_coverage, register_reports


def coverage(provenance="tool"):
    return dict(kind="coverage", snapshotId="S", profileId="P", runId="R", provenance=provenance,
                definitionDigest="D", instanceRef="I", bins=[dict(id="B", kind="normal", atLeast=1)],
                measurements=[dict(runId="R", definitionDigest="D", instanceRef="I", binRef="B",
                                   status="measured", hitCount=1)])


class EvidenceCoverageBoundaryTest(unittest.TestCase):
    def test_non_evidence_cannot_count_as_covered_even_in_nested_result(self):
        result = normalize_coverage(coverage("not_implemented"), "S", "P")
        self.assertFalse(result["countable"])
        self.assertEqual(result["result"]["normal"]["knownCovered"], 0)

    def test_measurement_from_another_snapshot_is_not_counted(self):
        report = coverage()
        report["measurements"][0]["snapshotId"] = "other"
        result = normalize_coverage(report, "S", "P")["result"]
        self.assertEqual(result["normal"]["knownCovered"], 0)
        self.assertEqual(result["rejectedMeasurements"][0]["reason"], "snapshot_mismatch")

    def test_bad_measurement_id_does_not_crash_registration(self):
        report = coverage()
        report["measurements"][0]["binRef"] = []
        result = register_reports([report, dict(coverage(), runId="R2")], "S", "P")
        self.assertEqual(len(result["rejected"]), 1)
        self.assertEqual(len(result["registered"]["coverage"]), 1)
