import copy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import trace_diff


class TraceDiffTest(unittest.TestCase):
    def test_git_trace_fields_addition_and_identity(self):
        original = model_loader.load(ROOT / "examples/sync_fifo").by_kind["Trace"][0]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
            git("init")
            path = root / ".sael/traces/link.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(original), encoding="utf8")
            git("add", "-f", ".sael/traces/link.json")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "base")
            current = copy.deepcopy(original)
            current["rationale"] = "Revised rationale"
            model = SimpleNamespace(root=root, records={current["id"]: current},
                                    inputs={path: (None, current)}, snapshot_id="snapshot")
            page = trace_diff.compare(model, root, current["id"], "HEAD", size=1)
            self.assertEqual(page["changes"][0]["path"], "/rationale")
            self.assertEqual(page["changes"][0]["new"], "Revised rationale")
            new_path = path.with_name("new.json")
            model.inputs = {new_path: (None, current)}
            self.assertEqual(trace_diff.compare(model, root, current["id"], "HEAD")["changes"][0]["kind"], "add")
            with self.assertRaises(ValueError):
                trace_diff.compare(model, root, current["id"], "--help")
            model.inputs = {path: (None, current)}
            current["id"] = "TR-DIFFERENT"
            model.records = {"TR-DIFFERENT": current}
            with self.assertRaises(ValueError):
                trace_diff.compare(model, root, "TR-DIFFERENT", "HEAD")


if __name__ == "__main__":
    unittest.main()
