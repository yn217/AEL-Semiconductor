import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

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

    def test_old_m2_rows_not_copied_and_old_not_labelled_new(self):
        build(self.src, True)
        self.assertEqual(im.classify(self.src), "m2_old")
        im.migrate_index(self.src, self.stage)
        with closing(sqlite3.connect(self.stage)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM comb_operation").fetchone(), (0,))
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
