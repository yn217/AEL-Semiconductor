from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from formal_report import normalize_report


class FormalProvenanceTest(unittest.TestCase):
    def test_synthetic_report_cannot_promote_individual_tool_claim(self):
        result = dict(taskRef="T", propertyRef="P", toolStatus="proven", provenance="tool",
                      vacuous=False, coverReached=True, assumptions=[dict(id="A", satisfiable=True)])
        report = dict(kind="formal", snapshotId="S", profileId="P", provenance="synthetic", results=[result])
        normalized = normalize_report(report, "S", "P")
        self.assertFalse(normalized["results"][0]["countable"])
        self.assertEqual(normalized["counts"], {})

    def test_report_provenance_supplies_missing_entry_but_cannot_override_demo_entry(self):
        result = dict(taskRef="T", propertyRef="P", toolStatus="proven", vacuous=False, coverReached=True,
                      assumptions=[dict(id="A", satisfiable=True)])
        report = dict(kind="formal", snapshotId="S", profileId="P", provenance="tool",
                      results=[result, dict(result, taskRef="T2", provenance="demo")])
        normalized = normalize_report(report, "S", "P")
        self.assertEqual([r["countable"] for r in normalized["results"]], [True, False])
