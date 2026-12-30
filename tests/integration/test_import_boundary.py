"""C20 (#145, AT-020): importing an existing document works on a temporary copy only.

Existing RTL / spec bytes stay identical, names outside the project are refused, and the
import makes no network connection. Nothing here targets external tools or production.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import socket
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import spec_import


def tree_hashes(root, skip=()):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()
            and not any(part in skip for part in p.relative_to(root).parts)}


class ImportBoundaryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "project"
        subprocess.run([sys.executable, str(ROOT / "sael.py"), "init", "--root", str(self.root)],
                       check=True, capture_output=True)
        (self.root / "specs" / "extra.md").write_text(
            "# Extra\n\n## REQ-EXTRA-001 Gate\n\nAccept when enabled.\n", encoding="utf8")
        self.model = model_loader.load(self.root)
        # Anything the project generates (index, db) is excluded; sources must not change.
        self.skip = {".sael", "index", "generated"}

    def test_existing_sources_keep_their_hashes_and_no_network_is_used(self):
        before = {k: v for k, v in tree_hashes(self.root, self.skip).items() if not k.startswith(".")}
        calls = []
        real = socket.socket.connect
        def guard(sock, address):
            calls.append(address)
            raise AssertionError("network connection attempted: %r" % (address,))
        socket.socket.connect = guard
        try:
            report, _ = spec_import.plan(self.model, ["specs/extra.md"])
            self.assertEqual(report["problems"], [])
            spec_import.apply(self.model, ["specs/extra.md"], self.model.snapshot_id, report["planDigest"])
        finally:
            socket.socket.connect = real
        self.assertEqual(calls, [])
        self.assertIn("REQ-EXTRA-001", model_loader.load(self.root).records)  # the import really happened
        after = {k: v for k, v in tree_hashes(self.root, self.skip).items() if not k.startswith(".")}
        for name, digest in before.items():
            self.assertEqual(after.get(name), digest, "source changed by import: " + name)

    def test_names_outside_the_project_are_refused(self):
        outside = Path(self.tmp.name) / "outside.md"
        outside.write_text("## REQ-OUT-001 Leak\n\nOutside the project.\n", encoding="utf8")
        before = outside.read_bytes()
        for name in ("../outside.md", str(outside), "specs/../../outside.md"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    spec_import.plan(self.model, [name])
        self.assertEqual(outside.read_bytes(), before)
        self.assertNotIn("REQ-OUT-001", model_loader.load(self.root).records)

    def test_heading_scan_rejects_changed_source_identity(self):
        path = self.root / 'specs' / 'extra.md'
        source = spec_import.open_source(path)
        path.write_text('## REQ-EXTRA-002 Changed\n\nDifferent source.\n', encoding='utf8')
        with self.assertRaises(spec_import.Changed):
            list(spec_import.checked_headings(self.root, 'specs/extra.md', source))


if __name__ == "__main__":
    unittest.main()
