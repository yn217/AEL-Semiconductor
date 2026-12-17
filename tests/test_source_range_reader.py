import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from serve import source_range_reader
from source_index import Changed


class FakePath:
    def __init__(self, data):
        self.data, self.streams = data, []

    def open(self, mode):
        stream = io.BytesIO(self.data)
        self.streams.append(stream)
        return stream


class FakeSource:
    def __init__(self, data):
        self.path, self.checks = FakePath(data), 0
        self.changed = False

    def check(self, stream):
        self.checks += 1
        if self.changed:
            raise Changed("changed")


class SourceRangeReaderTest(unittest.TestCase):
    def test_reuse_eviction_and_close(self):
        sources = {name: FakeSource(b"abcdef") for name in "ABC"}
        def ref(name):
            return SimpleNamespace(artifact_id=name, start_byte=1, size_bytes=3)
        with source_range_reader(sources, limit=2) as read:
            for name in "ABAC":
                self.assertEqual(read(ref(name)), b"bcd")
            self.assertEqual(len(sources["A"].path.streams), 1)
            self.assertTrue(sources["B"].path.streams[0].closed)
            self.assertEqual(sources["A"].checks, 4)
        self.assertTrue(all(s.closed for src in sources.values() for s in src.path.streams))

    def test_changed_missing_and_short_reads(self):
        source = FakeSource(b"abc")
        with self.assertRaises(Changed):
            with source_range_reader({"A": source}) as read:
                read(SimpleNamespace(artifact_id="A", start_byte=0, size_bytes=5))
        self.assertTrue(source.path.streams[0].closed)
        source.changed = True
        with source_range_reader({"A": source}) as read:
            with self.assertRaises(Changed):
                read(SimpleNamespace(artifact_id="A", start_byte=0, size_bytes=1))
            with self.assertRaises(Changed):
                read(SimpleNamespace(artifact_id="missing", start_byte=0, size_bytes=1))


if __name__ == "__main__":
    unittest.main()
