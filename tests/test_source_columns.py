import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import Changed, Source, ValidationReader, version
from contextlib import ExitStack
from task_router import _ValidationSources


class SourceColumnsTest(unittest.TestCase):
    def test_scoped_multiline_validation_and_version_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rtl.sv"
            path.write_bytes("甲😀abc\r\n次行\r\n終".encode("utf8"))
            source = Source(path, version(path.stat()))
            with ExitStack() as stack:
                readers = _ValidationSources({"ART": source}, stack)
                reader = readers.get("ART")
                self.assertIs(reader, readers.get("ART"))
                self.assertIsNone(readers.get("missing"))
                for coordinates in ((1, 2, 2, 2), (1, 1, 3, 2), (2, 1, 2, 3)):
                    self.assertEqual(reader.range_text(*coordinates), source.range_text(*coordinates))
                with self.assertRaises(ValueError):
                    reader.range_text(1, 1, 3, 2, max_bytes=2)
            with self.assertRaises(Changed):
                with ExitStack() as stack:
                    _ValidationSources({"ART": source}, stack).get("ART").range_text(1, 1, 2, 2)
                    path.write_bytes(b"changed")

    def test_column_pages_preserve_embedded_cr_and_crlf_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_bytes(("😀" * 4 + "\rX\r\n次\n").encode("utf8"))
            source = Source(path, version(path.stat()))
            first = source.columns(1, 1, 4)
            self.assertEqual(first, dict(text="😀" * 4, next=5))
            self.assertEqual(source.columns(1, 5, 2), dict(text="\rX", next=None))
            self.assertEqual(source.columns(1, 7, 1), dict(text="", next=None))
            self.assertEqual(source.columns(2, 1, 1), dict(text="次", next=None))
            for args in ((1, 8, 1), (1, 1, 0), (1, 1, True), (True, 1, 1)):
                with self.assertRaises(ValueError):
                    source.columns(*args)

    def test_scoped_offsets_match_individual_unicode_and_crlf(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rtl.sv"
            path.write_bytes(("甲😀abc\r\n" * 520 + "末尾").encode("utf8"))
            source = Source(path, version(path.stat()))
            with ValidationReader(source) as reader:
                for line in (1, 2, 255, 256, 257, 512, 520, 521):
                    for column in (1, 2, 3):
                        self.assertEqual(reader.byte_offset(line, column), source.byte_offset(line, column))
                for line, column in ((0, 1), (1, 0), (1, 7), (522, 1)):
                    with self.assertRaises(ValueError):
                        reader.byte_offset(line, column)

    def test_fence_context_across_sparse_checkpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.md"
            path.write_text("heading\n```sv\n" + "# code\n" * 390 + "```\nafter\n", encoding="utf8")
            source = Source(path, version(path.stat()))
            self.assertEqual(source.markdown_fence(300), ["`", 3])
            self.assertIsNone(source.markdown_fence(394))
            self.assertEqual(source.markdown_fence(260), ["`", 3])

    def test_large_utf8_line_and_following_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "large.sv"
            path.write_bytes(("前置\r\n" + "信号🙂" * 400_000 + "\r\n末尾\n").encode("utf8"))
            source = Source(path, version(path.stat()))
            with self.assertRaises(ValueError):
                source.read(1, 4)
            preview = source.preview(1, 4)
            self.assertEqual(preview["truncated"], [2])
            self.assertEqual(preview["rows"][0], "前置")
            self.assertEqual(preview["rows"][2], "末尾")
            part = source.columns(2, 1_199_995, 8)
            self.assertEqual(part["text"], "信号🙂" * 2)
            self.assertIsNone(part["next"])
            first = source.columns(2, 1, 3)
            self.assertEqual(first, dict(text="信号🙂", next=4))
            self.assertEqual(source.byte_offset(2, 1_000_001),
                             len("前置\r\n".encode()) + len(("信号🙂" * 333_333 + "信").encode()))
            self.assertEqual(source.byte_offset(2, 1_200_001),
                             len("前置\r\n".encode()) + len(("信号🙂" * 400_000).encode()))
            with self.assertRaises(ValueError):
                source.byte_offset(2, 1_200_002)
            with self.assertRaises(ValueError):
                source.columns(2, 1_200_002)
