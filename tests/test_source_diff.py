import subprocess
import sys
import tempfile
import unittest
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import source_diff
from source_index import open_source


class SourceDiffTest(unittest.TestCase):
    def test_long_git_lines_are_marked_as_previews(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def git(*args):
                subprocess.run(["git", "-C", folder, *args], check=True, capture_output=True)
            git("init")
            path = root / "long.sv"
            path.write_text("界" * 400_000 + "a\n", encoding="utf8")
            git("add", "long.sv")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "baseline")
            path.write_text("界" * 400_000 + "b\n", encoding="utf8")
            model = SimpleNamespace(records={"ART": {"kind": "Artifact", "path": "long.sv"}},
                                    sources={"ART": open_source(path)})
            row = source_diff.compare(model, root, "ART", "HEAD")["rows"][0]
            self.assertEqual(row["kind"], "replace")
            self.assertTrue(row["oldTruncated"] and row["newTruncated"])
            self.assertLessEqual(len(row["oldText"].encode("utf8")), 4096)
            self.assertNotIn("\ufffd", row["oldText"])

    def test_diff_timeout_interrupts_blocked_stdout(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "source.sv"
            path.write_bytes(b"module fifo; endmodule\n")
            source = open_source(path)
            popen = subprocess.Popen
            def slow_diff(*args, **kwargs):
                return popen([sys.executable, "-c", "import time; time.sleep(30)"], **kwargs)
            start = time.monotonic()
            with patch.object(source_diff, "DIFF_TIMEOUT", 0.2), \
                 patch.object(source_diff.subprocess, "Popen", side_effect=slow_diff):
                with self.assertRaisesRegex(ValueError, "timed out"):
                    source_diff.alignment(folder, source, source)
            self.assertLess(time.monotonic() - start, 10)

    def test_alignment_survives_insertion_across_pages(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def git(*args):
                subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
            git("init")
            path = root / "fifo.sv"
            original = "".join(f"original_{i}\n" for i in range(230))
            path.write_text(original, encoding="utf8")
            git("add", "fifo.sv")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "commit", "-m", "baseline")
            path.write_text("".join(f"inserted_{i}\n" for i in range(210)) + original, encoding="utf8")
            model = SimpleNamespace(records={"ART-RTL": {"kind": "Artifact", "path": "fifo.sv"}},
                                    sources={"ART-RTL": open_source(path)})
            page = source_diff.compare(model, root, "ART-RTL", "HEAD", 193)
            aligned = next(row for row in page["rows"] if row["oldLine"] == 1)
            self.assertEqual((aligned["newLine"], aligned["kind"]), (211, "equal"))

    def test_git_and_current_windows(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def git(*args):
                subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
            git("init")
            project = root / "project"
            project.mkdir()
            path = project / "fifo.sv"
            path.write_text("module fifo;\nassign full = 0;\nendmodule\n", encoding="utf8")
            git("add", "project/fifo.sv")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "commit", "-m", "baseline")
            path.write_text("module fifo;\nassign full = 1;\nendmodule\n", encoding="utf8")
            model = SimpleNamespace(records={"ART-RTL": {"kind": "Artifact", "path": "fifo.sv"}},
                                    sources={"ART-RTL": open_source(path)})
            result = source_diff.compare(model, project, "ART-RTL", "HEAD")
            changed = next(row for row in result["rows"] if row["kind"] == "replace")
            self.assertEqual(changed["oldText"], "assign full = 0;")
            self.assertEqual(changed["newText"], "assign full = 1;")
            self.assertEqual(len(result["commit"]), 40)
            with self.assertRaises(ValueError):
                source_diff.compare(model, project, "ART-RTL", "--help")
            with self.assertRaises(ValueError):
                source_diff.compare(model, project, "ART-RTL", "HEAD:bad")


if __name__ == "__main__":
    unittest.main()
