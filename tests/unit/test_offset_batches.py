import sqlite3
import unittest
from unittest.mock import patch

from source_index import LIMIT, _offset_batches


class OffsetBatchTests(unittest.TestCase):
    def test_order_skips_duplicates_and_bounded_queries(self):
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE offsets(path PRIMARY KEY,stamp,digest,lines,data,checksum)")
            db.execute("CREATE TABLE rejected_sources(path PRIMARY KEY,stamp,digest,reason,checksum)")
            db.executemany("INSERT INTO offsets VALUES(?,?,?,?,?,?)",
                           [(str(i), "stamp", "hash", 1, b"x", "sum") for i in range(300)])
            queries = []
            db.set_trace_callback(queries.append)
            items = [(i, str(i)) for i in range(300)] + [(301, "1"), (302, "missing")]
            rows = list(_offset_batches(db, items, lambda key: key == 4))
            self.assertEqual([key for key, _, _, _ in rows], [key for key, _ in items])
            self.assertIsNone(rows[4][2])
            self.assertEqual(rows[1][2], rows[300][2])
            self.assertIsNone(rows[-1][2])
            self.assertLessEqual(len(queries), 9)

    def test_large_blobs_and_skipped_only_batch(self):
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE offsets(path PRIMARY KEY,stamp,digest,lines,data,checksum)")
            db.execute("CREATE TABLE rejected_sources(path PRIMARY KEY,stamp,digest,reason,checksum)")
            db.executemany("INSERT INTO offsets VALUES(?,?,?,?,?,?)",
                           [(str(i), "s", "h", 1, bytes([i]) * (3 * LIMIT), "c") for i in range(3)])
            rows = list(_offset_batches(db, [(i, str(i)) for i in range(3)]))
            self.assertEqual([row[2][3][0] for row in rows], [0, 1, 2])
            queries = []
            db.set_trace_callback(queries.append)
            self.assertIsNone(next(_offset_batches(db, [(0, "0")], lambda _: True))[2])
            self.assertEqual(queries, [])

    def test_blob_groups_follow_input_order_with_reversed_sql_results(self):
        with sqlite3.connect(":memory:") as db, patch("source_index.LIMIT", 1):
            db.execute("CREATE TABLE offsets(path PRIMARY KEY,stamp,digest,lines,data,checksum)")
            db.execute("CREATE TABLE rejected_sources(path PRIMARY KEY,stamp,digest,reason,checksum)")
            db.executemany("INSERT INTO offsets VALUES(?,?,?,?,?,?)",
                           [(str(i), "s", "h", 1, b"xx", "c") for i in range(6)])
            db.execute("PRAGMA reverse_unordered_selects=ON")
            queries = []
            db.set_trace_callback(queries.append)
            rows = list(_offset_batches(db, [(i, str(i)) for i in range(6)]))
            self.assertEqual(len(rows), 6)
            self.assertEqual(len(queries), 5)
