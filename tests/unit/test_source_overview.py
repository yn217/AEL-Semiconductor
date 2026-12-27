import tempfile
import unittest
from pathlib import Path

from source_index import Changed, open_source


class SourceOverviewTests(unittest.TestCase):
    def test_bins_cover_unicode_crlf_source(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "large.sv"
            path.write_bytes(("信号 abc\r\n" * 1300).encode())
            source = open_source(path)
            for limit in (1, 2, 512):
                result = source.overview(limit)
                bins = result["bins"]
                self.assertLessEqual(len(bins), limit)
                self.assertEqual(bins[0][0], 1)
                self.assertEqual(bins[-1][1], source.lines + 1)
                self.assertTrue(all(a[1] == b[0] for a, b in zip(bins, bins[1:])))
                self.assertEqual(sum(b[2] for b in bins), path.stat().st_size)
            for limit in (0, 513, True):
                with self.assertRaises(ValueError):
                    source.overview(limit)
            path.write_bytes(b"changed\n")
            with self.assertRaises(Changed):
                source.overview()

    def test_empty_and_exact_stride(self):
        with tempfile.TemporaryDirectory() as folder:
            for i, data in enumerate((b"", b"\n" * 256, b"x" * 10)):
                path = Path(folder) / str(i)
                path.write_bytes(data)
                source = open_source(path)
                bins = source.overview()["bins"]
                self.assertEqual(bins[-1][1], source.lines + 1)
                self.assertEqual(sum(b[2] for b in bins), len(data))
