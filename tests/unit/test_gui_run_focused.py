import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools import gui_run_focused as runner
from sael.core.gui_evidence import verify_run_evidence


class FocusedRunTests(unittest.TestCase):
    def test_clean_run_has_bound_execution_evidence(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(runner, "git", side_effect=["a" * 40, "", "", "a" * 40]), \
             patch.object(runner.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)):
            output = Path(directory) / "run"
            manifest = runner.run_check("source-scheduler", "rev1", "b" * 64, ["O1"], output)
            self.assertEqual(manifest["result"], "PASS")
            self.assertEqual(verify_run_evidence([manifest], output)["status"], "VERIFIED")
            self.assertEqual(json.loads((output / "manifest.json").read_text())["commitSha"], "a" * 40)

    def test_dirty_or_failed_runs_do_not_claim_pass(self):
        for before, after, code, expected in [("dirty", "", 0, "BLOCKED"), ("", "", 1, "FAIL")]:
            with tempfile.TemporaryDirectory() as directory, \
                 patch.object(runner, "git", side_effect=["a" * 40, before, after, "a" * 40]), \
                 patch.object(runner.subprocess, "run", return_value=subprocess.CompletedProcess([], code)):
                manifest = runner.run_check("source-scheduler", "rev1", "b" * 64, ["O1"], Path(directory) / "run")
                self.assertEqual(manifest["result"], expected)


if __name__ == "__main__":
    unittest.main()
