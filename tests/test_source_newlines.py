import sqlite3
from contextlib import closing
import hashlib
import tempfile
import unittest
from pathlib import Path

import source_index


class SourceNewlineTests(unittest.TestCase):
    def test_crlf_across_read_boundary_preserves_coordinates_and_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.sv"
            path.write_bytes(b"x" * (source_index.LIMIT - 1) + b"\r\ny\r\n")
            source = source_index.Source(path, source_index.version(path.stat()))
            self.assertEqual(source.lines, 3)
            self.assertEqual(source.byte_offset(2, 1), source_index.LIMIT + 1)
            self.assertEqual(source.lf_hash, hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest())

    def test_standalone_cr_rejected_including_at_end(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.sv"
            for raw in (b"a\rb\n", b"a\r", b"x" * (source_index.LIMIT - 1) + b"\rx"):
                with self.subTest(size=len(raw)):
                    path.write_bytes(raw)
                    with self.assertRaisesRegex(ValueError, "standalone CR"):
                        source_index.Source(path, source_index.version(path.stat()))

    def test_persisted_index_reused_for_supported_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "source.sv"
            path.write_bytes(b"a\r\nb\n")
            cache = root / "cache"
            cache.mkdir()
            first = source_index.index_files({"rtl": path}, root, cache=cache)["rtl"]
            second = source_index.index_files({"rtl": path}, root, cache=cache)["rtl"]
            self.assertEqual(first.hash, second.hash)
            self.assertEqual(first.offsets, second.offsets)
            with closing(sqlite3.connect(cache / "offsets-v1.sqlite")) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM offsets").fetchone()[0], 1)
                digest, lines, data = db.execute("SELECT digest,lines,data FROM offsets").fetchone()
                old_checksum = hashlib.sha256(digest.encode() + str(lines).encode() + data).hexdigest()
                db.execute("UPDATE offsets SET checksum=?", (old_checksum,))
                db.commit()
            from unittest.mock import patch
            with patch.object(source_index, "Source", wraps=source_index.Source) as rebuild:
                rebuilt = source_index.index_files({"rtl": path}, root, cache=cache)["rtl"]
                self.assertEqual(rebuild.call_count, 1)
                self.assertEqual(rebuilt.hash, first.hash)


if __name__ == "__main__":
    unittest.main()
