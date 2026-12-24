import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from source_index import Changed, IndexCancelled, Source, open_source, version


class EmptySourceSearchTests(unittest.TestCase):
    def test_absent_literal_containment_reuses_only_complete_version(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.sv"
            path.write_text("wire reset_n; // 日本語\n", encoding="utf8")
            source = open_source(path)
            self.assertEqual(source.search_page("不存在"), {"items": [], "next": None})
            self.assertEqual(source.search_page("missing"), {"items": [], "next": None})
            with patch.object(source, "_search_page", side_effect=AssertionError("unexpected scan")):
                for term in ("prefix不存在suffix", "missing_extra", "xmissing"):
                    self.assertEqual(source.search_page(term), {"items": [], "next": None})
                canceled = Event(); canceled.set()
                with self.assertRaises(IndexCancelled):
                    source.search_page("missing_extra", cancel=canceled)
            # A shorter query or a different case cannot be inferred absent.
            self.assertTrue(source.search_page("reset")["items"])
            self.assertTrue(source.search_page("日本語")["items"])
            path.write_text("wire missing_extra;\n", encoding="utf8")
            with self.assertRaises(Changed):
                source.search_page("missing_extra")

    def test_cached_hits_and_absence_validate_path_without_reopening(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.sv"
            path.write_bytes(b"wire needle;\n")
            source = open_source(path)
            hit = source.search_page("needle")
            self.assertEqual(source.search_page("missing"), {"items": [], "next": None})
            with patch.object(Path, "open", side_effect=AssertionError("cached search reopened source")):
                self.assertEqual(source.search_page("needle"), hit)
                self.assertEqual(source.search_page("missing"), {"items": [], "next": None})
            path.write_bytes(b"wire changed and longer;\n")
            for term in ("needle", "missing"):
                with self.assertRaises(Changed):
                    source.search_page(term)

    def test_only_complete_contiguous_absence_is_cached(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "large.sv"
            path.write_bytes(b"wire a;\n" * 400_000 + b"wire needle;\n")
            source = open_source(path)
            page = source.search_page("missing")
            self.assertIsNotNone(page["next"])
            # Starting in the middle cannot establish absence from the start.
            other = Source(path, version(path.stat()))
            cursor = page["next"]
            while cursor:
                cursor = other.search_page("missing", **cursor)["next"]
            self.assertNotIn("missing", other._empty_searches)
            cursor = page["next"]
            while cursor:
                cursor = source.search_page("missing", **cursor)["next"]
            self.assertIn("missing", source._empty_searches)
            with patch.object(source, "_search_page", side_effect=AssertionError("unexpected scan")):
                self.assertEqual(source.search_page("missing"), {"items": [], "next": None})
            cursor = {"line": 1, "column": 1}
            found = []
            while cursor:
                page = source.search_page("needle", **cursor)
                found.extend(page["items"])
                cursor = page["next"]
            self.assertTrue(found)
            self.assertNotIn("needle", source._empty_searches)
            path.write_bytes(b"wire missing;\n")
            with self.assertRaises(Changed):
                source.search_page("missing")


if __name__ == "__main__":
    unittest.main()
