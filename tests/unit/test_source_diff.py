import subprocess
import sys
import tempfile
import unittest
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import source_diff
from source_index import Changed, open_source


class SourceDiffTest(unittest.TestCase):
    def test_cached_alignment_rejects_changed_sources(self):
        for changed_side in ("before", "after"):
            with self.subTest(changed_side=changed_side), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                old_path, new_path = root / "old.sv", root / "new.sv"
                old_path.write_bytes(b"module fifo; endmodule\n")
                new_path.write_bytes(old_path.read_bytes())
                before, after = open_source(old_path), open_source(new_path)
                source_diff.alignment(root, before, after)
                with patch.object(source_diff, "_compute_alignment", side_effect=AssertionError("cache miss")):
                    source_diff.alignment(root, before, after)
                    (old_path if changed_side == "before" else new_path).write_bytes(b"changed source\n")
                    with self.assertRaises(Changed):
                        source_diff.alignment(root, before, after)

    def test_dense_changes_read_each_side_once(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def git(*args):
                subprocess.run(["git", "-C", folder, *args], check=True, capture_output=True)
            git("init")
            path = root / "fifo.sv"
            lines = [f"wire signal_{i} = 0;" for i in range(220)]
            path.write_text("\n".join(lines) + "\n", encoding="utf8")
            git("add", "fifo.sv")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "baseline")
            changed = [line.replace("= 0", "= 1") if i % 2 else line for i, line in enumerate(lines)]
            path.write_text("\n".join(changed) + "\n", encoding="utf8")
            source = open_source(path)
            model = SimpleNamespace(records={"ART": {"kind": "Artifact", "path": "fifo.sv"}},
                                    sources={"ART": source})
            preview = type(source).preview
            with patch.object(type(source), "preview", autospec=True, side_effect=preview) as reads:
                page = source_diff.compare(model, root, "ART", "HEAD")
            self.assertEqual(reads.call_count, 2)
            self.assertEqual(len(page["rows"]), source_diff.PAGE)
            for i, row in enumerate(page["rows"]):
                self.assertEqual((row["oldText"], row["newText"]), (lines[i], changed[i]))
                self.assertEqual(row["kind"], "replace" if i % 2 else "equal")

    def test_column_windows_read_both_versions_without_splitting_unicode(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def git(*args):
                subprocess.run(["git", "-C", folder, *args], check=True, capture_output=True)
            git("init")
            path = root / "fifo.sv"
            old = "😀界" * 5000
            new = "新😀" * 5000
            path.write_text(old + "\n", encoding="utf8")
            git("add", "fifo.sv")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "commit", "-m", "baseline")
            path.write_text(new + "\n", encoding="utf8")
            model = SimpleNamespace(records={"ART": {"kind": "Artifact", "path": "fifo.sv"}},
                                    sources={"ART": open_source(path)})
            for side, expected in (("old", old), ("new", new)):
                first = source_diff.source_columns(model, root, "ART", "HEAD", side, 1)
                self.assertEqual(first["next"], 4097)
                second = source_diff.source_columns(model, root, "ART", first["commit"],
                                                    side, 1, first["next"])
                self.assertEqual(first["text"] + second["text"] + expected[8192:], expected)
                self.assertEqual(second["text"], expected[4096:8192])
                last = source_diff.source_columns(model, root, "ART", first["commit"],
                                                  side, 1, second["next"])
                self.assertEqual(last["text"], expected[8192:])
                self.assertIsNone(last["next"])
            with self.assertRaises(ValueError):
                source_diff.source_columns(model, root, "ART", "HEAD", "other", 1)
            with self.assertRaises(ValueError):
                source_diff.source_columns(model, root, "ART", "HEAD", "old", 3)

    def test_change_navigation_skips_unchanged_windows(self):
        segments = [(0, 400, 1, 400, 1, 400, "equal"),
                    (400, 2, 401, 2, 401, 2, "replace"),
                    (402, 900, 403, 900, 403, 900, "equal"),
                    (1302, 1, 1303, 0, 1303, 1, "insert")]
        self.assertEqual(source_diff.change_neighbors(segments, 0, 192), (None, 401))
        self.assertEqual(source_diff.change_neighbors(segments, 400, 592), (None, 1303))
        self.assertEqual(source_diff.change_neighbors(segments, 600, 792), (401, 1303))
        self.assertEqual(source_diff.change_neighbors(segments, 1302, 1303), (401, None))
        self.assertEqual(source_diff.change_neighbors([], 0, 0), (None, None))

    def test_source_comparison_returns_change_locations(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def git(*args):
                subprocess.run(["git", "-C", folder, *args], check=True, capture_output=True)
            git("init")
            path = root / "fifo.sv"
            lines = [f"assign signal_{i} = 0;\n" for i in range(800)]
            path.write_text("".join(lines), encoding="utf8")
            git("add", "fifo.sv")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "commit", "-m", "baseline")
            lines[400] = "assign signal_400 = 1;\n"
            lines[700] = "assign signal_700 = 1;\n"
            path.write_text("".join(lines), encoding="utf8")
            model = SimpleNamespace(records={"ART": {"kind": "Artifact", "path": "fifo.sv"}},
                                    sources={"ART": open_source(path)})
            first = source_diff.compare(model, root, "ART", "HEAD")
            self.assertEqual(first["nextChange"], 401)
            middle = source_diff.compare(model, root, "ART", "HEAD", first["nextChange"])
            self.assertIsNone(middle["previousChange"])
            self.assertEqual(middle["nextChange"], 701)
            last = source_diff.compare(model, root, "ART", "HEAD", middle["nextChange"])
            self.assertEqual(last["previousChange"], 401)
            self.assertIsNone(last["nextChange"])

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
            changed_path = Path(folder) / "changed.sv"
            changed_path.write_bytes(b"module changed; endmodule\n")
            changed = open_source(changed_path)
            popen = subprocess.Popen
            def slow_diff(*args, **kwargs):
                return popen([sys.executable, "-c", "import time; time.sleep(30)"], **kwargs)
            start = time.monotonic()
            with patch.object(source_diff, "DIFF_TIMEOUT", 0.2), \
                 patch.object(source_diff.subprocess, "Popen", side_effect=slow_diff):
                with self.assertRaisesRegex(ValueError, "timed out"):
                    source_diff.alignment(folder, source, changed)
            self.assertLess(time.monotonic() - start, 10)

    def test_identical_content_skips_git(self):
        with tempfile.TemporaryDirectory() as folder:
            first, second = Path(folder) / "first.sv", Path(folder) / "second.sv"
            content = b"module fifo;\nendmodule\n"
            first.write_bytes(content)
            second.write_bytes(content)
            before, after = open_source(first), open_source(second)
            with patch.object(source_diff.subprocess, "Popen", side_effect=AssertionError("unexpected Git")):
                segments, total = source_diff._compute_alignment(folder, before, after)
            self.assertEqual(total, 2)
            self.assertEqual(segments, [(0, 2, 1, 2, 1, 2, "equal")])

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
