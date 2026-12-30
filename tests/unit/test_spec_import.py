from pathlib import Path
from tempfile import TemporaryDirectory
import os
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import spec_import
from source_index import Changed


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

    def test_long_paragraph_uses_multiple_resolvable_anchors(self):
        self.path.write_text("## REQ-EXTRA-001 Gate\n\n" +
                             "".join(f"Condition {i}.\n" for i in range(220)), encoding="utf8")
        report, records = spec_import.plan(self.model, self.names)
        preview, ids = spec_import.plan(self.model, self.names, collect_records=False)
        self.assertEqual(preview, report)
        self.assertEqual(set(ids), set(records))
        self.assertTrue(all(value is None for value in ids.values()))
        self.assertFalse(report["problems"])
        req = records["REQ-EXTRA-001"]
        self.assertEqual(len(req["sourceAnchors"]), 2)
        self.assertIn("Condition 219.", req["statement"])
        spec_import.apply(self.model, self.names, self.model.snapshot_id, report["planDigest"])
        current = model_loader.load(self.root)
        self.assertTrue(all(aid in current.resolved for aid in req["sourceAnchors"]))
        again, _ = spec_import.plan(current, self.names)
        self.assertEqual(again["entries"][0]["state"], "unchanged")

    def test_preview_apply_and_repeat(self):
        from unittest.mock import patch
        sources = {p: p.read_bytes() for p in self.root.rglob("*")
                   if p.is_file() and p.suffix.lower() in (".md", ".sv", ".svh")}
        with patch("socket.socket.connect", side_effect=AssertionError("Unexpected network access")):
            report, records = spec_import.plan(self.model, self.names)
            self.assertEqual(report["entries"][0]["state"], "new")
            self.assertEqual(len(records), 3)
            spec_import.apply(self.model, self.names, self.model.snapshot_id, report["planDigest"])
        self.assertEqual({p: p.read_bytes() for p in sources}, sources)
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

    def test_other_process_cannot_publish_and_stale_plan_is_rejected(self):
        report, _ = spec_import.plan(self.model, self.names)
        env = dict(os.environ, LOCALAPPDATA=self.tmp.name)
        script = ("import sys; from pathlib import Path; "
                  "from project_write_lock import publication_lock; "
                  "lock=publication_lock(Path(sys.argv[1])); lock.__enter__(); "
                  "print('locked', flush=True); sys.stdin.readline(); lock.__exit__(None,None,None)")
        from unittest.mock import patch
        with patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name}):
            with subprocess.Popen([sys.executable, "-c", script, str(self.root)], cwd=ROOT,
                                  env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True) as child:
                try:
                    self.assertEqual(child.stdout.readline().strip(), "locked")
                    with self.assertRaises(Changed):
                        spec_import.apply(self.model, self.names, self.model.snapshot_id, report["planDigest"])
                finally:
                    child.communicate("\n", timeout=10)
            spec_import.apply(self.model, self.names, self.model.snapshot_id, report["planDigest"])
            with self.assertRaises(Changed):
                spec_import.apply(self.model, self.names, self.model.snapshot_id, report["planDigest"])


if __name__ == "__main__":
    unittest.main()
