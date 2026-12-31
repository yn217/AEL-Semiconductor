import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import backup_recovery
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
        with self.assertRaisesRegex(br.BackupError, "no files"):
            self.make(include_dirty=False)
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


FILES = {"rtl/fifo.sv": ("source", b"module fifo; endmodule\n"),
         "specs/fifo.md": ("sidecar", b"# fifo\n"),
         "cfg/app.json": ("config", b"{}")}


def make_backup(root, schemas=None, fmt=1, extra=None):
    source = root / "backup-source"
    destination = root / "backups"
    destination.mkdir(exist_ok=True)
    for rel, (_, data) in FILES.items():
        path = source / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    manifest = br.create_backup(source, [dict(path=p, kind=k) for p, (k, _) in FILES.items()],
                                destination, destination_approved=True, project_id="P",
                                schema_versions={k: str(v) for k, v in (schemas or {"model": 1}).items()})
    backup = destination / manifest["backupId"]
    manifest["formatVersion"] = fmt
    for rel, (kind, data) in (extra or {}).items():
        path = backup / "files" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        manifest["files"].append(dict(relativePath=rel, kind=kind, byteLength=len(data),
                                      sha256=hashlib.sha256(data).hexdigest(), required=True))
    scope = [(f["relativePath"], f["kind"], f["sha256"]) for f in manifest["files"]]
    manifest["scopeDigest"] = hashlib.sha256(json.dumps(scope).encode()).hexdigest()
    (backup / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return backup


def ok(_staging):
    return True


class RestoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        patcher = patch("project_write_lock.cache_dir", return_value=self.root / "cache")
        (self.root / "cache").mkdir()
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_restore(self, backup, target=None, **kw):
        kw.setdefault("supported_formats", (1,))
        kw.setdefault("supported_schemas", {"model": "1"})
        kw.setdefault("reindex", ok)
        kw.setdefault("compare", ok)
        kw.setdefault("inspect", ok)
        kw.setdefault("validate_schema", ok)
        return backup_recovery.restore(backup, target or self.root / "proj", **kw)

    def test_fresh_restore_activates_with_report_fields(self):
        report = self.run_restore(make_backup(self.root))
        for key in ("backupRef", "targetRoot", "preflightStatus", "missingFiles",
                    "invalidFiles", "versionIssues", "validationResult", "activationState"):
            self.assertIn(key, report)
        self.assertEqual(report["activationState"], "activated")
        self.assertEqual((self.root / "proj/rtl/fifo.sv").read_bytes(), FILES["rtl/fifo.sv"][1])
        self.assertIsNone(report["measurements"]["rpoTarget"])
        self.assertFalse(list(self.root.glob(".proj.restore-*")))

    def test_hash_corruption_refuses_activation(self):
        backup = make_backup(self.root)
        (backup / "files/rtl/fifo.sv").write_bytes(b"tampered")
        report = self.run_restore(backup)
        self.assertEqual(report["activationState"], "not-activated")
        self.assertEqual(report["invalidFiles"][0]["relativePath"], "rtl/fifo.sv")
        self.assertFalse((self.root / "proj").exists())

    def test_missing_required_file_reported(self):
        backup = make_backup(self.root)
        (backup / "files/specs/fifo.md").unlink()
        report = self.run_restore(backup)
        self.assertEqual(report["missingFiles"][0]["relativePath"], "specs/fifo.md")
        self.assertEqual(report["preflightStatus"], "failed")

    def test_unsafe_path_rejected(self):
        backup = make_backup(self.root)
        manifest = json.loads((backup / "manifest.json").read_text())
        manifest["files"][0]["relativePath"] = "../evil.txt"
        scope = [(f["relativePath"], f["kind"], f["sha256"]) for f in manifest["files"]]
        manifest["scopeDigest"] = hashlib.sha256(json.dumps(scope).encode()).hexdigest()
        (backup / "manifest.json").write_text(json.dumps(manifest))
        report = self.run_restore(backup)
        self.assertEqual(report["invalidFiles"][0]["reason"], "unsafe-path")
        self.assertEqual(report["activationState"], "not-activated")

    def test_insufficient_space_keeps_old_project_and_journals(self):
        target = self.root / "proj"
        target.mkdir()
        (target / "old.txt").write_text("old")
        report = self.run_restore(make_backup(self.root), target, approve_overwrite=True,
                                  pre_backup=lambda t: "pre", free_bytes=1)
        self.assertEqual(report["activationState"], "not-activated")
        self.assertEqual((target / "old.txt").read_text(), "old")
        journal = (self.root / ".proj.recovery-journal.jsonl").read_text()
        self.assertIn("insufficient-space", journal)

    def test_overwrite_requires_approval_and_pre_backup(self):
        target = self.root / "proj"
        target.mkdir()
        (target / "old.txt").write_text("old")
        backup = make_backup(self.root)
        self.assertEqual(self.run_restore(backup, target)["activationState"], "not-activated")
        report = self.run_restore(backup, target, approve_overwrite=True)
        self.assertEqual(report["activationState"], "not-activated")
        self.assertTrue((target / "old.txt").exists())

    def test_approved_overwrite_swaps_and_retains_previous(self):
        target = self.root / "proj"
        target.mkdir()
        (target / "old.txt").write_text("old")
        report = self.run_restore(make_backup(self.root), target, approve_overwrite=True,
                                  pre_backup=lambda t: "pre-ref")
        self.assertEqual(report["activationState"], "activated")
        self.assertEqual(report["preBackupRef"], "pre-ref")
        self.assertFalse((target / "old.txt").exists())
        self.assertEqual((Path(report["retainedPrevious"]) / "old.txt").read_text(), "old")

    def test_failed_pre_backup_keeps_old(self):
        target = self.root / "proj"
        target.mkdir()
        (target / "old.txt").write_text("old")

        def boom(_):
            raise OSError("disk")
        report = self.run_restore(make_backup(self.root), target, approve_overwrite=True,
                                  pre_backup=boom)
        self.assertEqual(report["activationState"], "not-activated")
        self.assertTrue((target / "old.txt").exists())

    def test_reindex_or_compare_failure_keeps_old(self):
        target = self.root / "proj"
        target.mkdir()
        (target / "old.txt").write_text("old")
        report = self.run_restore(make_backup(self.root), target, approve_overwrite=True,
                                  pre_backup=lambda t: "p", compare=lambda s: {"ok": False})
        self.assertEqual(report["validationResult"]["comparison"], "fail")
        self.assertEqual(report["activationState"], "not-activated")
        self.assertTrue((target / "old.txt").exists())
        self.assertFalse(list(self.root.glob(".proj.restore-*")))

    def test_missing_id_reference_inspection_is_unknown(self):
        report = self.run_restore(make_backup(self.root), inspect=None)
        self.assertEqual(report["validationResult"]["ids"], "unknown")
        self.assertEqual(report["activationState"], "not-activated")

    def test_missing_reindex_is_unknown_not_pass(self):
        report = self.run_restore(make_backup(self.root), reindex=None)
        self.assertEqual(report["validationResult"]["reindex"], "unknown")
        self.assertEqual(report["activationState"], "not-activated")

    def test_schema_difference_needs_migration(self):
        backup = make_backup(self.root, schemas={"model": 0})
        report = self.run_restore(backup)
        self.assertEqual(report["versionIssues"][0]["kind"], "schema-differs")
        self.assertEqual(report["activationState"], "not-activated")
        calls = []
        report = self.run_restore(backup, migrate=lambda s, v: calls.append(s))
        self.assertEqual(len(calls), 1)
        self.assertEqual(report["validationResult"]["migration"], "pass")
        self.assertEqual(report["activationState"], "activated")

    def test_unsupported_or_unverified_format_refused(self):
        backup = make_backup(self.root, fmt=9)
        self.assertEqual(self.run_restore(backup)["activationState"], "not-activated")
        report = self.run_restore(backup, supported_formats=None)
        self.assertEqual(report["versionIssues"][0]["kind"], "format-unverified")
        self.assertEqual(report["activationState"], "not-activated")

    def test_derived_index_damage_is_rebuilt_not_blocking(self):
        backup = make_backup(self.root, extra={"idx/a.db": ("index", b"index")})
        (backup / "files/idx/a.db").write_bytes(b"corrupt")
        report = self.run_restore(backup)
        self.assertEqual(report["activationState"], "activated")
        self.assertTrue(any("rebuild" in d for d in report["diagnostics"]))
        self.assertFalse((self.root / "proj/idx/a.db").exists())

    def test_permission_error_during_copy_journaled_old_kept(self):
        target = self.root / "proj"
        target.mkdir()
        (target / "old.txt").write_text("old")
        backup = make_backup(self.root)
        with patch("backup_recovery.shutil.copyfile", side_effect=PermissionError("denied")):
            report = self.run_restore(backup, target, approve_overwrite=True,
                                      pre_backup=lambda t: "p")
        self.assertEqual(report["activationState"], "not-activated")
        self.assertTrue((target / "old.txt").exists())
        self.assertIn("permission", (self.root / ".proj.recovery-journal.jsonl").read_text())
        self.assertFalse(list(self.root.glob(".proj.restore-*")))

    def test_interruption_is_journaled_and_cleaned(self):
        def stop(_):
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.run_restore(make_backup(self.root), reindex=stop)
        self.assertIn("interrupted", (self.root / ".proj.recovery-journal.jsonl").read_text())
        self.assertFalse((self.root / "proj").exists())
        self.assertFalse(list(self.root.glob(".proj.restore-*")))

    def test_old_run_freshness_rejudged_never_pass(self):
        sha = hashlib.sha256(FILES["rtl/fifo.sv"][1]).hexdigest()
        runs = [{"runId": "r1", "inputDigests": {"rtl/fifo.sv": sha}},
                {"runId": "r2", "inputDigests": {"rtl/fifo.sv": "0" * 64}},
                {"runId": "r3"}]
        report = self.run_restore(make_backup(self.root), runs=runs)
        states = {r["runId"]: r["freshness"] for r in report["runFreshness"]}
        self.assertEqual(states, {"r1": "digest-match", "r2": "stale", "r3": "unknown"})
        self.assertTrue(all(r["autoPass"] is False for r in report["runFreshness"]))

    def test_project_mismatch_and_bad_manifest(self):
        backup = make_backup(self.root)
        self.assertEqual(self.run_restore(backup, expected_project_id="Q")["preflightStatus"],
                         "invalid")
        (backup / "manifest.json").write_text("{")
        self.assertEqual(self.run_restore(backup)["preflightStatus"], "invalid")


if __name__ == "__main__":
    unittest.main()
