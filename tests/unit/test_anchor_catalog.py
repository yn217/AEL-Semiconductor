import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from browse import BrowseIndex


class AnchorCatalogTest(unittest.TestCase):
    def test_sparse_lazy_catalog_and_bounds(self):
        index = BrowseIndex.__new__(BrowseIndex)
        rows = [dict(id=f"ANC-{i}", snapshot=dict(span=dict(startLine=i+1, endLine=i+1)))
                for i in range(5000)]
        index.anchor_indexes = {"ART-RTL": (rows,)}
        index.small_anchors_by_artifact = {}
        index.anchors = {}
        first = index.anchor_catalog_page("ART-RTL", "ANC-4999")
        self.assertEqual(first, dict(items=[], next=4096))
        last = index.anchor_catalog_page("ART-RTL", "ANC-4999", first["next"])
        self.assertIsNone(last["next"])
        self.assertEqual(last["items"][0]["id"], "ANC-4999")
        self.assertEqual(index.anchor_catalog_page("ART-OTHER")["items"], [])
        with self.assertRaises(ValueError):
            index.anchor_catalog_page("ART-RTL", "x" * 101)

    def test_small_catalog_pages(self):
        index = BrowseIndex.__new__(BrowseIndex)
        index.anchor_indexes = {}
        index.anchors = {}
        index.small_anchors_by_artifact = {"ART-RTL": [
            dict(id=f"ANC-{i}", snapshot=dict(span=dict(startLine=i+1, endLine=i+1)))
            for i in range(3)]}
        page = index.anchor_catalog_page("ART-RTL", size=2)
        self.assertEqual(len(page["items"]), 2)
        self.assertEqual(page["next"], 2)
        self.assertIsNone(index.anchor_catalog_page("ART-RTL", start=2)["next"])

    def test_exact_id_checks_artifact_and_validity(self):
        index = BrowseIndex.__new__(BrowseIndex)
        index.anchors = {"ANC-X": dict(id="ANC-X", valid=True, artifact="ART-RTL",
                                      snapshot=dict(span=dict(startLine=4, endLine=6)))}
        page = index.anchor_catalog_page("ART-RTL", "anc-x")
        self.assertEqual(page["items"][0]["id"], "ANC-X")
        self.assertIsNone(page["next"])
        self.assertEqual(index.anchor_catalog_page("ART-OTHER", "ANC-X")["items"], [])
        index.anchors["ANC-X"]["valid"] = False
        self.assertEqual(index.anchor_catalog_page("ART-RTL", "ANC-X")["items"], [])
