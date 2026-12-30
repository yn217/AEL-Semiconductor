from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import onboarding_dryrun as od


class OnboardingDryRunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "legacy"
        (self.root / "specs").mkdir(parents=True)
        (self.root / "rtl").mkdir()
        (self.root / "specs" / "a.md").write_text("# A\n", encoding="utf8")
        (self.root / "rtl" / "a.sv").write_text("module a; endmodule\n", encoding="utf8")
        (self.root / "notes.xlsx").write_bytes(b"\x00\x01")

    def register(self):
        subprocess.run([sys.executable, str(ROOT / "sael.py"), "init", "--root", str(self.root),
                        "--spec", "specs/a.md", "--rtl", "rtl/a.sv", "--no-requirements"],
                       check=True, capture_output=True)

    def test_normal_reports_unregistered_and_leaves_tree_unchanged(self):
        before = od.snapshot(self.root)
        out = od.dry_run(self.root)
        self.assertEqual(before, od.snapshot(self.root))
        self.assertTrue(out["sourceHashesUnchanged"])
        by = {e["path"]: e for e in out["entries"]}
        self.assertEqual(by["specs/a.md"]["disposition"], "unregistered")
        self.assertEqual(by["rtl/a.sv"]["disposition"], "unregistered")
        self.assertEqual(by["notes.xlsx"]["disposition"], "unsupported")
        self.assertEqual(len(out["plannedSidecars"]), 2)
        self.assertFalse((self.root / ".sael").exists())

    def test_registered_artifact_is_not_planned_again(self):
        self.register()
        out = od.dry_run(self.root)
        by = {e["path"]: e for e in out["entries"]}
        self.assertEqual(by["specs/a.md"]["disposition"], "registered")
        self.assertEqual(by["specs/a.md"]["state"], "unchanged")
        self.assertEqual(out["plannedSidecars"], [])

    def test_changed_registered_source_and_broken_sidecar_are_reported(self):
        self.register()
        (self.root / "specs" / "a.md").write_text("# changed\n", encoding="utf8")
        (self.root / ".sael" / "artifacts" / "bad.json").write_text("{", encoding="utf8")
        out = od.dry_run(self.root)
        by = {e["path"]: e for e in out["entries"]}
        self.assertEqual(by["specs/a.md"]["state"], "digest_differs")
        self.assertEqual(len(out["problems"]), 1)

    def test_missing_root_rejected(self):
        with self.assertRaises(ValueError):
            od.dry_run(self.root / "nope")
        self.assertEqual(od.main([str(self.root / "nope")]), 2)

    def test_duplicate_registration_is_not_selected_by_file_order(self):
        folder = self.root / '.sael' / 'artifacts'
        folder.mkdir(parents=True)
        for name in ('one', 'two'):
            (folder / (name + '.json')).write_text(json.dumps(dict(path='specs/a.md', contentHash=name)), encoding='utf8')
        result = od.dry_run(self.root)
        entry = next(e for e in result['entries'] if e['path'] == 'specs/a.md')
        self.assertEqual(entry['state'], 'conflicting_registration')
        self.assertNotIn('plannedSidecar', entry)
        self.assertTrue(any('Duplicate artifact path' in p for p in result['problems']))

    def test_existing_planned_sidecar_is_never_overwritten(self):
        first = od.dry_run(self.root)
        target = next(e['plannedSidecar'] for e in first['entries'] if e['path'] == 'specs/a.md')
        sidecar = self.root / target
        sidecar.parent.mkdir(parents=True)
        sidecar.write_text('{broken', encoding='utf8')
        result = od.dry_run(self.root)
        entry = next(e for e in result['entries'] if e['path'] == 'specs/a.md')
        self.assertEqual(entry['disposition'], 'blocked')
        self.assertNotIn(target, result['plannedSidecars'])
        self.assertEqual(sidecar.read_text(encoding='utf8'), '{broken')


if __name__ == "__main__":
    unittest.main()

class LinkedSidecarTest(unittest.TestCase):
    def test_linked_sidecar_directory_is_not_read(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            outside = Path(tmp) / "outside"
            root.mkdir()
            outside.mkdir()
            try:
                (root / ".sael").symlink_to(outside, target_is_directory=True)
            except OSError:
                self.skipTest("Directory symlinks unavailable")
            result = od.dry_run(root)
            self.assertIn("Linked sidecar directory denied", result["problems"])
            self.assertTrue(result["sourceHashesUnchanged"])
