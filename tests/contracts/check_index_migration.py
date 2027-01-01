import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import index_migration as im  # noqa: E402

H = "a" * 64


def build(path, with_m2, rows=True, bad_rev=None):
    with closing(sqlite3.connect(path)) as db:
        db.executescript(im.V1.read_text(encoding="utf-8"))
        if with_m2:
            db.executescript(im.OLD_M2.read_text(encoding="utf-8"))
        db.execute("PRAGMA foreign_keys=OFF")
        if rows:
            db.execute("INSERT INTO snapshot VALUES('S','P','r1',0,'default',?,'parser',1,'now','ready')", (H,))
            db.execute("INSERT INTO record VALUES('S','OP','OperationDefinition','OP',?,?,'f','{}')", (bad_rev or 1, H))
            db.execute("INSERT INTO record VALUES('S','R','Requirement','R',3,?,'f','{\"a\":1}')", (H,))
            if with_m2:
                db.execute("INSERT INTO comb_record VALUES('S','OP','OperationDefinition',1,?,'{}')", (H,))
                db.execute("INSERT INTO comb_operation VALUES('S','OP')")
        db.commit()


class IndexMigration(unittest.TestCase):
    def test_sql_sort_can_cancel(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE data(value INTEGER)")
            db.executemany("INSERT INTO data VALUES(?)", ((n,) for n in range(20000)))
            checks = iter((False, True))
            with self.assertRaises(im.Cancelled):
                with im._cancellable_sql(db, lambda: next(checks)):
                    db.execute("SELECT value FROM data ORDER BY value DESC").fetchall()
            self.assertEqual(db.execute("SELECT count(*) FROM data").fetchone()[0], 20000)

    def test_integrity_scan_can_cancel_without_leaving_handler(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE data(value INTEGER)")
            db.executemany("INSERT INTO data VALUES(?)", ((n,) for n in range(20000)))
            checks = iter((False, True))
            with self.assertRaises(im.Cancelled):
                im._check(db, lambda: next(checks))
            self.assertEqual(db.execute("SELECT count(*) FROM data").fetchone()[0], 20000)

    def test_fingerprint_scan_can_cancel(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(im.V1.read_text(encoding="utf-8"))
            db.execute("INSERT INTO snapshot VALUES('S','P','r1',0,'default',?,'parser',1,'now','ready')", (H,))
            db.execute("INSERT INTO record VALUES('S','R','Requirement','R',1,?,'f','{}')", (H,))
            with self.assertRaises(im.Cancelled):
                im._fingerprints(db, lambda: True)

    def test_hashing_cancels_between_chunks(self):
        self.src.write_bytes(b'x' * (2 * 1024 * 1024))
        checks = iter((False, True))
        with self.assertRaises(im.Cancelled):
            im._sha(self.src, lambda: next(checks))

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        self.src = self.d / "src.db"
        self.stage = self.d / "stage.db"

    def test_v1_to_typed_preserves_source_and_rows(self):
        build(self.src, False)
        before = self.src.read_bytes()
        im.migrate_index(self.src, self.stage)
        self.assertEqual(self.src.read_bytes(), before)
        self.assertEqual(im.classify(self.src), "v1")
        self.assertEqual(im.classify(self.stage), "m2_typed")
        with closing(sqlite3.connect(self.stage)) as db:
            self.assertEqual(db.execute("SELECT entity_id,kind FROM comb_record").fetchall(), [("OP", "OperationDefinition")])
            self.assertEqual(db.execute("SELECT count(*) FROM record").fetchone(), (2,))

    def test_old_m2_rows_rebuilt_and_old_not_labelled_new(self):
        build(self.src, True)
        self.assertEqual(im.classify(self.src), "m2_old")
        im.migrate_index(self.src, self.stage)
        with closing(sqlite3.connect(self.stage)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM comb_operation").fetchone(), (1,))
        self.assertEqual(im.classify(self.stage), "m2_typed")
        self.assertNotEqual(im.classify(self.src), "m2_typed")

    def test_typed_and_unknown_rejected(self):
        build(self.src, False)
        im.migrate_index(self.src, self.stage)
        with self.assertRaisesRegex(im.MigrationRejected, "already_typed"):
            im.migrate_index(self.stage, self.d / "again.db")
        odd = self.d / "odd.db"
        build(odd, False)
        with closing(sqlite3.connect(odd)) as db:
            db.execute("PRAGMA user_version=2")
            db.execute("CREATE TABLE extra(x)")
            db.commit()
        with self.assertRaisesRegex(im.MigrationRejected, "unknown_variant"):
            im.migrate_index(odd, self.d / "o.db")
        self.assertFalse((self.d / "o.db").exists())

    def test_existing_stage_not_overwritten(self):
        build(self.src, False)
        self.stage.write_bytes(b"keep")
        with self.assertRaisesRegex(im.MigrationRejected, "destination_exists"):
            im.migrate_index(self.src, self.stage)
        self.assertEqual(self.stage.read_bytes(), b"keep")

    def test_stage_namespace_is_never_cleaned_if_already_present(self):
        build(self.src, False)
        for suffix in ("-journal", "-wal", "-shm", ".migration.json"):
            existing = Path(str(self.stage) + suffix)
            existing.write_bytes(b"keep")
            with self.assertRaisesRegex(im.MigrationRejected, "destination_exists"):
                im.migrate_index(self.src, self.stage, cancel=lambda: True)
            self.assertEqual(existing.read_bytes(), b"keep")
            self.assertFalse(self.stage.exists())
            existing.unlink()

    def test_offline_migration_rejects_even_empty_sqlite_sidecars(self):
        build(self.src, False)
        before = self.src.read_bytes()
        for suffix in ("-journal", "-wal", "-shm"):
            sidecar = Path(str(self.src) + suffix)
            sidecar.touch()
            with self.assertRaisesRegex(im.MigrationRejected, "database_not_offline"):
                im.migrate_index(self.src, self.stage)
            self.assertEqual(self.src.read_bytes(), before)
            self.assertTrue(sidecar.exists())
            self.assertFalse(self.stage.exists())
            sidecar.unlink()

    def test_cancel_and_interrupt_remove_stage(self):
        build(self.src, False)
        before = self.src.read_bytes()
        with self.assertRaises(im.Cancelled):
            im.migrate_index(self.src, self.stage, cancel=lambda: True)
        self.assertFalse(self.stage.exists())
        for t in ("record", "snapshot"):
            with self.assertRaisesRegex(im.MigrationRejected, "injected_stop"):
                im.migrate_index(self.src, self.stage, _interrupt_after=t)
            self.assertFalse(self.stage.exists())
        self.assertEqual(self.src.read_bytes(), before)
        im.migrate_index(self.src, self.stage)

    def test_unsafe_revision_rejects_whole_migration(self):
        build(self.src, False, bad_rev=9007199254740992)
        with self.assertRaises(sqlite3.IntegrityError):
            im.migrate_index(self.src, self.stage)
        self.assertFalse(self.stage.exists())


class IndexSwitchRollback(IndexMigration):
    def test_rename_reporting_failure_after_publish_keeps_recovery_images(self):
        import os
        build(self.src, False)
        original = self.src.read_bytes()
        im.migrate_index(self.src, self.stage)
        replace = os.replace

        def fail_after_publish(source, destination):
            result = replace(source, destination)
            if Path(destination) == self.src:
                raise OSError("response lost after rename")
            return result

        with patch("os.replace", side_effect=fail_after_publish):
            with self.assertRaises(OSError):
                im.activate(self.src, self.stage)
        self.assertEqual(im.classify(self.src), "m2_typed")
        self.assertEqual(im._prev(self.src).read_bytes(), original)
        self.assertEqual(im.activate(self.src, self.stage), self.src)
        with patch("os.replace", side_effect=fail_after_publish):
            with self.assertRaises(OSError):
                im.rollback(self.src)
        self.assertEqual(self.src.read_bytes(), original)
        self.assertEqual(im.rollback(self.src), self.src)

    def test_activate_recovers_each_interruption_before_publication(self):
        import os
        import shutil
        for receipt_moved in (False, True):
            with self.subTest(receipt_moved=receipt_moved), tempfile.TemporaryDirectory() as folder:
                live, stage = Path(folder) / "live.db", Path(folder) / "stage.db"
                build(live, False)
                original = live.read_bytes()
                im.migrate_index(live, stage)
                shutil.copyfile(live, im._prev(live))
                if receipt_moved:
                    os.replace(im._receipt(stage), im._receipt(live))
                replace = os.replace

                def stop_at_publish(source, destination):
                    if Path(destination) == live:
                        raise OSError("interrupted publication")
                    return replace(source, destination)

                with patch("os.replace", side_effect=stop_at_publish):
                    with self.assertRaises(OSError):
                        im.activate(live, stage)
                self.assertEqual(live.read_bytes(), original)
                self.assertEqual(im._prev(live).read_bytes(), original)
                self.assertEqual(im.activate(live, stage), live)
                typed = live.read_bytes()
                self.assertEqual(im.classify(live), "m2_typed")
                self.assertEqual(im.activate(live, stage), live)  # response lost after publication
                self.assertEqual(live.read_bytes(), typed)
                with self.assertRaisesRegex(im.MigrationRejected, "missing_file"):
                    im.activate(live, Path(folder) / "different-stage.db")

    def test_rollback_recovers_each_interruption_before_publication(self):
        import os
        import shutil
        for receipt_moved in (False, True):
            with self.subTest(receipt_moved=receipt_moved), tempfile.TemporaryDirectory() as folder:
                live, stage = Path(folder) / "live.db", Path(folder) / "stage.db"
                build(live, False)
                original = live.read_bytes()
                im.migrate_index(live, stage)
                im.activate(live, stage)
                typed = live.read_bytes()
                kept = im._rolled_back(live)
                shutil.copyfile(live, kept)
                if receipt_moved:
                    os.replace(im._receipt(live), im._receipt(kept))
                replace = os.replace

                def stop_at_restore(source, destination):
                    if Path(destination) == live:
                        raise OSError("interrupted rollback")
                    return replace(source, destination)

                with patch("os.replace", side_effect=stop_at_restore):
                    with self.assertRaises(OSError):
                        im.rollback(live)
                self.assertEqual(live.read_bytes(), typed)
                self.assertEqual(im.rollback(live), live)
                self.assertEqual(live.read_bytes(), original)
                self.assertEqual(kept.read_bytes(), typed)
                self.assertEqual(im.rollback(live), live)

    def test_switch_recovery_refuses_changed_backup(self):
        import shutil
        build(self.src, False)
        im.migrate_index(self.src, self.stage)
        shutil.copyfile(self.src, im._prev(self.src))
        with closing(sqlite3.connect(im._prev(self.src))) as db, db:
            db.execute("UPDATE snapshot SET revision='changed'")
        with self.assertRaisesRegex(im.MigrationRejected, "prev_exists"):
            im.activate(self.src, self.stage)
        self.assertEqual(im.classify(self.src), "v1")
        self.assertTrue(self.stage.exists())

    def test_switch_and_rollback_preserve_reserved_namespace(self):
        build(self.src, False)
        original = self.src.read_bytes()
        im.migrate_index(self.src, self.stage)
        reserved = Path(str(im._prev(self.src)) + "-journal")
        reserved.write_bytes(b"keep")
        with self.assertRaisesRegex(im.MigrationRejected, "prev_namespace_exists"):
            im.activate(self.src, self.stage)
        self.assertEqual(self.src.read_bytes(), original)
        self.assertEqual(reserved.read_bytes(), b"keep")
        reserved.unlink()
        im.activate(self.src, self.stage)
        typed = self.src.read_bytes()
        reserved = Path(str(im._rolled_back(self.src)) + "-shm")
        reserved.write_bytes(b"keep")
        with self.assertRaisesRegex(im.MigrationRejected, "rolledback_namespace_exists"):
            im.rollback(self.src)
        self.assertEqual(self.src.read_bytes(), typed)
        self.assertEqual(im._prev(self.src).read_bytes(), original)
        self.assertEqual(reserved.read_bytes(), b"keep")

    def test_failed_switch_keeps_live_and_receipts(self):
        import os
        build(self.src, False)
        original = self.src.read_bytes()
        im.migrate_index(self.src, self.stage)
        replace = os.replace

        def fail_live(source, destination):
            if Path(destination) == self.src:
                self.assertTrue(self.src.exists())
                raise OSError("switch failed")
            return replace(source, destination)

        with patch("os.replace", side_effect=fail_live):
            with self.assertRaises(OSError):
                im.activate(self.src, self.stage)
        self.assertEqual(self.src.read_bytes(), original)
        self.assertTrue(im._receipt(self.stage).exists())
        im.activate(self.src, self.stage)
        typed = self.src.read_bytes()
        with patch("os.replace", side_effect=fail_live):
            with self.assertRaises(OSError):
                im.rollback(self.src)
        self.assertEqual(self.src.read_bytes(), typed)
        self.assertTrue(im._receipt(self.src).exists())
        self.assertEqual(im._prev(self.src).read_bytes(), original)
        im.rollback(self.src)
        self.assertEqual(self.src.read_bytes(), original)

    def test_activate_then_rollback_restores_old_bytes(self):
        build(self.src, False)
        old = self.src.read_bytes()
        im.migrate_index(self.src, self.stage)
        im.activate(self.src, self.stage)
        self.assertEqual(im.classify(self.src), "m2_typed")
        self.assertFalse(self.stage.exists())
        self.assertEqual(im._prev(self.src).read_bytes(), old)
        im.rollback(self.src)
        self.assertEqual(self.src.read_bytes(), old)
        self.assertEqual(im.classify(self.src), "v1")
        self.assertEqual(im.classify(Path(str(self.src) + ".rolledback")), "m2_typed")

    def test_old_m2_is_reversible(self):
        build(self.src, True)
        old = self.src.read_bytes()
        im.migrate_index(self.src, self.stage)
        im.activate(self.src, self.stage)
        im.rollback(self.src)
        self.assertEqual(self.src.read_bytes(), old)
        self.assertEqual(im.classify(self.src), "m2_old")

    def test_activate_rejects_untyped_stage_and_typed_live(self):
        build(self.src, False)
        other = self.d / "other.db"
        build(other, False)
        with self.assertRaisesRegex(im.MigrationRejected, "stage_not_typed"):
            im.activate(self.src, other)
        self.assertEqual(im.classify(self.src), "v1")
        self.assertFalse(im._prev(self.src).exists())
        im.migrate_index(self.src, self.stage)
        with self.assertRaisesRegex(im.MigrationRejected, "live_not_old"):
            im.activate(self.stage, self.stage)
        with self.assertRaisesRegex(im.MigrationRejected, "missing_file"):
            im.activate(self.src, self.d / "none.db")

    def test_activate_rejects_existing_prev_and_keeps_both(self):
        build(self.src, False)
        im.migrate_index(self.src, self.stage)
        im._prev(self.src).write_bytes(b"keep")
        with self.assertRaisesRegex(im.MigrationRejected, "prev_exists"):
            im.activate(self.src, self.stage)
        self.assertEqual(im.classify(self.src), "v1")
        self.assertTrue(self.stage.exists())
        self.assertEqual(im._prev(self.src).read_bytes(), b"keep")

    def test_rollback_rejected_without_activate_or_with_typed_prev(self):
        build(self.src, False)
        with self.assertRaisesRegex(im.MigrationRejected, "no_prev"):
            im.rollback(self.src)
        im.migrate_index(self.src, self.stage)
        im._prev(self.src).write_bytes(self.stage.read_bytes())
        with self.assertRaisesRegex(im.MigrationRejected, "prev_not_old"):
            im.rollback(self.src)
        self.assertEqual(im.classify(self.src), "v1")

    def test_old_version_never_published_as_new_by_rollback_twice(self):
        build(self.src, False)
        original = self.src.read_bytes()
        im.migrate_index(self.src, self.stage)
        im.activate(self.src, self.stage)
        im.rollback(self.src)
        kept = im._rolled_back(self.src).read_bytes()
        self.assertEqual(im.rollback(self.src), self.src)
        self.assertEqual(self.src.read_bytes(), original)
        self.assertEqual(im._rolled_back(self.src).read_bytes(), kept)
        self.assertEqual(im.classify(self.src), "v1")


if __name__ == "__main__":
    unittest.main(verbosity=2)
