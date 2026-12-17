from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import source_index
import spec_diff


class SpecDiffTest(unittest.TestCase):
    def test_git_move_edit_and_shift(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
            git("init")
            path = root / "spec.md"
            path.write_text("## REQ-A\n\nFirst.\n\n## REQ-B\n\nSecond.\n", encoding="utf8")
            git("add", "spec.md")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "base")
            path.write_text("## REQ-B\n\nSecond changed.\n\n## REQ-A\n\nFirst.\n", encoding="utf8")
            model = SimpleNamespace(records={"ART": {"artifactKind": "spec", "path": "spec.md"}},
                                    sources={"ART": source_index.open_source(path)})
            result = spec_diff.compare(model, root, "ART", "HEAD")
            kinds = {change["id"]: change["kind"] for change in result["changes"]}
            self.assertEqual(kinds, {"REQ-A": "move", "REQ-B": "move_and_edit"})
            path.write_text("# Intro\n\n## REQ-A\n\nFirst.\n\n## REQ-B\n\nSecond.\n", encoding="utf8")
            model.sources["ART"] = source_index.open_source(path)
            result = spec_diff.compare(model, root, "ART", "HEAD")
            self.assertTrue(all(change["kind"] == "position_changed" for change in result["changes"]))

    def test_duplicate_is_ambiguous(self):
        a = dict(first=1, title="A", textHash="x")
        result = spec_diff.compare_sections({"REQ-A": [a]}, {"REQ-A": [a, a]})
        self.assertEqual(result[0]["kind"], "ambiguous")


if __name__ == "__main__":
    unittest.main()
