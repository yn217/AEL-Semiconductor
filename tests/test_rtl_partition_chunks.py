import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import task_router as router
from source_index import open_source


class PartitionChunksTest(unittest.TestCase):
    def test_pruning_shares_budget_between_formats(self):
        with closing(sqlite3.connect(':memory:')) as db, db, patch.object(
                router, '_RTL_DISK_CACHE_BYTES', 10), patch.object(router, '_RTL_DISK_CACHE_ENTRIES', 3):
            router._partition_chunk_tables(db)
            db.execute('INSERT INTO partitions VALUES (?,?,?,?)', ('small', b'1234', 'hash', 3))
            db.execute('INSERT INTO partition_manifests VALUES (?,?,?,?,?,?)', ('chunk', 's', 1, 'h', 2, 5))
            db.execute('INSERT INTO partition_chunks VALUES (?,?,?)', ('chunk', 0, b'12345'))
            db.execute('INSERT INTO partitions VALUES (?,?,?,?)', ('old', b'1234', 'hash', 1))
            router._prune_partition_cache(db)
            self.assertEqual(db.execute('SELECT key FROM partitions').fetchall(), [('small',)])
            self.assertEqual(db.execute('SELECT key FROM partition_chunks').fetchall(), [('chunk',)])
            db.execute('INSERT INTO partitions VALUES (?,?,?,?)', ('new', b'123456789', 'hash', 4))
            router._prune_partition_cache(db)
            self.assertEqual(db.execute('SELECT key FROM partitions').fetchall(), [('new',)])
            self.assertEqual(db.execute('SELECT count(*) FROM partition_chunks').fetchone()[0], 0)

    def test_large_partition_roundtrip_and_corruption_rebuild(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / 'source.sv'
            path.write_bytes(b'module m; assign x = y; endmodule\n' * 4)
            source = open_source(path)
            build = Mock(side_effect=lambda: router.source_context_slices(
                'ART', source, max_slice_bytes=8, range_prefix='RTL', strategy='fixed_byte_fallback'))
            with patch.object(router, '_RTL_CACHE_SLICES', 2), patch.object(
                    router, '_RTL_DISK_CHUNK_ENTRIES', 2), patch.object(
                    router.source_index, 'cache_dir', return_value=root):
                first = router._persistent_rtl_context(root, source, 'ART', 8, 'RTL', build)
                second = router._persistent_rtl_context(root, source, 'ART', 8, 'RTL', build)
                self.assertEqual(first, second)
                self.assertEqual(build.call_count, 1)
                with closing(sqlite3.connect(root / 'rtl-partitions-v1.sqlite')) as db, db:
                    db.execute("UPDATE partition_chunks SET data=? WHERE ordinal=1", (b'corrupt',))
                third = router._persistent_rtl_context(root, source, 'ART', 8, 'RTL', build)
                self.assertEqual(first, third)
                self.assertEqual(build.call_count, 2)


if __name__ == '__main__':
    unittest.main()
