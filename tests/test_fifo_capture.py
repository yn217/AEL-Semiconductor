import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from capture_fifo_run import verify
sys.path.insert(0, str(ROOT / "tests"))
from run_fifo_sim import CASES, case_log_spans


class FifoCaptureTest(unittest.TestCase):
    def test_case_spans_reference_actual_log_lines(self):
        log = (ROOT / "evidence/core/fifo-verilator-current/fifo_simulation.log").read_text(encoding="utf8")
        spans = case_log_spans(log, CASES)
        lines = log.splitlines()
        for case, span in spans.items():
            line = lines[span["startLine"] - 1]
            self.assertEqual(line, "CASE_PASS " + case)
            self.assertEqual(span["endColumn"], len(line) + 1)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            case_log_spans(log + "\nCASE_PASS " + CASES[0], CASES)
        with self.assertRaisesRegex(ValueError, "Missing"):
            case_log_spans("", CASES)

    def test_record_integrity_and_tamper(self):
        archive = ROOT / "evidence/core/fifo-verilator-current"
        report = verify(archive)
        run = json.loads((archive / "fifo_evidence.json").read_bytes())
        self.assertEqual(len(run["results"]), 32)
        self.assertEqual(report["provenance"], "real")
        with TemporaryDirectory() as tmp:
            copy = Path(tmp) / "capture"
            shutil.copytree(archive, copy)
            (copy / "fifo_simulation.log").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                verify(copy)


if __name__ == "__main__":
    unittest.main()
