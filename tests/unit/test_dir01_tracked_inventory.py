"""Focused checks for the immutable DIR-01 inventory."""
import copy
import json
import pathlib
import sys
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import dir01_tracked_inventory as inventory


class TrackedInventoryTests(unittest.TestCase):
    def test_committed_ledger_covers_baseline(self):
        ledger = json.loads(inventory.DEFAULT.read_text(encoding="utf-8"))
        self.assertEqual(inventory.validate(ledger), [])
        self.assertEqual(ledger["summary"]["files"], len(ledger["entries"]))
        self.assertEqual(ledger["summary"]["holds"], 0)
        self.assertTrue(ledger["duplicate_groups"])
        self.assertTrue(any(e["depends_on"] for e in ledger["entries"]))

    def test_static_imports_resolve_local_modules_only(self):
        files = {"src/sael/a.py": (), "src/sael/b.py": (), "viewer/b.js": ()}
        modules = {"sael.a": "src/sael/a.py", "sael.b": "src/sael/b.py"}
        deps, kind = inventory.dependencies(
            "src/sael/a.py", b"from . import b\nimport external\n", files, modules
        )
        self.assertEqual((deps, kind), (["src/sael/b.py"], "static-python-imports"))
        deps, kind = inventory.dependencies(
            "viewer/a.js", b"import x from './b.js';", files, modules
        )
        self.assertEqual((deps, kind), (["viewer/b.js"], "static-relative-js-imports"))
        self.assertEqual(inventory.dependencies("x.py", b"def :", files, modules)[1], "parse-unavailable")

    def test_rejects_missing_duplicate_unsafe_and_unexplained_entries(self):
        files = {"a.py": ("100644", "blob", "abc")}
        entry = {
            "old_path": "a.py", "new_path": "a.py", "category": "root-python",
            "status": "unknown", "action": "retain", "hold_reason": None,
            "git_mode": "100644", "git_type": "blob", "git_oid": "abc",
            "depends_on": [],
        }
        ledger = {"base_sha": "fixture", "entries": [entry]}
        with patch.object(inventory, "tree", return_value=files):
            self.assertEqual(inventory.validate(ledger), [])
            invalid = copy.deepcopy(ledger)
            invalid["entries"].append(copy.deepcopy(entry))
            self.assertTrue(any("collision" in e for e in inventory.validate(invalid)))
            invalid["entries"] = []
            self.assertTrue(inventory.validate(invalid))
            invalid["entries"] = [dict(entry, new_path="../escape", action="hold",
                                       category="unclassified", depends_on=["missing"])]
            errors = inventory.validate(invalid)
            self.assertTrue(any("Unsafe" in e for e in errors))
            self.assertTrue(any("hold" in e.lower() for e in errors))
            self.assertTrue(any("dependency" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
