import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from capture_fifo_run import verify


class FifoCaptureTest(unittest.TestCase):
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
