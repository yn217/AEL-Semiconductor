"""A removed registered file remains comparable to its Git baseline."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import source_diff


class DeletedSourceDiffTest(unittest.TestCase):
    def test_deleted_file_is_a_deletion(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            def git(*args):
                subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)

            git("init")
            path = root / "removed.sv"
            path.write_text("module removed;\nendmodule\n", encoding="utf8")
            git("add", path.name)
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "base")
            path.unlink()
            model = SimpleNamespace(records={"ART": dict(kind="Artifact", path=path.name)}, sources={})
            diff = source_diff.compare(model, root, "ART", "HEAD")
            self.assertFalse(diff["newExists"])
            self.assertEqual([row["kind"] for row in diff["rows"]], ["delete", "delete"])
            self.assertTrue(all(row["newLine"] is None for row in diff["rows"]))
            self.assertEqual(source_diff.source_columns(model, root, "ART", "HEAD", "old", 1)["text"], "module removed;")
            with self.assertRaisesRegex(ValueError, "does not exist"):
                source_diff.source_columns(model, root, "ART", "HEAD", "new", 1)
            # An existing but unindexed file is unavailable, not deleted.
            path.write_text("unindexed\n", encoding="utf8")
            with self.assertRaisesRegex(ValueError, "unavailable"):
                source_diff.compare(model, root, "ART", "HEAD")
            model.records["ART"]["path"] = "../outside.sv"
            with self.assertRaises(ValueError):
                source_diff.compare(model, root, "ART", "HEAD")


if __name__ == "__main__":
    unittest.main()
