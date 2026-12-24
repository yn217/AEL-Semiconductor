from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backup_restore as br


class BackupRestoreTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.project = self.base / "proj"
        for name, text in {"rtl/fifo.sv": "module fifo;endmodule", ".sael/links/a.json": "{}",
                           ".sael/reviews/r.json": "{}", "evidence/run.log": "ok",
                           ".env": "SECRET=1", "provider-config.json": "{}",
                           ".sael-cache/index.db": "cache", "sael.json": "{}"}.items():
            path = self.project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf8")

    def make(self):
        return br.create(self.project, self.base / "bk")

    def test_roundtrip_and_default_exclusions(self):
        manifest = self.make()
        kinds = {f["relativePath"]: f["kind"] for f in manifest["files"]}
        self.assertEqual(kinds[".sael/links/a.json"], "sidecar")
        self.assertEqual(kinds[".sael/reviews/r.json"], "review")
        self.assertEqual(kinds["evidence/run.log"], "evidence")
        self.assertEqual(kinds["sael.json"], "config")
        self.assertEqual(kinds["rtl/fifo.sv"], "source")
        self.assertEqual(set(manifest["excludedRefs"]), {".env", "provider-config.json", ".sael-cache/index.db"})
        report = br.restore(self.base / "bk", self.base / "out")
        self.assertEqual(report["activationState"], "activated")
        self.assertEqual((self.base / "out/rtl/fifo.sv").read_text(encoding="utf8"), "module fifo;endmodule")
        self.assertFalse((self.base / "out/.env").exists())

    def test_hash_corruption_rejects_activation(self):
        self.make()
        (self.base / "bk/files/rtl/fifo.sv").write_text("tampered", encoding="utf8")
        report = br.restore(self.base / "bk", self.base / "out")
        self.assertEqual(report["activationState"], "not-activated")
        self.assertFalse((self.base / "out").exists())

    def test_incomplete_backup_is_invalid(self):
        self.make()
        (self.base / "bk" / br.MANIFEST).unlink()
        with self.assertRaises(ValueError):
            br.verify(self.base / "bk")

    def test_missing_and_extra_files_rejected(self):
        self.make()
        (self.base / "bk/files/evidence/run.log").unlink()
        with self.assertRaises(ValueError):
            br.verify(self.base / "bk")
        self.setUp()
        self.make()
        (self.base / "bk/files/extra.txt").write_text("x", encoding="utf8")
        with self.assertRaises(ValueError):
            br.verify(self.base / "bk")

    def test_interrupted_create_leaves_no_backup(self):
        with patch.object(br, "verify", side_effect=ValueError("interrupted")):
            with self.assertRaises(ValueError):
                self.make()
        self.assertFalse((self.base / "bk").exists())
        self.assertEqual([p.name for p in self.base.iterdir() if p.name.startswith(".backup")], [])

    def test_input_change_during_backup_fails(self):
        real = br.shutil.copyfile

        def mutate(src, dst):
            result = real(src, dst)
            if str(src).endswith("fifo.sv"):
                Path(src).write_text("changed", encoding="utf8")
            return result
        with patch.object(br.shutil, "copyfile", mutate):
            with self.assertRaises(ValueError):
                self.make()
        self.assertFalse((self.base / "bk").exists())

    def test_existing_target_needs_replace_and_keeps_old(self):
        self.make()
        out = self.base / "out"
        out.mkdir()
        (out / "old.txt").write_text("old", encoding="utf8")
        report = br.restore(self.base / "bk", out)
        self.assertEqual(report["activationState"], "not-activated")
        self.assertTrue((out / "old.txt").exists())
        report = br.restore(self.base / "bk", out, replace=True)
        self.assertEqual(report["activationState"], "activated")
        self.assertTrue((self.base / "out.previous/old.txt").exists())

    def test_failed_activation_restores_old_generation(self):
        self.make()
        out = self.base / "out"
        out.mkdir()
        (out / "old.txt").write_text("old", encoding="utf8")
        real = br.os.replace
        calls = []

        def flaky(src, dst):
            calls.append(src)
            if len(calls) == 2:
                raise OSError("disk")
            return real(src, dst)
        with patch.object(br.os, "replace", flaky):
            report = br.restore(self.base / "bk", out, replace=True)
        self.assertEqual(report["activationState"], "not-activated")
        self.assertTrue((out / "old.txt").exists())

    def test_backup_inside_project_rejected(self):
        with self.assertRaises(ValueError):
            br.create(self.project, self.project / "bk")


if __name__ == "__main__":
    unittest.main()
