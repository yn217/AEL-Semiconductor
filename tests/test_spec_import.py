from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import spec_import


class SpecImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "project"
        subprocess.run([sys.executable, str(ROOT / "sael.py"), "init", "--root", str(self.root)],
                       check=True, capture_output=True)
        self.path = self.root / "specs" / "extra.md"
        self.path.write_text("# Extra\n\n## REQ-EXTRA-001 Gate\n\nAccept when enabled.\n", encoding="utf8")
        self.model = model_loader.load(self.root)
        self.names = ["specs/extra.md"]

    def test_preview_apply_and_repeat(self):
        before = self.path.read_bytes()
        report, records = spec_import.plan(self.model, self.names)
        self.assertEqual(report["entries"][0]["state"], "new")
        self.assertEqual(len(records), 3)
        spec_import.apply(self.model, self.names, self.model.snapshot_id, report["planDigest"])
        self.assertEqual(self.path.read_bytes(), before)
        current = model_loader.load(self.root)
        self.assertIn("REQ-EXTRA-001", current.records)
        again, records = spec_import.plan(current, self.names)
        self.assertEqual(again["entries"][0]["state"], "unchanged")
        self.assertFalse(records)

    def test_changed_preview_and_duplicate_are_rejected(self):
        report, _ = spec_import.plan(self.model, self.names)
        self.path.write_text("## REQ-EXTRA-001 Gate\n\nChanged.\n", encoding="utf8")
        with self.assertRaises(ValueError):
            spec_import.apply(self.model, self.names, self.model.snapshot_id, report["planDigest"])
        self.path.write_text("## REQ-EXTRA-001\n\nFirst.\n\n## REQ-EXTRA-001\n\nSecond.\n",
                             encoding="utf8")
        report, _ = spec_import.plan(self.model, self.names)
        self.assertTrue(report["problems"])
        with self.assertRaises(ValueError):
            spec_import.apply(self.model, self.names, self.model.snapshot_id, report["planDigest"])


if __name__ == "__main__":
    unittest.main()
