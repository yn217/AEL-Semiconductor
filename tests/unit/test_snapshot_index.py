import sqlite3
import hashlib
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import snapshot_index as si


def snap(sid, created="2026-01-01"):
    return dict(snapshot_id=sid, project_id="p", revision="r", dirty=0, profile_id="mvp",
                profile_digest="d", parser_version="1", schema_version=1, created_at=created)


def rec(eid, kind="requirement"):
    return dict(entity_id=eid, kind=kind, title=eid, revision=1, content_digest="x",
                source_path="a.md", json="{}")


def tables(n=3):
    return {"record": [rec(f"R{i}") for i in range(n)],
            "trace": [dict(trace_id="R2", from_id="R0", to_id="R1", relation="x", role="r",
                           review_state="s", resolution_state="ok", target_digest="t")],
            "diagnostic": [dict(diagnostic_id="D1", rule_id="r", severity="warn", blocking=0, json="{}")],
            "search_fts": [dict(entity_id="R0", title="fifo depth", body="b", identifiers="R0")]}


def sids(path):
    db = sqlite3.connect(path)
    try:
        return [r[0] for r in db.execute("SELECT snapshot_id FROM snapshot")]
    finally:
        db.close()


class T(unittest.TestCase):
    def test_legacy_backup_digest_reused_until_image_changes(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'index.db'
            previous = si._prev(path)
            previous.write_bytes(b'legacy image')
            Path(str(path) + '.migration.json').write_text(json.dumps({
                'sourceSha256': hashlib.sha256(b'legacy image').hexdigest(),
                'stageSha256': 'unused'}), encoding='utf8')
            from sael.project import index_migration
            si._retained_image_sha.cache_clear()
            with patch.object(index_migration, '_sha', wraps=index_migration._sha) as digest:
                self.assertTrue(si._legacy_migration_backup(path))
                self.assertTrue(si._legacy_migration_backup(path))
                self.assertEqual(digest.call_count, 1)
                previous.write_bytes(b'changed legacy image')
                self.assertFalse(si._legacy_migration_backup(path))
                self.assertEqual(digest.call_count, 2)

    def test_damaged_live_does_not_hide_retained_snapshot(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "index.db"
            si.build_index(path, snap("S1"), tables())
            si.build_index(path, snap("S2"), tables())
            path.write_bytes(b"damaged")
            self.assertEqual(si.list_records(path, "S1", b"secret")["snapshotId"], "S1")
            with self.assertRaises(si.IndexBuildError):
                si.list_records(path, "S2", b"secret")

    def test_recovery_restores_previous_if_publication_interrupted_after_rotation(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'index.db'
            si.build_index(path, snap('S1'), tables())
            si.build_index(path, snap('S2'), tables())
            previous = si._prev(path)
            backup = path.with_name(path.name + '.publish-prev')
            backup.write_bytes(previous.read_bytes())
            previous.write_bytes(path.read_bytes())
            path.with_name(path.name + '.lock').write_text('', encoding='utf8')
            si.recover_interrupted(path, apply=True, workbench_stopped=True)
            self.assertEqual(sids(path), ['S2'])
            self.assertEqual(sids(previous), ['S1'])
            self.assertFalse(si.status(path)['latestSucceeded'])

    def test_recover_interrupted_quarantines_only_unpublished_files(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "index.db"
            si.build_index(path, snap("S1"), tables())
            si.build_index(path, snap("S2"), tables())
            marker = path.with_name(path.name + ".lock")
            staging = path.with_name(path.name + ".staging")
            marker.write_text("", encoding="utf8")
            staging.write_bytes(b"unfinished")
            self.assertEqual(len(si.recover_interrupted(path)["files"]), 2)
            with self.assertRaises(si.IndexBuildError):
                si.recover_interrupted(path, apply=True)
            result = si.recover_interrupted(path, apply=True, workbench_stopped=True)
            self.assertTrue(result["applied"])
            self.assertFalse(result["status"]["latestSucceeded"])
            self.assertFalse(marker.exists())
            self.assertEqual(sids(path), ["S2"])
            self.assertEqual(sids(si._prev(path)), ["S1"])
            self.assertTrue(all((Path(root) / name).exists() for name in result["files"]))

    def test_damaged_status_does_not_hide_live_snapshot_or_report_success(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "index.db"
            si.build_index(path, snap("S1"), tables())
            si._status(path).write_text("{", encoding="utf8")
            result = si.status(path)
            self.assertEqual(result["current"]["snapshotId"], "S1")
            self.assertIn("unreadable_attempt_status", result["problems"])
            self.assertFalse(result["latestSucceeded"])
            path.write_bytes(b"invalid sqlite")
            result = si.status(path)
            self.assertIsNone(result["current"])
            self.assertIn("unreadable_snapshot", result["problems"])
            self.assertFalse(result["latestSucceeded"])

    def test_publication_cleanup_failure_does_not_undo_success(self):
        si.build_index(self.p, snap("S1"), tables())
        si.build_index(self.p, snap("S2"), tables())
        unlink = Path.unlink

        def fail_previous_temp(path, *args, **kwargs):
            if path.name.endswith(".publish-prev") and path.exists():
                raise PermissionError("temporary file busy")
            return unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", fail_previous_temp), self.assertLogs(level="WARNING"):
            si.build_index(self.p, snap("S3"), tables())
        self.assertEqual(sids(self.p), ["S3"])
        self.assertEqual(sids(si._prev(self.p)), ["S2"])
        self.assertTrue(si.status(self.p)["latestSucceeded"])
        si.build_index(self.p, snap("S4"), tables())
        self.assertFalse(self.p.with_name(self.p.name + ".publish-prev").exists())

    def test_cancel_repeated_snapshot_comparison_preserves_live(self):
        si.build_index(self.p, snap("S1"), tables())
        canceled = threading.Event()
        compare = si.same_logical_content

        def cancel_at_comparison(*args, **kwargs):
            canceled.set()
            return compare(*args, **kwargs)

        with patch.object(si, "same_logical_content", side_effect=cancel_at_comparison):
            with self.assertRaisesRegex(si.IndexBuildError, "canceled"):
                si.build_index(self.p, snap("S1"), tables(), cancel=canceled.is_set)
        self.assertEqual(sids(self.p), ["S1"])
        self.assertFalse(si.status(self.p)["latestSucceeded"])

    def test_cancel_after_comparing_retained_snapshot_preserves_live(self):
        si.build_index(self.p, snap("S1"), tables())
        si.build_index(self.p, snap("S2"), tables())
        canceled = threading.Event()
        compare = si.same_logical_content

        def cancel_after_comparison(*args, **kwargs):
            result = compare(*args, **kwargs)
            canceled.set()
            return result

        with patch.object(si, "same_logical_content", side_effect=cancel_after_comparison):
            with self.assertRaisesRegex(si.IndexBuildError, "canceled"):
                si.build_index(self.p, snap("S1"), tables(), cancel=canceled.is_set)
        self.assertEqual(sids(self.p), ["S2"])
        self.assertEqual(sids(si._prev(self.p)), ["S1"])

    def test_sql_validation_can_cancel_before_publication(self):
        si.build_index(self.p, snap("S1"), tables())
        canceled = threading.Event()
        insert = si._insert

        def cancel_after_search(db, table, rows, cancel=None):
            result = insert(db, table, rows, cancel)
            if table == "search_fts":
                canceled.set()
            return result

        with patch.object(si, "_insert", side_effect=cancel_after_search):
            with self.assertRaisesRegex(si.IndexBuildError, "canceled"):
                si.build_index(self.p, snap("S2"), tables(5000), cancel=canceled.is_set)
        self.assertEqual(sids(self.p), ["S1"])

    def test_status_write_failure_after_publication_does_not_report_build_failure(self):
        si.build_index(self.p, snap("S1"), tables())
        record_attempt = si._record_attempt

        def fail_published(path, outcome, *args):
            if outcome == "published":
                raise OSError("status unavailable")
            return record_attempt(path, outcome, *args)

        with patch.object(si, "_record_attempt", side_effect=fail_published), \
                self.assertLogs(level="WARNING"):
            self.assertEqual(si.build_index(self.p, snap("S2"), tables()), self.p)
        self.assertEqual(sids(self.p), ["S2"])
        self.assertFalse(si.status(self.p)["latestSucceeded"])
        self.assertFalse(self.p.with_name(self.p.name + ".lock").exists())

    def test_search_projection_cancellation_stops_before_consuming_all_rows(self):
        si.build_index(self.p, snap("S1"), tables())
        consumed = []

        def search_rows():
            for i in range(5000):
                consumed.append(i)
                yield dict(entity_id=f"R{i}", title="search")

        data = tables()
        data["search_fts"] = search_rows()
        with self.assertRaisesRegex(si.IndexBuildError, "canceled"):
            si.build_index(self.p, snap("S2"), data, cancel=lambda: len(consumed) >= 1025)
        self.assertLess(len(consumed), 5000)
        self.assertEqual(sids(self.p), ["S1"])

    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.p = Path(self.d.name) / "index.db"

    def tearDown(self):
        self.d.cleanup()

    def files(self):
        return [x.name for x in self.p.parent.iterdir()]

    def test_retention_copy_failure_does_not_leave_or_overwrite_backup(self):
        source = self.p
        source.write_bytes(b"live")
        backup = source.with_suffix(".prev")
        with patch("snapshot_index.os.link", side_effect=OSError), \
                patch("snapshot_index.shutil.copyfileobj", side_effect=OSError):
            with self.assertRaises(OSError):
                si._retain_image(source, backup)
        self.assertFalse(backup.exists())
        backup.write_bytes(b"existing")
        with patch("snapshot_index.os.link", side_effect=OSError):
            with self.assertRaises(FileExistsError):
                si._retain_image(source, backup)
        self.assertEqual(backup.read_bytes(), b"existing")

    def test_build_records_version_fk_and_state(self):
        si.build_index(self.p, snap("S1"), tables())
        db = sqlite3.connect(self.p)
        self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT state FROM snapshot").fetchone()[0], "ready")
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(db.execute("SELECT count(*) FROM search_fts WHERE search_fts MATCH 'fifo'").fetchone()[0], 1)
        db.close()
        self.assertEqual([f for f in self.files() if f not in ("index.db.prev", "index.db.status")], ["index.db"])

    def test_fk_violation_keeps_old_snapshot(self):
        si.build_index(self.p, snap("S1"), tables())
        bad = tables()
        bad["trace"][0]["to_id"] = "MISSING"
        with self.assertRaises(sqlite3.IntegrityError):
            si.build_index(self.p, snap("S2"), bad)
        self.assertEqual(sids(self.p), ["S1"])
        self.assertEqual([f for f in self.files() if f not in ("index.db.prev", "index.db.status")], ["index.db"])

    def test_constraint_error_and_cancel_keep_old(self):
        si.build_index(self.p, snap("S1"), tables())
        dup = tables()
        dup["record"].append(rec("R0"))
        with self.assertRaises(sqlite3.IntegrityError):
            si.build_index(self.p, snap("S2"), dup)
        with self.assertRaises(si.IndexBuildError):
            si.build_index(self.p, snap("S2"), tables(), cancel=lambda: True)
        self.assertEqual(sids(self.p), ["S1"])
        self.assertEqual([f for f in self.files() if f not in ("index.db.prev", "index.db.status")], ["index.db"])

    def test_reader_sees_old_during_build_then_new_only(self):
        si.build_index(self.p, snap("S1"), tables())
        seen = []
        si.build_index(self.p, snap("S2"), tables(5), before_publish=lambda: seen.append(sids(self.p)))
        self.assertEqual(seen, [["S1"]])
        self.assertEqual(sids(self.p), ["S2"])
        db = sqlite3.connect(self.p)
        self.assertEqual(db.execute("SELECT count(*) FROM record").fetchone()[0], 5)
        self.assertEqual(db.execute("SELECT count(DISTINCT snapshot_id) FROM record").fetchone()[0], 1)
        db.close()

    def test_publish_failure_preserves_live_and_previous(self):
        si.build_index(self.p, snap("S1"), tables())
        si.build_index(self.p, snap("S2"), tables())
        replace = si.os.replace
        observed = []

        def fail_live_replace(source, destination):
            if Path(destination) == self.p:
                observed.append(sids(self.p))
                raise OSError("publication interrupted")
            return replace(source, destination)

        with patch.object(si.os, "replace", side_effect=fail_live_replace):
            with self.assertRaises(OSError):
                si.build_index(self.p, snap("S3"), tables())
        self.assertEqual(observed, [["S2"]])
        self.assertEqual(sids(self.p), ["S2"])
        self.assertEqual(sids(si._prev(self.p)), ["S1"])
        self.assertFalse(any("publish-" in name for name in self.files()))

    def test_live_path_exists_at_atomic_replace(self):
        si.build_index(self.p, snap("S1"), tables())
        replace = si.os.replace
        observed = []

        def observe_replace(source, destination):
            if Path(destination) == self.p:
                observed.append(sids(self.p))
            return replace(source, destination)

        with patch.object(si.os, "replace", side_effect=observe_replace):
            si.build_index(self.p, snap("S2"), tables())
        self.assertEqual(observed, [["S1"]])
        self.assertEqual(sids(self.p), ["S2"])
        self.assertEqual(sids(si._prev(self.p)), ["S1"])

    def test_concurrent_build_rejected_without_mixing(self):
        si.build_index(self.p, snap("S1"), tables())
        inside, go, errs = threading.Event(), threading.Event(), []

        def first():
            si.build_index(self.p, snap("S2"), tables(), before_publish=lambda: (inside.set(), go.wait(5)))
        t = threading.Thread(target=first)
        t.start()
        inside.wait(5)
        try:
            si.build_index(self.p, snap("S3"), tables())
        except si.IndexBusy as e:
            errs.append(e)
        go.set()
        t.join()
        self.assertEqual(len(errs), 1)
        self.assertEqual(sids(self.p), ["S2"])

    def test_rebuild_is_equivalent(self):
        si.build_index(self.p, snap("S1", "t1"), tables())
        a = si.logical_dump(self.p)
        si.build_index(self.p, snap("S1", "t2"), tables())
        self.assertEqual(a, si.logical_dump(self.p))

    def test_rebuilding_current_snapshot_keeps_previous_paging_alive(self):
        si.build_index(self.p, snap("S1"), tables(5))
        first = si.list_records(self.p, "S1", b"k", limit=2)
        si.build_index(self.p, snap("S2"), tables())
        si.build_index(self.p, snap("S2", "later"), tables())
        rest = si.list_records(self.p, "S1", b"k", cursor=first["nextCursor"])
        self.assertEqual([item["entityId"] for item in rest["items"]], ["R2", "R3", "R4"])
        self.assertTrue(si.status(self.p)["latestSucceeded"])

    def test_reused_snapshot_id_cannot_change_pinned_content(self):
        si.build_index(self.p, snap("S1"), tables())
        si.build_index(self.p, snap("S2"), tables())
        with self.assertRaisesRegex(si.IndexBuildError, "different content"):
            si.build_index(self.p, snap("S1"), tables(4))
        self.assertEqual(sids(self.p), ["S2"])
        self.assertEqual(sids(si._prev(self.p)), ["S1"])
        self.assertFalse(si.status(self.p)["latestSucceeded"])

    def test_interruption_cannot_report_previous_build_as_latest_success(self):
        si.build_index(self.p, snap("S1"), tables())
        lock = self.p.with_name(self.p.name + ".lock")
        lock.write_text("", encoding="utf8")
        try:
            state = si.status(self.p)
            self.assertTrue(state["buildLockPresent"])
            self.assertFalse(state["latestSucceeded"])
            with self.assertRaises(si.IndexBusy):
                si.build_index(self.p, snap("S2"), tables())
            self.assertEqual(si.list_records(self.p, "S1", b"k")["snapshotId"], "S1")
        finally:
            lock.unlink()

    def test_in_progress_and_invalid_state_are_never_published_as_ready(self):
        si.build_index(self.p, snap("S1"), tables())
        observed = []
        si.build_index(self.p, snap("S2"), tables(), before_publish=lambda: observed.append(si.status(self.p)))
        self.assertEqual(observed[0]["lastAttempt"]["outcome"], "indexing")
        self.assertFalse(observed[0]["latestSucceeded"])
        self.assertEqual(observed[0]["current"]["snapshotId"], "S1")
        invalid = dict(snap("S3"), state="indexing")
        with self.assertRaisesRegex(si.IndexBuildError, "ready or partial"):
            si.build_index(self.p, invalid, tables())
        self.assertEqual(sids(self.p), ["S2"])
        self.assertFalse(si.status(self.p)["latestSucceeded"])

    def test_readonly_paths_with_uri_characters(self):
        path = self.p.with_name("index #1.db")
        si.build_index(path, snap("S1"), tables())
        self.assertEqual(si.status(path)["current"]["snapshotId"], "S1")
        self.assertEqual(si.list_records(path, "S1", b"k")["snapshotId"], "S1")

    def test_paging_pinned_to_snapshot_and_previous_retained(self):
        key = b"k"
        si.build_index(self.p, snap("S1"), tables(5))
        page = si.list_records(self.p, "S1", key, limit=2)
        self.assertEqual([i["entityId"] for i in page["items"]], ["R0", "R1"])
        si.build_index(self.p, snap("S2"), tables(3))
        rest = si.list_records(self.p, "S1", key, cursor=page["nextCursor"], limit=10)
        self.assertEqual([i["entityId"] for i in rest["items"]], ["R2", "R3", "R4"])
        self.assertIsNone(rest["nextCursor"])
        with self.assertRaises(si.CursorRejected):
            si.list_records(self.p, "S2", key, cursor=page["nextCursor"])
        with self.assertRaises(si.CursorRejected):
            si.list_records(self.p, "S1", key, kind="x", cursor=page["nextCursor"])
        with self.assertRaises(si.CursorRejected):
            si.list_records(self.p, "S1", key, cursor="garbage")
        with self.assertRaises(si.CursorRejected):
            si.list_records(self.p, "S1", key, cursor=page["nextCursor"] + "!")
        with self.assertRaises(ValueError):
            si.list_records(self.p, "S1", key, limit=True)
        si.build_index(self.p, snap("S3"), tables(3))
        with self.assertRaises(si.SnapshotGone):
            si.list_records(self.p, "S1", key)

    def test_failed_reindex_is_not_reported_as_latest_success(self):
        si.build_index(self.p, snap("S1"), tables())
        self.assertTrue(si.status(self.p)["latestSucceeded"])
        with self.assertRaises(si.IndexBuildError):
            si.build_index(self.p, snap("S2"), tables(), cancel=lambda: True)
        st = si.status(self.p)
        self.assertEqual(st["current"]["snapshotId"], "S1")
        self.assertEqual(st["lastAttempt"]["outcome"], "failed")
        self.assertEqual(st["lastAttempt"]["snapshotId"], "S2")
        self.assertFalse(st["latestSucceeded"])
        self.assertEqual(si.list_records(self.p, "S1", b"k")["snapshotId"], "S1")

    def test_source_deleted_during_build_keeps_old(self):
        si.build_index(self.p, snap("S1"), tables())
        src = Path(self.d.name) / "a.sv"
        src.write_text("x")

        def gone():
            src.unlink()
            raise si.IndexBuildError("source deleted during build")
        with self.assertRaises(si.IndexBuildError):
            si.build_index(self.p, snap("S2"), tables(), before_publish=gone)
        self.assertEqual(sids(self.p), ["S1"])
        self.assertFalse(si.status(self.p)["latestSucceeded"])


if __name__ == "__main__":
    unittest.main()
