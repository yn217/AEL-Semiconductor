"""#67 / PRD-024: adopting a project must not change existing RTL, spec or verification files.
A copy of the real sync_fifo fixture (its RTL, spec, diagram, SVA and C++ files only) goes through dry-run, init, an index
dry-run, a full index and a model load; every pre-existing file keeps its bytes and mtime, and everything new is generated
output kept apart from the source folders."""
import hashlib
import os
import shutil
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import sael

SOURCES = ("specs", "rtl", "verif")
GENERATED = (".sael", ".sael-cache", "sael.project.yaml")


def snapshot(root):
    return {p.relative_to(root).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in sorted(root.rglob("*")) if p.is_file()}


class ExistingFilesUntouched(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        local = Path(temp.name).resolve() / "localappdata"                              # keep the offset-index cache out of the real profile
        local.mkdir()
        patch = unittest.mock.patch.dict(os.environ, {"LOCALAPPDATA": str(local), "XDG_CACHE_HOME": str(local)})
        patch.start()
        self.addCleanup(patch.stop)
        self.root = Path(temp.name).resolve() / "existing"
        self.root.mkdir()
        for name in SOURCES:
            shutil.copytree(ROOT / "examples" / "sync_fifo" / name, self.root / name)
        self.before = snapshot(self.root)
        self.assertTrue(self.before and all(key.split("/")[0] in SOURCES for key in self.before))

    def run_cli(self, *args):
        reply, status = sael.execute(sael.parse(list(args)))
        self.assertEqual(status, 0, reply)
        return reply

    def assert_sources_unchanged(self):
        now = snapshot(self.root)
        for key, value in self.before.items():
            self.assertEqual(now.get(key), value, key + " was changed or removed")
        return {key for key in now if key not in self.before}

    def test_dry_run_init_index_and_load_leave_every_existing_file_byte_and_mtime_identical(self):
        init = ["init", "--root", str(self.root), "--spec", "specs/fifo.md", "--rtl", "rtl/sync_fifo.sv", "--top", "sync_fifo"]
        self.run_cli(*init, "--dry-run")
        self.assertEqual(self.assert_sources_unchanged(), set())                       # a dry run writes nothing at all
        self.run_cli(*init)
        created = self.assert_sources_unchanged()
        self.assertTrue(created)
        self.run_cli("--project", str(self.root), "index", "--dry-run")
        self.assert_sources_unchanged()
        self.run_cli("--project", str(self.root), "index", "--full")
        model_loader.load(self.root)
        created = self.assert_sources_unchanged()
        self.assertIn("sael.project.yaml", created)
        for key in created:                                                             # generated output, apart from the sources
            self.assertTrue(key.split("/")[0] in GENERATED, key + " was written next to the sources")
            self.assertFalse(key.startswith(tuple(name + "/" for name in SOURCES)), key)

    def test_a_second_init_is_refused_and_still_touches_nothing_existing(self):
        init = ["init", "--root", str(self.root), "--spec", "specs/fifo.md", "--rtl", "rtl/sync_fifo.sv", "--top", "sync_fifo"]
        self.run_cli(*init)
        after_first = snapshot(self.root)
        with self.assertRaises(ValueError):
            self.run_cli(*init)
        self.assertEqual(snapshot(self.root), after_first)

    def test_import_spec_preview_and_apply_leave_existing_files_untouched_and_write_only_under_sidecar(self):
        self.run_cli("init", "--root", str(self.root), "--spec", "specs/fifo.md", "--rtl", "rtl/sync_fifo.sv", "--top", "sync_fifo")
        self.run_cli("--project", str(self.root), "index", "--full")
        self.assert_sources_unchanged()
        spec = self.root / "specs" / "fifo.md"                                          # the user adds a requirement after adoption
        extra = "\n### REQ-FIFO-900 追加要求\n\nユーザーが後から追加した要求。\n"
        spec.write_bytes(spec.read_bytes() + extra.encode("utf8"))
        self.before = snapshot(self.root)
        before_preview = snapshot(self.root)
        preview = self.run_cli("--project", str(self.root), "import-spec", "--file", "specs/fifo.md")
        self.assertEqual(snapshot(self.root), before_preview)                            # preview writes nothing
        self.assertIn("new", [entry["state"] for entry in preview["entries"]], preview)
        self.assertEqual(preview["problems"], [], preview)
        self.run_cli("--project", str(self.root), "import-spec", "--file", "specs/fifo.md", "--apply", preview["planDigest"])
        created = self.assert_sources_unchanged()
        written = [key for key in created if key not in before_preview]
        self.assertTrue(written)
        for key in written:
            self.assertTrue(key.split("/")[0] in GENERATED, key + " was written next to the sources")


if __name__ == "__main__":
    unittest.main()
