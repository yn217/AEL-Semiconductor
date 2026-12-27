"""Regression tests for random access across multi-MiB physical lines."""
import io
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_archive import SourceArchive
from source_index import Changed, LIMIT, Source, index_files, open_source
from task_router import _coordinate_at_byte


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "wide.sv"

    def test_ascii_checkpoint_then_split_unicode(self):
        # Small chunks exercise both the ASCII fast path and a split UTF-8 scalar.
        raw = b"a" * 34 + "🙂甲".encode() + b"z\r\nnext\n"
        self.path.write_bytes(raw)
        from source_index import version
        with patch("source_index.LIMIT", 17):
            source = Source(self.path, version(self.path.stat()))
        self.assertEqual(source.byte_offset(1, 37), 41)
        self.assertEqual(source.coordinate_at_byte(41), (1, 37))
        self.assertEqual(source.read(2, 1), ["next"])

    def test_random_jumps_do_not_rescan_giant_line(self):
        header = b"// prefix\r\n"
        marker = "信号🙂"
        count = 825_000
        self.path.write_bytes(header + marker.encode() * count + b"target\r\nwire tail;\n")
        source = open_source(self.path)
        column = len(marker) * count + 1
        offset = len(header) + len(marker.encode()) * count
        reads = []

        class MeasuredFile(io.FileIO):
            def readinto(self, buffer):
                size = super().readinto(buffer)
                reads.append(size)
                return size

        def measured_open(path, mode):
            return io.BufferedReader(MeasuredFile(path, mode))

        with patch.object(Path, "open", measured_open):
            for operation, expected in (
                (lambda: source.read(3, 1), ["wire tail;"]),
                (lambda: source.preview(2, 2)["rows"][1], "wire tail;"),
                (lambda: source.columns(2, column)["text"], "target"),
                (lambda: source.search_page("target", 2, column)["items"][0]["column"], column),
                (lambda: source.range_text(2, column, 2, column + 6), "target"),
                (lambda: _coordinate_at_byte(source, offset), (2, column)),
            ):
                reads.clear()
                self.assertEqual(operation(), expected)
                self.assertLess(sum(reads), LIMIT, "read the long line from its beginning")
        self.path.write_bytes(b"replacement")
        with self.assertRaises(Changed):
            source.coordinate_at_byte(offset)

    def test_utf8_crlf_and_exact_chunk_boundaries(self):
        # The first boundary splits an emoji. The second splits a CRLF.
        first = "a" * (LIMIT - 2) + "🙂"
        first += "b" * (2 * LIMIT - len(first.encode()) - 1)
        self.path.write_bytes(first.encode() + b"\r\n" + b"x\n" * 255 + "末尾".encode())
        source = open_source(self.path)
        for offset, expected in (
            (65536, (1, 65537)),
            (LIMIT - 2, (1, LIMIT - 1)),
            (LIMIT + 2, (1, LIMIT)),
            (2 * LIMIT - 1, (1, len(first) + 1)),
            (2 * LIMIT + 1, (2, 1)),
            (2 * LIMIT + 1 + 510, (257, 1)),
            (self.path.stat().st_size, (257, 3)),
        ):
            self.assertEqual(_coordinate_at_byte(source, offset), expected)
            self.assertEqual(source.byte_offset(*expected), offset)
        self.assertEqual(source.coordinate_at_byte(2 * LIMIT), (1, len(first) + 1))
        for invalid in (-1, LIMIT, self.path.stat().st_size + 1):
            with self.assertRaises(ValueError):
                source.coordinate_at_byte(invalid)
        with self.assertRaises(ValueError):
            source.columns(1, len(first) + 2)

    def test_live_and_pinned_indexes_reopen_and_repair_legacy_offsets(self):
        self.path.write_bytes(b"a" * (3 * LIMIT - 1) + b"\n")
        paths = {"ART-RTL": self.path}

        def load():
            return index_files(paths, self.root, cache=self.root)["ART-RTL"]

        source = load()
        self.assertEqual(len(source.pack_index()), 8 + 2 * 24)
        with patch("source_archive.source_index.cache_dir", return_value=self.root):
            archive = SourceArchive(self.root)
            archive.pin("ART-RTL", source)
            with patch.object(Source, "__init__", side_effect=AssertionError("unexpected rescan")):
                live = load()
                pinned = SourceArchive(self.root).get("ART-RTL", source.hash)
            for restored in (live, pinned):
                self.assertEqual(restored.pack_index(), source.pack_index())
                self.assertEqual(restored.coordinate_at_byte(3 * LIMIT), (2, 1))
                self.assertEqual(restored.read(2, 1), [""])
            # Legacy cache rows only stored the array of line starts.
            db = sqlite3.connect(self.root / "offsets-v1.sqlite")
            try:
                with db:
                    db.execute("UPDATE offsets SET data=substr(data,1,8)")
            finally:
                db.close()
            self.assertEqual(load().pack_index(), source.pack_index())


if __name__ == "__main__":
    unittest.main()
