import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import pattern_diff


class PatternDiffTest(unittest.TestCase):
    def test_id_alignment_and_order(self):
        old = {"expected": [{"id": "A", "expected": "old"}, {"id": "B", "expected": "same"}]}
        new = {"expected": [{"id": "B", "expected": "same"}, {"id": "A", "expected": "new"},
                            {"id": "C", "expected": "added"}]}
        changes = pattern_diff.changes(old, new)
        self.assertEqual({(c["path"], c["kind"]) for c in changes},
                         {("/expected/@order", "replace"), ("/expected/A/expected", "replace"),
                          ("/expected/C", "add")})

    def test_git_version_and_pagination(self):
        original = model_loader.load(ROOT / "examples/sync_fifo").by_kind["VerificationPattern"][0]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
            git("init")
            path = root / ".sael" / "pattern.json"
            path.parent.mkdir()
            path.write_text(json.dumps(original), encoding="utf8")
            git("add", "-f", ".sael/pattern.json")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "base")
            current = json.loads(path.read_text("utf8"))
            current["expected"][0]["expected"] = "changed"
            model = SimpleNamespace(root=root, records={current["id"]: current},
                                    inputs={path: (None, current)}, snapshot_id="snapshot")
            page = pattern_diff.compare(model, root, current["id"], "HEAD", size=1)
            self.assertEqual(page["total"], 1)
            self.assertTrue(page["changes"][0]["path"].endswith("/expected"))
            self.assertEqual(page["changes"][0]["new"], "changed")
            with self.assertRaises(ValueError):
                pattern_diff.compare(model, root, current["id"], "--help")


if __name__ == "__main__":
    unittest.main()
