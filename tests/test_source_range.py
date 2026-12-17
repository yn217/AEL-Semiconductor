import sys
import tempfile
import unittest
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import Source, version
from resolver import resolve
from task_router import _span_text


class SourceRangeTest(unittest.TestCase):
    def test_concurrent_column_checkpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "long.txt"
            path.write_bytes(("😀甲" * 180000 + "\r\n").encode("utf8"))
            source = Source(path, version(path.stat()))
            columns = list(range(250001, 250050))
            def read(column):
                return source.range_text(1, column, 1, column + 2)
            with ThreadPoolExecutor(max_workers=4) as pool:
                self.assertEqual(list(pool.map(read, columns)), ["😀甲" if c % 2 else "甲😀" for c in columns])

    def test_unicode_crlf_and_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.txt"
            path.write_bytes("甲😀乙\r\n次行\r\n".encode("utf8") + b"x" * 2000000)
            source = Source(path, version(path.stat()))
            self.assertEqual(source.range_text(1, 2, 2, 2), "😀乙\n次")
            self.assertEqual(source.range_text(3, 1999990, 3, 1999994), "xxxx")
            anchor = dict(locator=dict(type="range", textHash=sha256(b"xxxx").hexdigest()),
                          snapshot=dict(contentHash=source.hash,
                              span=dict(startLine=3, startColumn=1999990,
                                        endLine=3, endColumn=1999994)))
            self.assertEqual(resolve(source, anchor, search=False)["status"], "resolved")
            self.assertEqual(_span_text(source, anchor["snapshot"]["span"]), "xxxx")
            with self.assertRaises(ValueError):
                source.range_text(3, 1, 3, 100000)
            with self.assertRaises(ValueError):
                source.range_text(1, 4, 1, 2)
            with self.assertRaises(ValueError):
                source.range_text(1, 10, 2, 1)


if __name__ == "__main__":
    unittest.main()
