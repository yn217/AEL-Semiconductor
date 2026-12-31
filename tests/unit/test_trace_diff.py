import copy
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
import trace_diff


class TraceDiffTest(unittest.TestCase):
    def test_bundled_trace_is_resolved_and_compared(self):
        original = model_loader.load(ROOT / "examples/sync_fifo").by_kind["Trace"][0]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / ".sael/traces/bundle.json"
            path.parent.mkdir(parents=True)
            bundle = dict(schemaVersion=1, records=[original])
            path.write_text(json.dumps(bundle), encoding="utf8")
            def git(*args):
                subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
            git("init")
            git("add", "-f", ".sael/traces/bundle.json")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "base")
            current = dict(original, rationale="Changed")
            model = SimpleNamespace(root=root, records={current["id"]: current},
                                    inputs={path: (None, dict(schemaVersion=1, records=[current]))},
                                    snapshot_id="snapshot")
            result = trace_diff.compare(model, root, current["id"], "HEAD")
            self.assertEqual(result["scope"], "same_path")
            self.assertTrue(any(c["path"] == "/rationale" for c in result["changes"]))
            index = model._trace_input_paths
            trace_diff._trace_input_path(model, current["id"])
            self.assertIs(model._trace_input_paths, index)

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
            explicit = trace_diff.compare(model, root, current["id"], "HEAD", old_path=".sael/traces/link.json")
            self.assertEqual(explicit["scope"], "explicit_path")
            self.assertEqual(explicit["changes"][0]["path"], "/rationale")
            removed = SimpleNamespace(root=root, records={}, inputs={}, snapshot_id="snapshot")
            result = trace_diff.compare(removed, root, current["id"], "HEAD", old_path=".sael/traces/link.json")
            self.assertEqual(result["changes"][0]["kind"], "remove")
            for invalid in ("../link.json", ".sael/../link.json", "/.sael/link.json",
                            ".sael\\traces\\link.json", "other/link.json", ".sael/missing.json"):
                with self.assertRaises(ValueError):
                    trace_diff.compare(removed, root, current["id"], "HEAD", old_path=invalid)
            with self.assertRaises(ValueError):
                trace_diff.compare(removed, root, current["id"], "HEAD")
            with self.assertRaises(ValueError):
                trace_diff.compare(model, root, current["id"], "--help")
            model.inputs = {path: (None, current)}
            current["id"] = "TR-DIFFERENT"
            model.records = {"TR-DIFFERENT": current}
            with self.assertRaises(ValueError):
                trace_diff.compare(model, root, "TR-DIFFERENT", "HEAD")
            with self.assertRaises(ValueError):
                trace_diff.compare(removed, root, "TR-DIFFERENT", "HEAD", old_path=".sael/traces/link.json")
            canonical = path.with_name(original["id"] + ".json")
            canonical.write_text(json.dumps(original), encoding="utf8")
            git("add", "-f", canonical.relative_to(root).as_posix())
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "canonical")
            renamed = copy.deepcopy(original)
            renamed["rationale"] = "Renamed link"
            model.records = {renamed["id"]: renamed}
            model.inputs = {new_path: (None, renamed)}
            found = trace_diff.compare(model, root, renamed["id"], "HEAD")
            self.assertEqual(found["scope"], "discovered_path")
            self.assertEqual(found["comparedPath"], canonical.relative_to(root).as_posix())
            deleted = trace_diff.compare(removed, root, renamed["id"], "HEAD")
            self.assertFalse(deleted["currentPresent"])
            self.assertEqual(deleted["changes"][0]["kind"], "remove")


if __name__ == "__main__":
    unittest.main()
