import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import Source, ValidationReader, Changed, version


class ValidationReaderTest(unittest.TestCase):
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
