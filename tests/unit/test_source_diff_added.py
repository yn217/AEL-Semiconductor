"""Newly registered sources have an empty baseline at an older commit."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import source_diff
from source_index import open_source


class AddedSourceDiffTest(unittest.TestCase):
    def test_added_file_in_subproject_is_an_insertion(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "project"
            project.mkdir()

            def git(*args):
                subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)

            git("init")
            (project / "existing.sv").write_text("module existing; endmodule\n", encoding="utf8")
            git("add", "project/existing.sv")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "base")
            path = project / "new[0].sv"
            path.write_text("module added;\nendmodule\n", encoding="utf8")
            model = SimpleNamespace(records={"ART": dict(kind="Artifact", path=path.name)},
                                    sources={"ART": open_source(path)})
            diff = source_diff.compare(model, project, "ART", "HEAD")
            self.assertFalse(diff["oldExists"])
            self.assertEqual([row["kind"] for row in diff["rows"]], ["insert", "insert"])
            self.assertTrue(all(row["oldLine"] is None for row in diff["rows"]))
            self.assertEqual(diff["nextChange"], None)
            with self.assertRaisesRegex(ValueError, "does not exist"):
                source_diff.source_columns(model, project, "ART", "HEAD", "old", 1)
            self.assertEqual(source_diff.source_columns(model, project, "ART", "HEAD", "new", 1)["text"], "module added;")


if __name__ == "__main__":
    unittest.main()
