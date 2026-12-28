import shutil
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import project_backup as pb

ADD_B = {1: "ALTER TABLE t ADD COLUMN b"}


def mkdb(path, v=1):
    with closing(sqlite3.connect(path)) as db:
        db.executescript(f"CREATE TABLE t(a); INSERT INTO t VALUES(1); PRAGMA user_version={v};")


def ver(path):
    with closing(sqlite3.connect(path)) as db:
        return db.execute("PRAGMA user_version").fetchone()[0], [r[1] for r in db.execute("PRAGMA table_info(t)")]


class BackupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.proj = self.tmp / "p"
        (self.proj / "specs").mkdir(parents=True)
        (self.proj / "specs/a.md").write_text("spec", encoding="utf8")
        (self.proj / "rtl.sv").write_text("module m; endmodule", encoding="utf8")
        (self.proj / "credentials.json").write_text("secret", encoding="utf8")

    def code(self, fn, *a, **k):
        with self.assertRaises(pb.BackupError) as c:
            fn(*a, **k)
        return c.exception.code

    def test_backup_excludes_secrets_and_roundtrips(self):
        b = self.tmp / "b"
        m = pb.create_backup(self.proj, b, "p1")
        self.assertEqual({e["relativePath"] for e in m["files"]}, {"specs/a.md", "rtl.sv"})
        t = self.tmp / "t"
        r = pb.restore(b, t, "p1")
        self.assertEqual(r["activationState"], "activated")
        self.assertEqual((t / "rtl.sv").read_text(encoding="utf8"), "module m; endmodule")
        self.assertFalse((t / "credentials.json").exists())

    def test_corrupt_and_missing_rejected_and_target_kept(self):
        b = self.tmp / "b"
        pb.create_backup(self.proj, b)
        t = self.tmp / "t"
        t.mkdir()
        (t / "keep").write_text("old")
        (b / "files/rtl.sv").write_text("tampered")
        self.assertTrue(self.code(pb.restore, b, t, overwrite_approved=True).startswith("hash_mismatch"))
        self.assertEqual((t / "keep").read_text(), "old")
        (b / "files/rtl.sv").unlink()
        self.assertTrue(self.code(pb.verify_backup, b).startswith("file_missing"))

    def test_extra_file_and_manifest_missing(self):
        b = self.tmp / "b"
        pb.create_backup(self.proj, b)
        (b / "files/x").write_text("x")
        self.assertEqual(self.code(pb.verify_backup, b), "unlisted_file")
        (b / pb.MANIFEST).unlink()
        self.assertEqual(self.code(pb.verify_backup, b), "manifest_missing")

    def test_space_overwrite_and_project_mismatch(self):
        b = self.tmp / "b"
        self.assertEqual(self.code(pb.create_backup, self.proj, b, free_bytes=1), "insufficient_space")
        self.assertFalse(b.exists())
        pb.create_backup(self.proj, b, "p1")
        self.assertEqual(self.code(pb.restore, b, self.tmp / "t", "other"), "project_mismatch")
        self.assertEqual(self.code(pb.restore, b, self.proj), "overwrite_not_approved")
        self.assertTrue(pb.restore(b, self.proj, overwrite_approved=True)["previousKept"])

    def test_migrate_multiple_dbs_and_rollback(self):
        a, c = self.tmp / "a.db", self.tmp / "c.db"
        mkdb(a)
        mkdb(c)
        pb.migrate_databases([a, c], ADD_B, 2)
        self.assertEqual((ver(a), ver(c)), ((2, ["a", "b"]), (2, ["a", "b"])))
        pb.rollback_databases([a, c])
        self.assertEqual((ver(a), ver(c)), ((1, ["a"]), (1, ["a"])))

    def test_migrate_failures_leave_originals(self):
        a, c = self.tmp / "a.db", self.tmp / "c.db"
        mkdb(a)
        mkdb(c, 5)
        self.assertEqual(self.code(pb.migrate_databases, [a, c], ADD_B, 2), "newer_schema:c.db")
        self.assertEqual(ver(a), (1, ["a"]))
        c.unlink()
        mkdb(c, 1)
        self.assertEqual(self.code(pb.migrate_databases, [a, c], ADD_B, 2, interrupt_after=1), "interrupted")
        self.assertEqual((ver(a), ver(c)), ((1, ["a"]), (1, ["a"])))
        with self.assertRaises(sqlite3.Error):
            pb.migrate_databases([a], {1: "ALTER TABLE nope ADD COLUMN b"}, 2)
        self.assertEqual(ver(a), (1, ["a"]))
        self.assertEqual(self.code(pb.migrate_databases, [a], {}, 2), "no_migration_path:a.db:1")

    def test_release_decision_never_passes_unknown(self):
        self.assertEqual(pb.release_decision({})["verdict"], "not_evaluated")
        self.assertEqual(pb.release_decision({"x": True, "y": None})["verdict"], "not_evaluated")
        self.assertEqual(pb.release_decision({"x": True, "y": False, "z": None})["verdict"], "blocked")
        self.assertEqual(pb.release_decision({"x": True})["verdict"], "ready")

    def test_rollback_rejects_corrupt_set_before_touching_any_database(self):
        a, c = self.tmp / "a.db", self.tmp / "c.db"
        mkdb(a); mkdb(c)
        pb.migrate_databases([a, c], ADD_B, 2)
        (self.tmp / "c.db.bak").write_bytes(b"corrupt")
        self.assertEqual(self.code(pb.rollback_databases, [a, c]), "backup_digest_mismatch:c.db")
        self.assertEqual((ver(a), ver(c)), ((2, ["a", "b"]), (2, ["a", "b"])))

    def test_rollback_swap_failure_restores_current_generation(self):
        a, c = self.tmp / "a.db", self.tmp / "c.db"
        mkdb(a); mkdb(c)
        pb.migrate_databases([a, c], ADD_B, 2)
        replace = pb.os.replace

        def fail_second(source, target):
            if Path(target) == c:
                raise OSError("swap failed")
            return replace(source, target)

        with patch.object(pb.os, "replace", side_effect=fail_second):
            with self.assertRaises(OSError):
                pb.rollback_databases([a, c])
        self.assertEqual((ver(a), ver(c)), ((2, ["a", "b"]), (2, ["a", "b"])))
        self.assertFalse(list(self.tmp.glob("*.rollback")))
        self.assertFalse(list(self.tmp.glob("*.recovery")))

    def test_release_requires_boolean_evidence_and_all_required_checks(self):
        decision = pb.release_decision({"a": "pass"}, required_checks=("a", "review"))
        self.assertEqual(decision["verdict"], "not_evaluated")
        self.assertEqual(decision["notEvaluated"], ["a", "review"])

    def test_release_inspects_database_versions_and_backup_evidence(self):
        a, c = self.tmp / "a.db", self.tmp / "c.db"
        mkdb(a); mkdb(c)
        pb.migrate_databases([a, c], ADD_B, 2)
        report = pb.inspect_migration_release([a, c], 2, required_checks=("review",))
        self.assertEqual(report["verdict"], "not_evaluated")
        self.assertEqual(report["databases"][0]["backupVersion"], 1)
        report = pb.inspect_migration_release([a, c], 2, ("review",), {"review": True})
        self.assertEqual(report["verdict"], "ready")
        c.with_name(c.name + ".bak").write_bytes(b"corrupt")
        report = pb.inspect_migration_release([a, c], 2, ("review",), {"review": True})
        self.assertEqual(report["verdict"], "blocked")
        self.assertEqual(report["databases"][1]["issues"][0]["reason"], "backup_digest_mismatch")
        self.assertEqual(pb.inspect_migration_release([], 2)["verdict"], "not_evaluated")

    def test_release_cli_distinguishes_missing_review_and_invalid_checks(self):
        a = self.tmp / "a.db"
        mkdb(a)
        pb.migrate_databases([a], ADD_B, 2)
        output = io.StringIO()
        with redirect_stdout(output):
            status = pb.main(["--target-version", "2", "--required-check", "review", str(a)])
        self.assertEqual(status, 3)
        self.assertEqual(json.loads(output.getvalue())["notEvaluated"], ["review"])
        checks = self.tmp / "checks.json"
        checks.write_text('{"review":"pass"}', encoding="utf-8")
        with redirect_stderr(io.StringIO()):
            self.assertEqual(pb.main(["--target-version", "2", "--checks", str(checks), str(a)]), 2)


if __name__ == "__main__":
    unittest.main()
