import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_index import Source, ValidationReader, Changed, version


class ValidationReaderTest(unittest.TestCase):
    def test_sparse_utf8_offsets_on_repeated_long_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            line = "信😀aé" * 12000
            path.write_bytes(("先頭\r\n" + line + "\r\n").encode("utf8"))
            source = Source(path, version(path.stat()))
            with ValidationReader(source) as reader:
                for position in (0, 255, 256, 257, 8191, len(line), 1024):
                    self.assertEqual(reader.byte_offset(2, position + 1),
                                     len("先頭\r\n".encode()) + len(line[:position].encode()))
                self.assertEqual(reader.range_text(2, 8192, 2, 8200), line[8191:8199])
                self.assertLessEqual(reader.text_bytes, 2 * 2**20)

    def test_matches_normal_reader_and_rejects_invalid_ranges(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_bytes(("信号😀abc\r\n" * 600).encode())
            source = Source(path, version(path.stat()))
            with ValidationReader(source) as reader:
                for line in (1, 255, 256, 257, 512, 599):
                    for start, end in ((1, 4), (3, 7)):
                        self.assertEqual(reader.range_text(line, start, line, end),
                                         source.range_text(line, start, line, end))
                self.assertEqual(reader.range_text(1, 2, 2, 3), source.range_text(1, 2, 2, 3))
                with self.assertRaises(ValueError):
                    reader.range_text(1, 1, 1, 99)

    def test_cached_offsets_variable_utf8_and_block_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            rows = [("信😀" * (i % 7) + str(i)).encode("utf8") for i in range(800)]
            path.write_bytes(b"\r\n".join(rows))
            source = Source(path, version(path.stat()))
            with ValidationReader(source) as reader:
                for line in (800, 256, 257, 512, 513, 1, 799, 255):
                    prefix = sum(len(row) + 2 for row in rows[:line - 1])
                    self.assertEqual(reader.byte_offset(line), prefix)
                    first = rows[line - 1].decode("utf8")[:1]
                    self.assertEqual(reader.byte_offset(line, 2), prefix + len(first.encode("utf8")))
                    self.assertEqual(reader.range_text(line, 1, line, 2), first)

    def test_changed_source_rejected_on_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_bytes(b"abc\n")
            source = Source(path, version(path.stat()))
            with self.assertRaises(Changed):
                with ValidationReader(source):
                    path.write_bytes(b"changed\n")


if __name__ == "__main__":
    unittest.main()
