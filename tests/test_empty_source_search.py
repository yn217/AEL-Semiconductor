import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from source_index import Changed, Source, open_source, version


class EmptySourceSearchTests(unittest.TestCase):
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
