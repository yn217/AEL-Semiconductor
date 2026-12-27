import unittest
from unittest.mock import patch

import browse


class DeferredCandidatesTest(unittest.TestCase):
    def test_dense_field_pages_do_not_materialize_all_links(self):
        rows = [
            dict(id="VP-A", kind="VerificationPattern", title="Pattern",
                 profiles=["default"], lifecycle="active", requirements=[]),
            dict(id="SVA-A", kind="Artifact", artifactKind="sva", path="a.sv"),
            dict(id="A-1", kind="Anchor", valid=True, artifact="SVA-A",
                 snapshot=dict(span=dict(startLine=1, startColumn=1, endLine=1, endColumn=2))),
        ]
        for i in range(55):
            rows.append(dict(id=f"T-{i}", kind="Trace", relation="observed_by",
                reviewState="approved" if i % 2 else "proposed",
                **{"from": {"id": "VP-A", "fieldId": "CP-1"}}, to={"id": "SVA-A"},
                anchors=[dict(anchorId="A-1")]))
        index = browse.BrowseIndex(rows)
        with patch.object(browse, "PATTERN_LINK_DEFER", 10), patch.object(
                index, "pattern_fields", side_effect=AssertionError("eager materialization")):
            for start in (0, 20, 40, 0, 54, 55):
                page = index.pattern_field_page("VP-A", "observed", "CP-1", start)
                self.assertEqual(page["total"], 55)
                self.assertEqual([item["traceId"] for item in page["items"]],
                                 [f"T-{i}" for i in range(start, min(start + 20, 55))])
            self.assertEqual(index.pattern_field_page("VP-A", "observed", "missing")["total"], 0)

    def test_representatives_separate_review_state_and_artifact_kind(self):
        rows = [
            dict(id="VP-A", kind="VerificationPattern", title="Pattern",
                 profiles=["default"], lifecycle="active", requirements=[]),
            dict(id="SVA-A", kind="Artifact", artifactKind="sva", path="a.sv"),
            dict(id="CHK-A", kind="Artifact", artifactKind="checker", path="b.sv"),
        ]
        for aid, artifact, line in (("A-1", "SVA-A", 10), ("A-2", "SVA-A", 2),
                                     ("A-3", "SVA-A", 6), ("A-4", "CHK-A", 1)):
            rows.append(dict(id=aid, kind="Anchor", valid=True, artifact=artifact,
                snapshot=dict(span=dict(startLine=line, startColumn=1, endLine=line, endColumn=2))))
        for tid, aid, state in (("T-1", "A-1", "proposed"), ("T-2", "A-2", "proposed"),
                                ("T-3", "A-3", "approved"), ("T-4", "A-4", "rejected")):
            rows.append(dict(id=tid, kind="Trace", relation="observed_by", reviewState=state,
                **{"from": {"id": "VP-A", "fieldId": "CP-1"}}, to={"id": "SVA-A"},
                anchors=[dict(anchorId=aid)]))
        with patch.object(browse, "PATTERN_LINK_DEFER", 0):
            for ordered in (rows, list(reversed(rows))):
                summary = browse.BrowseIndex(ordered).deferred_pattern("VP-A")[0]
                self.assertEqual(summary["total"], 3)
                self.assertEqual(summary["candidateFirst"]["sva"]["id"], "A-2")
                self.assertEqual(summary["approvedFirst"]["sva"]["id"], "A-3")
                self.assertNotIn("checker", summary["candidateFirst"])
