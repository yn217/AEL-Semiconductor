"""docs/98 受入 (SYS-98-01..04, BKP-D01..D07) の試験。

backup_recovery モジュールは未実装。試験が前提とする仮APIは下記で、正式契約は
レビュー前。実装が無い間は各試験が失敗する(skip/xfailにしない)。
期待値は仕様と試験内のhashlib計算だけから作り、実装出力を写さない。

仮API (backup_recovery):
  create_backup(project_root, backup_dir, include_dirty=None, interrupt_after=None,
                free_bytes=None) -> manifest dict
      manifest: backupId, formatVersion, projectId, snapshotRefs, schemaVersions,
                files[{relativePath,kind,byteLength,sha256,required}],
                excludedRefs[], dirtySources[], scopeDigest
      例外 BackupError(code) を失敗時に送出
  verify_backup(backup_dir) -> {valid: bool, invalidFiles: [], missingFiles: []}
  restore(backup_dir, target_root, free_bytes=None, expect_snapshot=None,
          expect_profile=None, migrate=None) -> RestoreReport dict
      RestoreReport: preflightStatus, missingFiles, invalidFiles, versionIssues,
                     validationResult, activationState('activated'|'rejected')
  rebuild_index(project_root) -> dict(table -> sorted rows)
"""

import sys as _fixture_sys
from pathlib import Path as _FixturePath
_fixture_sys.path.insert(0, str(_FixturePath(__file__).resolve().parents[1]))
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
CONTRACTS = ROOT / "tests" / "contracts"


def load_module():
    try:
        import backup_recovery_fixture_adapter as backup_recovery
    except ImportError as exc:
        raise AssertionError(f"backup_recovery 未実装 (docs/98): {exc}")
    return backup_recovery


def sha(data):
    return hashlib.sha256(data).hexdigest()


FILES = {
    "specs/fifo.md": (b"# FIFO spec\nDEPTH=4\n", "source"),
    "rtl/fifo.sv": (b"module fifo; endmodule\n", "source"),
    "sidecar/anchors.json": (b'{"anchors":[]}\n', "sidecar"),
    "review/approvals.json": (b'{"approved":[]}\n', "review"),
    "evidence/run1.json": (b'{"run":1}\n', "evidence"),
    "config/workbench.json": (b'{"profile":"p1"}\n', "config"),
}
SECRET = "config/credentials.env"


def make_project(root, secret=True, dirty=()):
    root = Path(root)
    for rel, (data, _) in FILES.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    if secret:
        (root / SECRET).write_bytes(b"API_KEY=do-not-copy\n")
    for rel in dirty:
        (root / rel).write_bytes(FILES[rel][0] + b"// uncommitted edit\n")
    (root / "index").mkdir(exist_ok=True)
    (root / "index" / "index.json").write_text(json.dumps({"stale": True}))
    return root


def tree_digest(root):
    root = Path(root)
    return {str(p.relative_to(root)): sha(p.read_bytes())
            for p in sorted(root.rglob("*")) if p.is_file()}


class BackupRecoveryAcceptance(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bkp98-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.mod = load_module()
        self.project = make_project(self.tmp / "project")
        self.backup_dir = self.tmp / "backup"

    def make_backup(self, **kw):
        return self.mod.create_backup(self.project, self.backup_dir, **kw)

    def other_target(self, name="restore"):
        target = self.tmp / name
        make_project(target, secret=False)
        (target / "specs/fifo.md").write_bytes(b"# OLD live project\n")
        return target

    # BKP-D01
    def test_bkp_d01_dirty_source_scope_is_explicit(self):
        shutil.rmtree(self.project)
        make_project(self.project, dirty=["rtl/fifo.sv"])
        included = self.make_backup(include_dirty=True)
        self.assertIn("rtl/fifo.sv", included["dirtySources"])
        entry = {f["relativePath"]: f for f in included["files"]}["rtl/fifo.sv"]
        self.assertEqual(entry["sha256"], sha(FILES["rtl/fifo.sv"][0] + b"// uncommitted edit\n"))
        shutil.rmtree(self.backup_dir)
        excluded = self.make_backup(include_dirty=False)
        self.assertIn("rtl/fifo.sv", excluded["dirtySources"])
        self.assertTrue(any("rtl/fifo.sv" in str(r) for r in excluded["excludedRefs"]))
        self.assertNotIn("rtl/fifo.sv", [f["relativePath"] for f in excluded["files"]])
        shutil.rmtree(self.backup_dir)
        with self.assertRaises(self.mod.BackupError):
            self.make_backup(include_dirty=None)  # 暗黙の既定は許さない

    def test_bkp_d01_clean_project_has_no_dirty_sources(self):
        manifest = self.make_backup(include_dirty=False)
        self.assertEqual(manifest["dirtySources"], [])

    # BKP-D02 / SYS-98-01 (書込中断)
    def test_bkp_d02_interrupted_backup_is_invalid(self):
        with self.assertRaises(self.mod.BackupError):
            self.make_backup(include_dirty=False, interrupt_after=2)
        report = self.mod.verify_backup(self.backup_dir) if self.backup_dir.exists() else {"valid": False}
        self.assertFalse(report["valid"])
        target = self.other_target()
        before = tree_digest(target)
        if self.backup_dir.exists():
            result = self.mod.restore(self.backup_dir, target)
            self.assertEqual(result["activationState"], "rejected")
        self.assertEqual(tree_digest(target), before)

    def test_bkp_d02_complete_backup_is_valid(self):
        self.make_backup(include_dirty=False)
        self.assertTrue(self.mod.verify_backup(self.backup_dir)["valid"])

    # BKP-D03 / SYS-98-01 (欠落artifact)
    def test_bkp_d03_hash_corruption_rejects_activation(self):
        self.make_backup(include_dirty=False)
        victim = next(p for p in self.backup_dir.rglob("anchors.json"))
        victim.write_bytes(b'{"anchors":["tampered"]}\n')
        target = self.other_target()
        before = tree_digest(target)
        result = self.mod.restore(self.backup_dir, target)
        self.assertEqual(result["activationState"], "rejected")
        self.assertTrue(any("anchors.json" in str(x) for x in result["invalidFiles"]))
        self.assertEqual(tree_digest(target), before)

    def test_bkp_d03_intact_backup_activates(self):
        self.make_backup(include_dirty=False)
        target = self.other_target()
        result = self.mod.restore(self.backup_dir, target)
        self.assertEqual(result["activationState"], "activated")
        self.assertEqual((target / "specs/fifo.md").read_bytes(), FILES["specs/fifo.md"][0])

    def test_sys_98_01_missing_required_artifact(self):
        self.make_backup(include_dirty=False)
        next(self.backup_dir.rglob("run1.json")).unlink()
        target = self.other_target()
        before = tree_digest(target)
        result = self.mod.restore(self.backup_dir, target)
        self.assertEqual(result["activationState"], "rejected")
        self.assertTrue(any("run1.json" in str(x) for x in result["missingFiles"]))
        self.assertEqual(tree_digest(target), before)

    # BKP-D04
    def test_bkp_d04_insufficient_space_keeps_old_project(self):
        self.make_backup(include_dirty=False)
        target = self.other_target()
        before = tree_digest(target)
        result = self.mod.restore(self.backup_dir, target, free_bytes=1)
        self.assertEqual(result["activationState"], "rejected")
        self.assertEqual(tree_digest(target), before)
        journal = list(target.parent.rglob("*journal*")) + list(target.rglob("*journal*"))
        self.assertTrue(journal, "容量不足がRecoveryJournalに残ること")

    def test_bkp_d04_backup_refuses_when_space_short(self):
        with self.assertRaises(self.mod.BackupError):
            self.make_backup(include_dirty=False, free_bytes=1)
        self.assertFalse(self.backup_dir.exists() and self.mod.verify_backup(self.backup_dir)["valid"])

    # BKP-D05
    def test_bkp_d05_secrets_excluded_by_default(self):
        manifest = self.make_backup(include_dirty=False)
        paths = [f["relativePath"] for f in manifest["files"]]
        self.assertNotIn(SECRET, paths)
        self.assertTrue(any(SECRET in str(r) for r in manifest["excludedRefs"]))
        for p in self.backup_dir.rglob("*"):
            if p.is_file():
                self.assertNotIn(b"do-not-copy", p.read_bytes())

    def test_bkp_d05_non_secret_config_is_included(self):
        manifest = self.make_backup(include_dirty=False)
        self.assertIn("config/workbench.json", [f["relativePath"] for f in manifest["files"]])

    # BKP-D06 / SYS-98-01 (旧版backup)
    def test_bkp_d06_old_backup_goes_through_migration(self):
        manifest = self.make_backup(include_dirty=False)
        mf = next(self.backup_dir.rglob("manifest*.json"))
        old = json.loads(mf.read_text())
        old["schemaVersions"] = {k: "0.0-old" for k in manifest["schemaVersions"]}
        mf.write_text(json.dumps(old))
        calls = []
        target = self.other_target()
        result = self.mod.restore(self.backup_dir, target,
                                  migrate=lambda m, files: calls.append(m) or True)
        self.assertEqual(len(calls), 1, "旧版は94の移行を経由すること")
        self.assertTrue(result["versionIssues"])

    def test_bkp_d06_old_backup_without_migration_rejected(self):
        manifest = self.make_backup(include_dirty=False)
        mf = next(self.backup_dir.rglob("manifest*.json"))
        old = json.loads(mf.read_text())
        old["schemaVersions"] = {k: "0.0-old" for k in manifest["schemaVersions"]}
        mf.write_text(json.dumps(old))
        target = self.other_target()
        before = tree_digest(target)
        result = self.mod.restore(self.backup_dir, target, migrate=lambda m, files: False)
        self.assertEqual(result["activationState"], "rejected")
        self.assertEqual(tree_digest(target), before)

    # BKP-D07 / SYS-98-01 (破損index)
    def test_bkp_d07_rebuilt_index_matches_original(self):
        self.make_backup(include_dirty=False)
        original = self.mod.rebuild_index(self.project)
        target = self.other_target()
        self.mod.restore(self.backup_dir, target)
        (target / "index" / "index.json").write_text("{corrupt")
        self.assertEqual(self.mod.rebuild_index(target), original)

    def test_bkp_d07_changed_source_changes_index(self):
        original = self.mod.rebuild_index(self.project)
        (self.project / "specs/fifo.md").write_bytes(b"# changed\n")
        self.assertNotEqual(self.mod.rebuild_index(self.project), original)

    # SYS-98-02
    def test_sys_98_02_mixed_snapshot_or_profile_rejected(self):
        manifest = self.make_backup(include_dirty=False)
        target = self.other_target()
        before = tree_digest(target)
        snap = manifest["snapshotRefs"][0] if manifest["snapshotRefs"] else "snap-a"
        for kw in (dict(expect_snapshot="other-" + str(snap)), dict(expect_profile="other-profile")):
            result = self.mod.restore(self.backup_dir, target, **kw)
            self.assertEqual(result["activationState"], "rejected", kw)
            self.assertEqual(tree_digest(target), before)

    def test_sys_98_02_matching_snapshot_accepted(self):
        manifest = self.make_backup(include_dirty=False)
        target = self.other_target()
        snap = manifest["snapshotRefs"][0]
        result = self.mod.restore(self.backup_dir, target, expect_snapshot=snap)
        self.assertEqual(result["activationState"], "activated")

    # SYS-98-03
    def test_sys_98_03_failure_is_explicit_and_canonical_protected(self):
        self.make_backup(include_dirty=False)
        before_project = tree_digest(self.project)
        next(self.backup_dir.rglob("fifo.sv")).write_bytes(b"corrupt")
        target = self.other_target()
        result = self.mod.restore(self.backup_dir, target)
        self.assertNotEqual(result["validationResult"], "pass")
        self.assertEqual(result["activationState"], "rejected")
        self.assertEqual(tree_digest(self.project), before_project)

    def test_sys_98_03_unsupported_format_is_not_success(self):
        self.make_backup(include_dirty=False)
        mf = next(self.backup_dir.rglob("manifest*.json"))
        m = json.loads(mf.read_text())
        m["formatVersion"] = "999"
        mf.write_text(json.dumps(m))
        result = self.mod.restore(self.backup_dir, self.other_target())
        self.assertEqual(result["activationState"], "rejected")
        self.assertNotIn(result["preflightStatus"], ("pass", "ok"))

    # SYS-98-04
    def test_sys_98_04_oracle_case_is_independent_and_unexecuted_not_pass(self):
        independent = json.loads((CONTRACTS / "backup-recovery-oracles.json").read_text("utf-8"))
        self.assertEqual({c["id"] for c in independent["cases"]}, {f"BKP-D0{i}" for i in range(1, 8)})
        for case in independent["cases"]:
            self.assertTrue(case["expected"] and case["tests"])
            for name in case["tests"]:
                self.assertTrue(name.startswith("test_") and callable(getattr(type(self), name, None)), name)
        oracles = json.loads((CONTRACTS / "system-integration-oracles.json").read_text("utf-8"))
        case = next(c for c in oracles["cases"] if c["id"] == "BKP-D03")
        self.assertNotEqual(case["input"]["manifestDigest"], case["input"]["observedDigest"])
        self.assertIs(case["expected"]["activate"], False)
        detail = json.loads((CONTRACTS / "system-integration-detail-cases.json").read_text("utf-8"))
        ids = {c["id"] for c in detail["cases"] if c["id"].startswith("BKP-D")}
        self.assertEqual(ids, {f"BKP-D0{i}" for i in range(1, 8)})
        # 実行証跡が無い間はnot_runのまま。passへ無断で書換えない
        statuses = {c["status"] for c in detail["cases"] if c["id"].startswith("BKP-D")}
        self.assertTrue(statuses <= {"not_run", "pass", "fail"})
        # 実行証跡(検証runのrecord)をbackupが保持し、restore後に自動PASSにならない
        self.make_backup(include_dirty=False)
        target = self.other_target()
        result = self.mod.restore(self.backup_dir, target)
        self.assertNotEqual(result.get("evidenceFreshness", "stale"), "pass")


if __name__ == "__main__":
    unittest.main()
