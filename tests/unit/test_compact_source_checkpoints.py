import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import source_index as index


class CompactCheckpointTests(unittest.TestCase):
    def test_large_source_roundtrip_and_navigation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "large.sv"
            path.write_bytes(("信abc\r\n" * 300000).encode("utf8"))
            source = index.Source(path, index.version(path.stat()))
            points = list(source._checkpoints)
            self.assertGreater(len(points), 1)
            legacy = list(source.offsets)
            for point in points:
                legacy.extend(point)
            packed = struct.pack("<" + "Q" * len(legacy), *legacy)
            self.assertEqual(source.pack_index(), packed)
            restored = index.Source.__new__(index.Source)
            restored.path, restored.stamp, restored.lines = path, source.stamp, source.lines
            restored.hash, restored.lf_hash = source.hash, source.lf_hash
            restored._init_caches()
            restored.unpack_index(packed)
            self.assertEqual(list(restored._checkpoints), points)
            for line in (1, 120000, 240000, 300001):
                offset = restored.byte_offset(line, 1)
                self.assertEqual(restored.coordinate_at_byte(offset), (line, 1))
            with patch.object(index.Checkpoints, "__getitem__", side_effect=AssertionError("scan")):
                self.assertGreater(index.indexed_weight(restored), 0)

    def test_rejects_partial_checkpoint(self):
        from array import array
        with self.assertRaises(ValueError):
            index.Checkpoints(array("Q", [1, 2]))


if __name__ == "__main__":
    unittest.main()
