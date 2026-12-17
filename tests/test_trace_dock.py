import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex


class TraceDockTest(unittest.TestCase):
    def setUp(self):
        rows = [dict(id="REQ", kind="Requirement", sourceAnchors=[]),
                dict(id="CHILD", kind="Requirement", parent="REQ", sourceAnchors=[]),
                dict(id="ART", kind="Artifact", artifactKind="rtl", path="rtl.sv"),
                dict(id="ANC", kind="Anchor", valid=True, artifact="ART",
                     snapshot=dict(span=dict(startLine=1, endLine=1, startColumn=1, endColumn=2)))]
        for i in range(205):
            rows.append(dict(id=f"TR-{i}", kind="Trace", relation="implemented_by",
                             reviewState="stale" if i >= 100 else "approved",
                             **{"from": {"id": "CHILD"}, "to": {"id": "ART"}},
                             anchors=[dict(anchorId="ANC", role="guard")]))
        self.index = BrowseIndex(rows)

    def test_filter_and_paging_include_inactive_without_affecting_follow(self):
        first = self.index.trace_dock_page("REQ", 0, "stale")
        second = self.index.trace_dock_page("REQ", 100, "stale")
        self.assertEqual(first["total"], 105)
        self.assertEqual(len(second["items"]), 5)
        self.assertEqual(second["items"][0]["owner"], "CHILD")
        self.assertEqual(self.index.trace_dock_page("REQ", 0, "stale")["items"], first["items"])
        self.assertEqual(self.index.trace_dock_page("REQ", 0, "all")["total"], 205)
        self.assertEqual(self.index.implementation("REQ")["direct"] +
                         self.index.implementation("REQ")["indirect"], 100)

    def test_invalid_parameters(self):
        with self.assertRaises(ValueError):
            self.index.trace_dock_page("REQ", 0, "unknown")
        with self.assertRaises(ValueError):
            self.index.trace_dock_page("REQ", -1)
        with self.assertRaises(KeyError):
            self.index.trace_dock_page("MISSING")


if __name__ == "__main__":
    unittest.main()
