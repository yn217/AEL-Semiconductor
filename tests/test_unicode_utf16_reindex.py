"""REM-009 / AT-021 / UIA-08: UTF-8 byte, code-point column and UTF-16 unit agreement after a real reindex."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import source_index as idx

LONG = "信号🙂a" * 30000


class UnicodeUtf16ReindexTest(unittest.TestCase):
    def check(self, source, text):
        data = text.encode("utf8")
        lines = text.split("\r\n")
        start = 0
        for number, row in enumerate(lines, 1):
            points = list(row)
            probes = {1, 2, len(points), len(points) + 1}
            probes |= {i for i, ch in enumerate(points, 1) if ord(ch) > 0xFFFF and i < 50}
            if len(points) > 1000:
                probes |= {1001, 60001, 90000, 120001}
            for column in sorted(p for p in probes if 1 <= p <= len(points) + 1):
                expected = start + len("".join(points[:column - 1]).encode("utf8"))
                self.assertEqual(source.byte_offset(number, column), expected, (number, column))
                self.assertEqual(source.coordinate_at_byte(expected), (number, column))
                utf16 = len("".join(points[:column - 1]).encode("utf-16-le")) // 2
                prefix = data[start:expected].decode("utf8")
                self.assertEqual(len(prefix.encode("utf-16-le")) // 2, utf16)
            start += len(row.encode("utf8")) + 2
        return lines

    def test_reindexed_long_lines_match_original_text(self):
        text = "前置😀\r\n" + LONG + "\r\n短い行😀x\r\n" + LONG + "終"
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder / "rtl.sv"
            path.write_bytes(text.encode("utf8"))
            cache = folder / "cache"
            cache.mkdir()
            first = idx.index_files({"rtl": path}, folder, cache=cache, full=True)["rtl"]
            self.check(first, text)
            again = idx.index_files({"rtl": path}, folder, cache=cache)["rtl"]
            self.check(again, text)
            last = len(LONG) + 1
            self.assertEqual(again.range_text(4, last - 1, 4, last + 1), "a終")
            self.assertEqual(again.range_text(3, 3, 3, 6), "行😀x")

    def test_changed_source_is_rejected_after_reindex(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder / "rtl.sv"
            path.write_bytes(("甲😀\r\n" + LONG).encode("utf8"))
            cache = folder / "cache"
            cache.mkdir()
            source = idx.index_files({"rtl": path}, folder, cache=cache, full=True)["rtl"]
            path.write_bytes(("甲😀\r\n" + LONG + "!").encode("utf8"))
            with self.assertRaises(idx.Changed):
                source.byte_offset(2, 100)

    def test_lone_cr_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.sv"
            path.write_bytes("a😀\rb\r\n".encode("utf8"))
            with self.assertRaises(idx.UnsupportedNewline):
                idx.Source(path, idx.version(path.stat()))


if __name__ == "__main__":
    unittest.main()
