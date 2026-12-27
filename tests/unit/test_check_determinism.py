from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sael.core.ai_change_gate import _run_check


class DeterministicCheckTest(unittest.TestCase):
    def test_repeated_fixture_check_has_same_diagnostics_and_exit(self):
        with TemporaryDirectory() as tmp:
            project = Path(tmp) / "fifo"
            shutil.copytree(ROOT / "examples/sync_fifo", project)
            first = _run_check(project, 60)
            second = _run_check(project, 60)
            self.assertEqual(first["status"], "pass")
            for key in ("checkerVersion", "diagnostics", "exitCode"):
                self.assertEqual(first[key], second[key])
