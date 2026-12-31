import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_index import Changed, Source, UnsupportedNewline, ValidationReader, version
from contextlib import ExitStack
from task_router import _ValidationSources


class SourceColumnsTest(unittest.TestCase):
    def test_reader_reuse_resets_cache_budgets(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rtl.sv"
            path.write_bytes(("信号\n" * 520).encode("utf8"))
            reader = ValidationReader(Source(path, version(path.stat())))
            for _ in range(2):
                with reader:
                    reader.byte_offset(1, 2)
                    self.assertGreater(reader.cached_bytes, 0)
                    self.assertGreater(reader.text_bytes, 0)
                self.assertEqual((reader.cached_bytes, reader.text_bytes), (0, 0))
                self.assertFalse(reader.blocks or reader.text_lines)

    def test_reverse_coordinate_reuses_exact_sparse_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wide.sv"
            path.write_bytes(("信" * 30000 + "\r\n次").encode("utf8"))
            source = Source(path, version(path.stat()))
            offset = source.byte_offset(1, 30001)
            with patch.object(Path, "open", side_effect=AssertionError("unexpected open")):
                self.assertEqual(source.coordinate_at_byte(offset), (1, 30001))
            path.write_bytes(b"changed")
            with self.assertRaises(Changed):
                source.coordinate_at_byte(offset)

    def test_cached_offsets_avoid_open_and_reject_changed_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_bytes("甲😀abc\r\n次行".encode("utf8"))
            source = Source(path, version(path.stat()))
            self.assertEqual(source.byte_offset(1, 1), 0)
            self.assertEqual(source.byte_offset(1, 3), len("甲😀".encode("utf8")))
            with patch.object(Path, "open", side_effect=AssertionError("unexpected open")):
                self.assertEqual(source.byte_offset(1, 1), 0)
                self.assertEqual(source.byte_offset(1, 3), len("甲😀".encode("utf8")))
            with self.assertRaises(ValueError):
                source.byte_offset(True, 1)
            path.write_bytes(b"changed source")
            with self.assertRaises(Changed):
                source.byte_offset(1, 3)

    def test_range_and_column_windows_share_one_open_stream(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_bytes("甲😀abc\r\n次行\r\n終".encode("utf8"))
            source = Source(path, version(path.stat()))
            original_open = Path.open
            opened = []

            def tracked_open(target, *args, **kwargs):
                opened.append(target)
                return original_open(target, *args, **kwargs)

            with patch.object(Path, "open", tracked_open):
                self.assertEqual(source.range_text(1, 2, 2, 2), "😀abc\n次")
                self.assertEqual(len(opened), 1)
                opened.clear()
                self.assertEqual(source.columns(1, 2, 2), dict(text="😀a", next=4))
                self.assertEqual(len(opened), 1)
            path.write_bytes(b"changed")
            for operation in (lambda: source.range_text(1, 2, 2, 2),
                              lambda: source.columns(1, 2, 2),
                              lambda: source.byte_offset(1, 2)):
                with self.assertRaises(Changed):
                    operation()

    def test_validation_reuses_overflow_reader_and_checks_eviction(self):
        with tempfile.TemporaryDirectory() as folder:
            sources = {}
            for key in ('A', 'B', 'C'):
                path = Path(folder) / (key + '.sv')
                path.write_bytes(b'abc\n')
                sources[key] = Source(path, version(path.stat()))
            opened = []

            class CountingReader(ValidationReader):
                def __enter__(self):
                    opened.append(self.source.path.stem)
                    return super().__enter__()

            with patch('source_index.ValidationReader', CountingReader), ExitStack() as stack:
                readers = _ValidationSources(sources, stack, limit=1)
                readers.get('A')
                b = readers.get('B')
                for _ in range(100):
                    self.assertIs(readers.get('B'), b)
                readers.get('A')
                self.assertIs(readers.get('B'), b)
                readers.get('C')
                readers.get('B')
            self.assertEqual(opened, ['A', 'B', 'C', 'B'])
            with self.assertRaises(Changed):
                with ExitStack() as stack:
                    readers = _ValidationSources(sources, stack, limit=1)
                    readers.get('A')
                    readers.get('B')
                    sources['B'].path.write_bytes(b'changed baseline')
                    readers.get('C')

    def test_short_offsets_do_not_read_a_long_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wide.sv"
            path.write_bytes(("信😀" * 100000).encode("utf8"))
            source = Source(path, version(path.stat()))
            reads = []
            original_open = Path.open

            class Stream:
                def __init__(self, stream):
                    self.stream = stream

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return self.stream.__exit__(*args)

                def __getattr__(self, name):
                    return getattr(self.stream, name)

                def readline(self, size):
                    reads.append(size)
                    return self.stream.readline(size)

            def tracked_open(path, *args, **kwargs):
                return Stream(original_open(path, *args, **kwargs))

            with patch.object(Path, "open", tracked_open):
                self.assertEqual(source.byte_offset(1, 1), 0)
                self.assertEqual(reads, [])
                self.assertEqual(source.byte_offset(1, 2), len("信".encode()))
                self.assertLessEqual(max(reads), 6)
                self.assertEqual(source.byte_offset(1, 3), len("信😀".encode()))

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

    def test_column_pages_reject_standalone_cr_and_preserve_crlf_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_bytes(("😀" * 4 + "\rX\r\n次\n").encode("utf8"))
            with self.assertRaises(UnsupportedNewline):
                Source(path, version(path.stat()))
            path.write_bytes(("😀" * 4 + "XY\r\n次\n").encode("utf8"))
            source = Source(path, version(path.stat()))
            first = source.columns(1, 1, 4)
            self.assertEqual(first, dict(text="😀" * 4, next=5))
            self.assertEqual(source.columns(1, 5, 2), dict(text="XY", next=None))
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
