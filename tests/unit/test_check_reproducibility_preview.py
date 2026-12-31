"""Offline CLI reproducibility controls for EXT-145."""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sael.analysis.check_reproducibility_preview import check_reproducibility


class CheckReproducibilityTest(unittest.TestCase):
    def test_clean_and_drifted_fixture(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "fifo"
            shutil.copytree(ROOT / "examples" / "sync_fifo", project,
                            ignore=shutil.ignore_patterns(".sael-cache", "__pycache__"))
            clean = check_reproducibility(project, ROOT / "sael.py", strict=True)
            self.assertEqual(clean["status"], "reproduced")
            self.assertEqual(clean["runIsolation"], "independent_project_and_cache")
            self.assertFalse(clean["networkAttempted"])
            self.assertTrue(clean["inputsUnchanged"])
            spec = project / "specs" / "fifo.md"
            spec.write_text(spec.read_text(encoding="utf8").replace("Full", "Fully", 1), encoding="utf8")
            drift = check_reproducibility(project, ROOT / "sael.py", strict=True)
            self.assertEqual(drift["status"], "reproduced")
            self.assertNotEqual(clean["inputDigest"], drift["inputDigest"])
            self.assertNotEqual(clean["runs"][0]["diagnostics"], drift["runs"][0]["diagnostics"])
            self.assertNotEqual(drift["runs"][0]["exitCode"], 0)
            self.assertEqual(drift["runs"][0]["exitCode"], drift["runs"][1]["exitCode"])


if __name__ == "__main__":
    unittest.main()
