import sqlite3
import json
import hashlib
import sys
import tempfile
import unittest
from unittest.mock import patch
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import backup_restore as br  # noqa: E402

H = "a" * 64


def make(path, role):
    with closing(sqlite3.connect(path)) as db:
        for d in br.DDL[role]:
            db.executescript(d.read_text(encoding="utf-8"))
        db.commit()


def run(db, sql, args=()):
    db.execute(sql, args)


def populate(root, project="P", snap="S", n_requests=1):
    paths = {r: root / f"{r}.db" for r in ("work", "registry", "index")}
    for r, p in paths.items():
        make(p, r)
    with closing(sqlite3.connect(paths["index"])) as db:
        db.execute("INSERT INTO snapshot VALUES(?,?,'r1',0,'default',?,'parser',1,'now','ready')", (snap, project, H))
        db.commit()
    with closing(sqlite3.connect(paths["work"])) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("INSERT INTO exploration_run VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   ("RUN", project, snap, "default", "PLAN", 1, H, 1, "paused", "1", "1", 0, "1", "{}", "t0", "t1"))
        db.execute("INSERT INTO work_request VALUES(?,?,?,?,?)", (project, "REQ", H, "RUN", '{"ok":1}'))
        db.commit()
    with closing(sqlite3.connect(paths["registry"])) as db:
        for i in range(n_requests):
            db.execute("INSERT INTO request_reservation VALUES(?,?,?,?,?,?,NULL,'p1',1,'committed','res',0)",
                       (project, f"REQ{i}", f"OP{i}", "actor", "act", H))
        db.commit()
    return paths


class BackupRestore(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.src = self.root / "src"
        self.src.mkdir()
        self.paths = populate(self.src)
        self.bak = self.root / "bak"

    def snapshot_files(self):
        return {p.name: p.read_bytes() for p in self.src.glob("*.db")}

    def test_unfinished_restore_journal_blocks_retry_without_modification(self):
        br.create_backup(self.paths, self.bak)
        journal = self.src.with_name(self.src.name + '.recovery-journal.json')
        journal.write_text('{"state":"staging"}', encoding='utf8')
        before = self.snapshot_files()
        self.assertIn('recovery_required', br.preview_database_restore(self.bak, self.src)['blockers'])
        with self.assertRaisesRegex(br.BackupRejected, 'recovery_required'):
            br.restore_databases(self.bak, self.src, approve_overwrite=True)
        self.assertEqual(journal.read_text(encoding='utf8'), '{"state":"staging"}')
        self.assertEqual(before, self.snapshot_files())

    def test_backup_hash_streams_large_files(self):
        path = self.root / "large.bin"
        expected = hashlib.sha256()
        with path.open("wb") as stream:
            for _ in range(5):
                chunk = b"x" * (1024 * 1024)
                stream.write(chunk)
                expected.update(chunk)
        with patch.object(Path, "read_bytes", side_effect=AssertionError("whole-file read")):
            self.assertEqual(br._sha(path), expected.hexdigest())

    def test_preview_is_read_only_and_detects_stale_registry_and_overlap(self):
        br.create_backup(self.paths, self.bak)
        before = self.snapshot_files()
        report = br.preview_database_restore(self.bak, self.src)
        self.assertEqual(report["preflightStatus"], "ready")
        self.assertTrue(report["overwriteApprovalRequired"])
        self.assertEqual(report["activationState"], "not_activated")
        self.assertEqual(before, self.snapshot_files())
        self.assertIn("overlapping_paths", br.preview_database_restore(self.bak, self.bak / "child")["blockers"])
        with self.assertRaisesRegex(br.BackupRejected, "overlapping_paths"):
            br.restore_databases(self.bak, self.bak / "child")
        with closing(sqlite3.connect(self.paths["registry"])) as db:
            db.execute("INSERT INTO request_reservation VALUES(?,?,?,?,?,?,NULL,'p1',1,'committed','res',0)",
                       ("P", "NEW", "NEWOP", "actor", "act", H))
            db.commit()
        report = br.preview_database_restore(self.bak, self.src)
        self.assertIn("stale_backup", report["blockers"])
        self.assertFalse(self.src.with_name(self.src.name + ".restore-staging").exists())

    def test_manifest_scope_and_duplicate_files_are_verified_before_activation(self):
        br.create_backup(self.paths, self.bak)
        manifest_path = self.bak / "manifest.json"
        original = json.loads(manifest_path.read_text(encoding="utf-8"))
        for changes, code in ((dict(snapshotRefs=["other"]), "snapshot_scope_mismatch"),
                              (dict(scopeDigest="0" * 64), "scope_digest_mismatch"),
                              (dict(files=original["files"] + original["files"][:1]), "duplicate_file")):
            manifest_path.write_text(json.dumps(dict(original, **changes)), encoding="utf-8")
            target = self.root / "target"
            with self.assertRaisesRegex(br.BackupRejected, code):
                br.restore(self.bak, target)
            self.assertFalse(target.exists())

    def test_backup_manifest_and_restore_roundtrip(self):
        before = self.snapshot_files()
        m = br.create_backup(self.paths, self.bak)
        self.assertEqual(self.snapshot_files(), before)
        self.assertEqual(m["projectIds"], ["P"])
        self.assertEqual({f["kind"] for f in m["files"]}, {"work", "registry", "index"})
        self.assertFalse(Path(str(self.bak) + ".staging").exists())
        target = self.root / "restored"
        rep = br.restore(self.bak, target)
        self.assertEqual(rep["activationState"], "activated")
        with closing(sqlite3.connect(target / "work.db")) as db:
            self.assertEqual(db.execute("SELECT response_json FROM work_request").fetchone(), ('{"ok":1}',))
        with closing(sqlite3.connect(target / "registry.db")) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM request_reservation").fetchone(), (1,))

    def test_interrupted_backup_is_not_valid(self):
        with self.assertRaisesRegex(br.BackupRejected, "injected_stop"):
            br.create_backup(self.paths, self.bak, _fail_after="registry")
        self.assertFalse(self.bak.exists())
        self.assertFalse(Path(str(self.bak) + ".staging").exists())
        with self.assertRaisesRegex(br.BackupRejected, "no_manifest"):
            br.verify_backup(self.bak)

    def test_unresolved_intent_and_active_run_block_backup(self):
        with closing(sqlite3.connect(self.paths["registry"])) as db:
            db.execute("UPDATE request_reservation SET state='reserved',result_ref=NULL")
            db.commit()
        with self.assertRaisesRegex(br.BackupRejected, "unresolved_intent"):
            br.create_backup(self.paths, self.bak)
        with closing(sqlite3.connect(self.paths["registry"])) as db:
            db.execute("UPDATE request_reservation SET state='committed',result_ref='r'")
            db.commit()
        with closing(sqlite3.connect(self.paths["work"])) as db:
            db.execute("UPDATE exploration_run SET state='running'")
            db.commit()
        with self.assertRaisesRegex(br.BackupRejected, "active_run"):
            br.create_backup(self.paths, self.bak)
        self.assertFalse(self.bak.exists())

    def test_mixed_project_and_snapshot_rejected(self):
        with closing(sqlite3.connect(self.paths["registry"])) as db:
            db.execute("INSERT INTO request_reservation VALUES('OTHER','X','OPX','a','act',?,NULL,'p1',1,'committed','r',0)", (H,))
            db.commit()
        with self.assertRaisesRegex(br.BackupRejected, "mixed_project"):
            br.create_backup(self.paths, self.bak)
        other = self.root / "o"
        other.mkdir()
        p2 = populate(other)
        with closing(sqlite3.connect(p2["index"])) as db:
            db.execute("UPDATE snapshot SET snapshot_id='OTHER-S'")
            db.commit()
        with self.assertRaisesRegex(br.BackupRejected, "mixed_snapshot"):
            br.create_backup(p2, self.root / "bak2")

    def test_corrupt_hash_missing_file_and_unknown_variant_block(self):
        br.create_backup(self.paths, self.bak)
        (self.bak / "index.db").write_bytes((self.bak / "index.db").read_bytes() + b"x")
        with self.assertRaisesRegex(br.BackupRejected, "hash_mismatch"):
            br.restore(self.bak, self.root / "t")
        self.assertFalse((self.root / "t").exists())
        (self.bak / "index.db").unlink()
        with self.assertRaisesRegex(br.BackupRejected, "missing_file"):
            br.verify_backup(self.bak)
        with closing(sqlite3.connect(self.paths["work"])) as db:
            db.execute("CREATE TABLE extra(x)")
            db.commit()
        with self.assertRaisesRegex(br.BackupRejected, "unknown_variant"):
            br.create_backup(self.paths, self.root / "bak3")

    def test_secret_extras_excluded_by_default(self):
        (self.root / "provider-config.json").write_text('{"key":"s"}')
        (self.root / "notes.json").write_text("{}")
        m = br.create_backup(self.paths, self.bak,
                             extras=[("config", self.root / "provider-config.json"), ("config", self.root / "notes.json")])
        self.assertEqual(m["excludedRefs"][0]["name"], "provider-config.json")
        self.assertFalse((self.bak / "config-provider-config.json").exists())
        self.assertTrue((self.bak / "config-notes.json").exists())
        br.verify_backup(self.bak)

    def test_source_changed_during_backup_fails(self):
        orig = br._sha
        done = []

        def mutate(path):
            if not done:
                done.append(1)
                with closing(sqlite3.connect(self.paths["work"])) as w:
                    w.execute("UPDATE work_request SET response_json='{\"late\":1}'")
                    w.commit()
            return orig(path)
        br._sha = mutate
        try:
            with self.assertRaisesRegex(br.BackupRejected, "source_changed"):
                br.create_backup(self.paths, self.bak)
        finally:
            br._sha = orig
        self.assertFalse(self.bak.exists())

    def test_existing_target_needs_approval_and_failure_keeps_old(self):
        br.create_backup(self.paths, self.bak)
        target = self.root / "live"
        br.restore(self.bak, target)
        (target / "marker.txt").write_text("old")
        with self.assertRaisesRegex(br.BackupRejected, "overwrite_not_approved"):
            br.restore(self.bak, target)
        for fail in ("copy", "swap"):
            with self.assertRaises(OSError):
                br.restore(self.bak, target, approve_overwrite=True, _fail_at=fail)
            self.assertEqual((target / "marker.txt").read_text(), "old")
            self.assertFalse(Path(str(target) + ".restore-staging").exists())
            self.assertFalse(Path(str(target) + ".prev").exists())
        br.restore(self.bak, target, approve_overwrite=True)
        self.assertFalse((target / "marker.txt").exists())

    def test_old_backup_cannot_overwrite_newer_registry(self):
        br.create_backup(self.paths, self.bak)
        newer = self.root / "newer"
        newer.mkdir()
        p2 = populate(newer, n_requests=2)
        live = self.root / "live"
        br.create_backup(p2, self.root / "bak-new")
        br.restore(self.root / "bak-new", live)
        with self.assertRaisesRegex(br.BackupRejected, "stale_backup"):
            br.restore(self.bak, live, approve_overwrite=True)
        with closing(sqlite3.connect(live / "registry.db")) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM request_reservation").fetchone(), (2,))

    def test_leftover_staging_requires_recovery(self):
        br.create_backup(self.paths, self.bak)
        (self.root / "t.restore-staging").mkdir()
        with self.assertRaisesRegex(br.BackupRejected, "recovery_required"):
            br.restore(self.bak, self.root / "t")


if __name__ == "__main__":
    unittest.main(verbosity=2)
