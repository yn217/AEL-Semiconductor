import unittest
import hashlib
from pathlib import Path
import tempfile

from source_map_projection import page, original_window, original_pdf, locate, document_catalog, pdf_preview
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_source_coverage_ledger import scope, entry, unit


class SourceMapProjectionTest(unittest.TestCase):
    def test_pdf_preview_uses_original_rotation_and_only_known_coordinates(self):
        from unit.test_pdf_text_location import pdf_bytes
        with tempfile.TemporaryDirectory() as root:
            raw = pdf_bytes(rotation=90)
            (Path(root) / "source.pdf").write_bytes(raw)
            locator = dict(kind="PDF_BBOX", page=1, bbox=[10, 20, 50, 60], coordinateSystem="PDF_BOTTOM_LEFT")
            s = scope([unit("P1")], [entry("E1", locator=locator)], storeVersion=1, generation=1)
            s["coverageScopeId"] = "rotated-pdf-preview"
            s["documents"][0].update(relativePath="source.pdf", sha256=hashlib.sha256(raw).hexdigest())
            token = page(s)["mapSnapshotId"]
            result = pdf_preview(root, s, token, "E1")
            self.assertEqual(result["geometry"]["rotation"], 90)
            for actual, expected in zip(result["overlay"], [.7, .05, .9, .25]):
                self.assertAlmostEqual(actual, expected)
            self.assertTrue(result["image"].startswith("iVBOR"))

    def test_filtered_pages_reuse_snapshot_positions(self):
        s = scope([unit("P1", count=3)], [entry("E1"), entry("E2"), entry("E3")],
                  storeVersion=1, generation=1)
        s["coverageScopeId"] = "filtered-position-pages"
        full = page(s)
        state = full["items"][0]["layers"]["L02"]
        expected = [r for r in full["items"] if r["layers"].get("L02", "UNKNOWN") == state]
        first = page(s, token=full["mapSnapshotId"], state=state, limit=1)
        rest = page(s, token=full["mapSnapshotId"], state=state, offset=1, limit=100)
        self.assertEqual(first["items"] + rest["items"], expected)
        self.assertEqual(rest["total"], len(expected))
        scoped = page(s, token=full["mapSnapshotId"], source=expected[0]["sourceId"], state=state)
        self.assertEqual(scoped["items"], [r for r in expected if r["sourceId"] == expected[0]["sourceId"]])

    def test_document_catalog_is_filtered_and_paged(self):
        s = scope([unit("P1")], [entry("E1")], storeVersion=1, generation=1)
        s["coverageScopeId"] = "document-catalog"
        s["documents"].extend(dict(sourceId=f"DOC-{i}", registration="REGISTERED") for i in range(5))
        token = page(s)["mapSnapshotId"]
        result = document_catalog(s, token, "doc-", offset=2, limit=2)
        self.assertEqual([d["id"] for d in result["documents"]], ["DOC-2", "DOC-3"])
        self.assertEqual((result["documentTotal"], result["documentNext"]), (5, 4))
        self.assertEqual(document_catalog(s, token, "DOC-4")["documentTotal"], 1)

    def test_paging_can_omit_unchanged_catalog(self):
        s = scope([unit("P1")], [entry("E1")], storeVersion=1, generation=1)
        s["coverageScopeId"] = "compact-map"
        full = page(s)
        compact = page(s, token=full["mapSnapshotId"], include_catalog=False)
        self.assertNotIn("documents", compact)
        self.assertNotIn("layers", compact)
        self.assertEqual(compact, {k: v for k, v in full.items() if k not in ("documents", "layers")})

    def test_reverse_requirement_lookup_is_paged_and_snapshot_bound(self):
        s = scope([unit("P1", count=3)], [entry("E1", requirementRefs=["R-shared"]),
                  entry("E2", requirementRefs=["R-shared", "R-other"]),
                  entry("E3", requirementRefs=["R-shared"])], storeVersion=1, generation=1)
        s["coverageScopeId"] = "reverse-lookup"
        token = page(s)["mapSnapshotId"]
        first = locate(s, "R-shared", limit=2, token=token)
        self.assertEqual([x["entryId"] for x in first["locations"]], ["E1", "E2"])
        self.assertEqual((first["total"], first["nextOffset"]), (3, 2))
        last = locate(s, "R-shared", limit=2, offset=2, token=token)
        self.assertEqual(last["locations"][0]["entryId"], "E3")
        self.assertIsNone(last["nextOffset"])
        s["storeVersion"] = 2
        with self.assertRaises(ValueError):
            locate(s, "R-shared", token=token)

    def test_structural_and_unknown_overlays_do_not_add_obligations(self):
        u = unit("P1")
        u.update(displayElements=[dict(id="T1", kind="TABLE_ROW", locator=dict(page=1))],
                 unknownRegions=[dict(localId="unknown-1", locator=dict(page=1), reason="NO_TEXT_LAYER")])
        s = scope([u], [entry("E1", kind="TABLE_CELL")], storeVersion=1, generation=1)
        s["coverageScopeId"] = "structural-overlay"
        rows = page(s)["items"]
        self.assertEqual([r["targetType"] for r in rows], ["CELL", "ROW", "UNPARSED"])
        self.assertTrue(rows[1]["displayOnly"])
        self.assertEqual(rows[2]["reasons"], ["NO_TEXT_LAYER"])
        self.assertEqual(len(s["entries"]), 1)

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

    def test_selected_metadata_reuses_denominator_for_pinned_generation(self):
        from unittest.mock import patch
        from sael.source import source_map_projection as projection
        s = scope([unit("P1")], [entry("E1"), entry("E2")], storeVersion=71, generation=71)
        s["coverageScopeId"] = "metadata-reuse"
        with patch.object(projection.ledger, "denominator_summary", wraps=projection.ledger.denominator_summary) as aggregate:
            token = projection.index(s)[0]
            first, state = projection._metadata(s, token)
            second, repeated = projection._metadata(s, token)
            self.assertIs(first, second)
            self.assertEqual(state, repeated)
            self.assertEqual(aggregate.call_count, 1)
        self.assertIn("E2", first["entries"])
