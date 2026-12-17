import unittest

from browse import BrowseIndex


class SourcePreviewCatalogTests(unittest.TestCase):
    def test_only_resolved_source_is_exposed_without_hydrating_requirement(self):
        span = dict(startLine=12, startColumn=1, endLine=12, endColumn=8)
        anchors = [dict(id="ANC-OLD", kind="Anchor", valid=False, artifact="ART-SPEC",
                        snapshot=dict(span=span)),
                   dict(id="ANC-OK", kind="Anchor", valid=True, artifact="ART-SPEC",
                        snapshot=dict(span=span, contentHash="hash"))]
        requirements = [dict(id="REQ-A", kind="Requirement", title="A",
                             sourceAnchors=["ANC-OLD", "ANC-OK"], statement="Full text"),
                        dict(id="REQ-B", kind="Requirement", title="B", sourceAnchors=["ANC-OLD"])]
        index = BrowseIndex(anchors + requirements)
        catalog = {row["id"]: row for row in index.catalog}
        self.assertEqual(catalog["REQ-A"]["sourcePreview"]["id"], "ANC-OK")
        self.assertEqual(catalog["REQ-A"]["sourcePreview"]["snapshot"]["span"], span)
        self.assertNotIn("statement", catalog["REQ-A"])
        self.assertNotIn("sourcePreview", catalog["REQ-B"])
        self.assertNotIn("sourcePreview", requirements[0])


if __name__ == "__main__":
    unittest.main()
