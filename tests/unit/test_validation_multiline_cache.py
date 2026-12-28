import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_index import Source, ValidationReader, STRIDE, version


class ReadCounter:
    def __init__(self, stream):
        self.stream = stream
        self.reads = 0

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def read(self, size=-1):
        self.reads += 1
        return self.stream.read(size)


class ValidationMultilineCacheTests(unittest.TestCase):
    def test_multiline_anchors_reuse_cached_raw_block(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'source.sv'
            path.write_bytes(('甲😀abc\r\n次行\r\n終\r\n' * STRIDE).encode('utf8'))
            source = Source(path, version(path.stat()))
            ranges = [(1, 2, 3, 2), (2, 1, 3, 1), (1, 1, 2, 3)]
            expected = [source.range_text(*span) for span in ranges]
            with ValidationReader(source) as reader:
                counter = reader.stream = ReadCounter(reader.stream)
                self.assertEqual([reader.range_text(*span) for span in ranges], expected)
                # One read loads the block; anchor extraction performs no more I/O.
                self.assertEqual(counter.reads, 1)

    def test_cross_block_and_size_limit_match_source(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'source.sv'
            path.write_bytes(('信\r\n' * (STRIDE + 3)).encode('utf8'))
            source = Source(path, version(path.stat()))
            span = (STRIDE, 1, STRIDE + 1, 2)
            with ValidationReader(source) as reader:
                self.assertEqual(reader.range_text(*span), source.range_text(*span))
                with self.assertRaises(ValueError):
                    reader.range_text(1, 1, 2, 2, max_bytes=2)
