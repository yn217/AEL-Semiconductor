"""Focused negative cases for DIR-01 through DIR-05 relocation checks."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import dir01_tracked_inventory as inventory
import dir02_specs
import dir03_package_audit
import dir04_viewer_layout
import dir_paths
import contracts_ledger


class RelocationIntegrityTests(unittest.TestCase):
    def test_cross_ledger_collisions_and_unsafe_paths_are_rejected(self):
        for rows in (
            [("a.py", "new/a.py", "03"), ("A.py", "new/b.py", "03")],
            [("a.py", "new/A.py", "03"), ("b.py", "new/a.py", "03")],
            [("a.py", "../outside", "03")],
            [("a.py", "b.py", "03"), ("b.py", "c.py", "03")],
            [("a.py", "C:/outside", "03")],
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                dir_paths.unique_moves(rows)
        self.assertEqual(dir_paths.unique_moves([("a.py", "src/a.py", "03")]),
                         {"a.py": ("src/a.py", "03")})

    def test_inventory_summary_and_duplicate_evidence_are_verified(self):
        ledger = json.loads(inventory.DEFAULT.read_text(encoding="utf8"))
        ledger["summary"]["files"] += 1
        ledger["duplicate_groups"] = ledger["duplicate_groups"][:-1]
        errors = inventory.validate(ledger)
        self.assertIn("Inventory summary differs from entries", errors)
        self.assertIn("Duplicate groups differ from Git objects", errors)

    def test_spec_category_and_duplicate_are_rejected_before_reading_paths(self):
        row = dict(old_path="docs/a.md", new_path="specifications/product/a.md", category="unknown")
        self.assertTrue(any("category" in error for error in dir02_specs.check([row])))
        self.assertTrue(dir02_specs.check([row, copy.copy(row)]))

    def test_current_package_contract_and_viewer_mappings(self):
        self.assertEqual(dir03_package_audit.check(), [])
        self.assertEqual(contracts_ledger.check(), [])
        ledger, errors = dir04_viewer_layout.inspect()
        self.assertEqual(errors, [])
        self.assertIn("/multi-pane-panel.mjs", ledger["legacyAliases"])
        self.assertIn("features/spec-rtl/structured-edit-preview.mjs", ledger["files"])

    def test_viewer_alias_shadow_and_wrong_target_are_reported(self):
        _, errors = dir04_viewer_layout.inspect(
            ROOT / "viewer", canonical={"/a"}, legacy={"/a"},
            moved={"a": "app/app.js"}, resolve=lambda url: "app/app.js")
        self.assertIn("canonical URL shadows legacy alias: /a", errors)


if __name__ == "__main__":
    unittest.main()
