from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from evidence_adapters import register_reports


class UvmRunStateEvidenceTest(unittest.TestCase):
    def test_nonterminal_reports_cannot_count_as_finished_run_evidence(self):
        for state in ("not_run", "queued", "running"):
            report = dict(kind="uvm", snapshotId="S", profileId="P", runId="R",
                          runState=state, provenance="tool",
                          log="UVM_ERROR sb.sv(3) @ 2: sb [ERR] mismatch")
            entry = register_reports([report], "S", "P")["registered"]["uvm"][0]
            self.assertFalse(entry["record"]["countable"], state)
            self.assertFalse(entry["terminalRun"], state)
            self.assertTrue(entry["reportedError"])

    def test_aborted_run_retains_failure_evidence_without_verification(self):
        report = dict(kind="uvm", snapshotId="S", profileId="P", runId="R",
                      runState="aborted", provenance="tool", log="")
        entry = register_reports([report], "S", "P")["registered"]["uvm"][0]
        self.assertTrue(entry["terminalRun"])
        self.assertTrue(entry["record"]["countable"])
        self.assertFalse(entry["verified"])
