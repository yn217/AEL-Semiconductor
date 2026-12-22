import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backup_recovery as br


class BackupTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.project, self.dest, cache = base / "proj", base / "dest", base / "cache"
        for folder in (self.project, self.dest, cache):
            folder.mkdir()
        (self.project / "rtl.sv").write_text("module m; endmodule\n")
        (self.project / ".env").write_text("KEY=1\n")
        self.entries = [dict(path="rtl.sv", kind="source")]
        patcher = patch("source_index.cache_dir", return_value=cache)
        patcher.start()
        self.addCleanup(patcher.stop)

    def make(self, **kw):
        kw.setdefault("destination_approved", True)
        return br.create_backup(self.project, self.entries, self.dest, **kw)

    def test_normal_backup_verifies_and_excludes_secrets(self):
        self.entries.append(dict(path=".env", kind="config"))
        m = self.make()
        self.assertEqual([f["relativePath"] for f in m["files"]], ["rtl.sv"])
        self.assertEqual(m["excludedRefs"][0]["reason"], "secret-default-exclude")
        self.assertEqual(br.verify_backup(self.dest / m["backupId"]), (True, []))
        self.assertEqual([p.name for p in self.dest.iterdir()], [m["backupId"]])

    def test_plan_shows_scope_and_capacity_without_writing(self):
        plan = br.plan_backup(self.project, self.entries, self.dest)
        self.assertEqual(plan["totalBytes"], (self.project / "rtl.sv").stat().st_size)
        self.assertEqual(plan["destinationConfidentiality"], "unknown")
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_unapproved_destination_refused(self):
        with self.assertRaises(br.BackupError):
            self.make(destination_approved=False)
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_remote_destination_refused(self):
        with self.assertRaises(br.BackupError):
            br.create_backup(self.project, self.entries, "\\\\host\\share", destination_approved=True)

    def test_insufficient_capacity_refused(self):
        with patch("backup_recovery.shutil.disk_usage") as usage:
            usage.return_value.free = 1
            with self.assertRaises(br.BackupError):
                self.make()
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_input_change_during_backup_fails_and_leaves_nothing(self):
        real = br.shutil.copyfile

        def mutate(src, dst):
            real(src, dst)
            Path(src).write_text("changed\n")
        with patch("backup_recovery.shutil.copyfile", mutate):
            with self.assertRaises(br.InputChanged):
                self.make()
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_interrupted_backup_is_not_valid(self):
        with patch("backup_recovery.os.replace", side_effect=OSError("stop")):
            with self.assertRaises(OSError):
                self.make()
        self.assertEqual(list(self.dest.iterdir()), [])
        stale = self.dest / ("BKP-" + "0" * 32)
        stale.mkdir()
        self.assertFalse(br.verify_backup(stale)[0])
        self.assertFalse(br.verify_backup(self.dest / ".staging-x")[0])

    def test_hash_corruption_detected(self):
        m = self.make()
        d = self.dest / m["backupId"]
        (d / "files" / "rtl.sv").write_text("tampered")
        valid, issues = br.verify_backup(d)
        self.assertFalse(valid)
        self.assertTrue(issues[0].startswith("hash mismatch"))

    def test_dirty_requires_explicit_decision(self):
        self.entries[0]["dirty"] = True
        with self.assertRaises(br.BackupError):
            self.make()
        self.assertEqual(self.make(include_dirty=False)["files"], [])
        self.assertEqual(len(self.make(include_dirty=True)["files"]), 1)

    def test_bad_inputs_rejected(self):
        for entry in (dict(path="../x", kind="source"), dict(path="rtl.sv", kind="bogus"),
                      dict(path="nope.sv", kind="source"), dict(path="/abs", kind="source")):
            self.assertFalse(br.plan_backup(self.project, [entry], self.dest)["ok"], entry)
        self.entries[0]["kind"] = "bogus"
        with self.assertRaises(br.BackupError):
            self.make()

    def test_optional_missing_is_excluded_not_failed(self):
        self.entries.append(dict(path="gone.sv", kind="source", required=False))
        m = self.make()
        self.assertIn(dict(ref="gone.sv", reason="missing-optional"), m["excludedRefs"])

    def test_unsupported_manifest_version(self):
        m = self.make()
        d = self.dest / m["backupId"]
        text = (d / "manifest.json").read_text().replace('"formatVersion": 1', '"formatVersion": 99')
        (d / "manifest.json").write_text(text)
        self.assertFalse(br.verify_backup(d)[0])


if __name__ == "__main__":
    unittest.main()
