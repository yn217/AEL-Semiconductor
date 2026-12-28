from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.verification.uvm_report import normalize_report


class UvmMessageEvidenceTest(unittest.TestCase):
    def report(self, log):
        return dict(kind="uvm", snapshotId="S", profileId="P", runId="R",
                    runState="aborted", provenance="tool", log=log)

    def test_partial_log_preserves_error_without_inventing_summary(self):
        log = "UVM_ERROR fifo_sb.sv(42) @ 120: uvm_test_top.sb [MISMATCH] expected 1\n"
        result = normalize_report(self.report(log), "S", "P")
        self.assertIsNone(result["severityCounts"])
        self.assertTrue(result["reportedError"])
        self.assertEqual(result["messages"][0]["source"], {"file": "fifo_sb.sv", "line": 42})
        self.assertEqual(result["messages"][0]["reportId"], "MISMATCH")
        self.assertEqual(result["checkerResult"], "unknown")

    def test_no_summary_or_messages_is_unknown(self):
        result = normalize_report(self.report("simulation stopped"), "S", "P")
        self.assertIsNone(result["reportedError"])

    def test_summary_disagreement_remains_visible(self):
        log = ("UVM_FATAL @ 2: reporter [STOP] stopped\n"
               "--- UVM Report Summary ---\nUVM_INFO : 0\nUVM_WARNING : 0\nUVM_ERROR : 0\nUVM_FATAL : 0\n")
        result = normalize_report(self.report(log), "S", "P")
        self.assertTrue(result["reportedError"])
        self.assertIn("observed_exceeds_summary:UVM_FATAL", result["diagnostics"])
