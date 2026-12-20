import unittest

from browse import BrowseIndex


class SourcePreviewCatalogTests(unittest.TestCase):
    def test_rtl_prefetch_uses_only_direct_approved_valid_rtl(self):
        def anchor(aid, artifact, line, valid=True):
            return dict(id=aid, kind="Anchor", valid=valid, artifact=artifact,
                        snapshot=dict(span=dict(startLine=line, startColumn=1, endLine=line, endColumn=4)))

        def trace(tid, state, aid):
            return dict(id=tid, kind="Trace", relation="implemented_by", reviewState=state,
                        **{"from": {"id": "REQ-A"}}, anchors=[{"anchorId": aid}])

        rows = [dict(id="REQ-A", kind="Requirement", title="A", sourceAnchors=[]),
                dict(id="ART-R", kind="Artifact", artifactKind="rtl", path="a.sv"),
                dict(id="ART-S", kind="Artifact", artifactKind="spec", path="a.md"),
                anchor("ANC-1", "ART-R", 10), anchor("ANC-2", "ART-R", 2),
                anchor("ANC-3", "ART-R", 1, False), anchor("ANC-4", "ART-S", 1),
                anchor("ANC-5", "ART-R", 1), trace("TR-1", "approved", "ANC-1"),
                trace("TR-2", "approved", "ANC-2"), trace("TR-3", "approved", "ANC-3"),
                trace("TR-4", "approved", "ANC-4"), trace("TR-5", "proposed", "ANC-5")]
        catalog = {row["id"]: row for row in BrowseIndex(rows).catalog}
        self.assertEqual(catalog["REQ-A"]["rtlPrefetch"]["id"], "ANC-2")
        self.assertNotIn("rtlPrefetch", rows[0])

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
