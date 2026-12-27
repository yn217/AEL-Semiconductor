import unittest
import hashlib
from pathlib import Path
import tempfile

from source_map_projection import page, original_window, original_pdf, locate
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_source_coverage_ledger import scope, entry, unit


class SourceMapProjectionTest(unittest.TestCase):
    def test_native_pdf_is_bound_to_map_and_original_revision(self):
        with tempfile.TemporaryDirectory() as root:
            raw = b"%PDF-1.4\nfixture"
            path = Path(root) / "source.pdf"
            path.write_bytes(raw)
            s = scope([unit("P1")], [entry("E1", locator=dict(page=2))])
            s.update(generation=1, storeVersion=1)
            s["documents"][0].update(relativePath="source.pdf", sha256=hashlib.sha256(raw).hexdigest())
            token = page(s)["mapSnapshotId"]
            self.assertEqual(original_window(root, s, token, "E1")["reason"], "NATIVE_PDF_AVAILABLE")
            self.assertEqual(original_pdf(root, s, token, "E1"), raw)
            path.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                original_pdf(root, s, token, "E1")

    def test_original_window_is_bound_to_document_hash(self):
        with tempfile.TemporaryDirectory() as root:
            raw = b"# Heading\nOriginal text\n"
            (Path(root) / "source.md").write_bytes(raw)
            s = scope([unit("P1")], [entry("E1", locator=dict(kind="markdown", startLine=2, endLine=2))])
            s.update(generation=1, storeVersion=1)
            s["documents"][0].update(relativePath="source.md", sha256=hashlib.sha256(raw).hexdigest())
            token = page(s)["mapSnapshotId"]
            self.assertEqual(original_window(root, s, token, "E1")["lines"][1], "Original text")
            (Path(root) / "source.md").write_bytes(b"changed\n")
            with self.assertRaises(ValueError):
                original_window(root, s, token, "E1")
    def test_snapshot_paging_and_independent_states(self):
        s = scope(units=[unit("P1")], entries=[entry("E1"), entry("E2", disp="NO_REQUIREMENT",
                  reason="reviewed", sourcePosition="p1", review="APPROVED")])
        s["storeVersion"] = 1
        s["generation"] = 1
        first = page(s, limit=1)
        self.assertEqual(len(first["layers"]), 12)
        self.assertEqual(first["nextOffset"], 1)
        second = page(s, first["mapSnapshotId"], offset=1)
        self.assertEqual(second["items"][0]["layers"]["L05"], "NO_REQUIREMENT")
        self.assertEqual(locate(s, "E2", limit=1)["offset"], 1)
        s["storeVersion"] = 2
        with self.assertRaises(ValueError):
            page(s, first["mapSnapshotId"])
