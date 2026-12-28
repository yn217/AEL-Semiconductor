"""Focused DIR-08 provenance and incomplete-stage checks."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.regression_provenance import collect, parse_changes
from tools.regression_suite import run_stage


class ProvenanceTest(unittest.TestCase):
    def test_git_changes_separate_commits_and_worktree(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=root, stderr=subprocess.PIPE).decode().strip()

            git("init")
            git("config", "user.name", "Inventory test")
            git("config", "user.email", "inventory@example.invalid")
            (root / "a file.txt").write_text("one", encoding="utf8")
            git("add", ".")
            git("commit", "-m", "baseline")
            base = git("rev-parse", "HEAD")
            (root / "a file.txt").write_text("two", encoding="utf8")
            git("add", ".")
            git("commit", "-m", "change")
            (root / "a file.txt").write_text("three", encoding="utf8")
            (root / "untracked.txt").write_text("ignored", encoding="utf8")
            result = collect(root, base)
            self.assertEqual(result["status"], "available")
            self.assertEqual(result["baseline_sha"], base)
            self.assertEqual(result["committed_changes"], [{"status": "M", "path": "a file.txt"}])
            self.assertEqual(result["tracked_worktree_changes"], result["committed_changes"])
            self.assertTrue(result["tracked_worktree_dirty"])
            self.assertFalse(result["untracked_files_included"])
            self.assertEqual(collect(root, "missing-commit")["status"], "unavailable")

    def test_skipped_discovery_is_not_a_pass(self):
        result = subprocess.CompletedProcess([], 0, "", "Ran 2 tests in 0.1s\n\nOK (skipped=1)")
        with patch("tools.regression_suite.subprocess.run", return_value=result):
            stage = run_stage("sample", "unit", [sys.executable, "-m", "unittest", "discover"], None, 5)
        self.assertEqual(stage["status"], "not-run")
        self.assertIn("skipped", stage["reason"])

    def test_malformed_change_list_is_rejected(self):
        self.assertEqual(parse_changes(b""), [])
        with self.assertRaises(ValueError):
            parse_changes(b"M\0")


if __name__ == "__main__":
    unittest.main()
