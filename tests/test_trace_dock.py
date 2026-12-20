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

    def test_back_navigation_reuses_page_without_rewinding_cursor(self):
        first = self.index.trace_dock_page('REQ', 0, 'all')
        self.index.trace_dock_page('REQ', 100, 'all')
        cursor = self.index.dock_cursors['REQ', 'all']
        iterator, position = cursor['iterator'], cursor['position']
        self.assertEqual(self.index.trace_dock_page('REQ', 0, 'all'), first)
        self.assertIs(cursor['iterator'], iterator)
        self.assertEqual(cursor['position'], position)
        self.assertEqual(len(self.index.trace_dock_page('REQ', 200, 'all')['items']), 5)
        for start in range(20):
            self.index.trace_dock_page('REQ', start, 'all')
        self.assertLessEqual(len(cursor['pages']), 16)

    def test_requirement_source_pages_preserve_unresolved_anchors(self):
        refs = [f"SRC-{i}" for i in range(205)]
        rows = [dict(id="REQ", kind="Requirement", sourceAnchors=refs)]
        rows.extend(dict(id=aid, kind="Anchor", valid=True, artifact="SPEC",
                         snapshot=dict(span=dict(startLine=i + 1, endLine=i + 1,
                                                 startColumn=1, endColumn=2)))
                    for i, aid in enumerate(refs[:-1]))
        index = BrowseIndex(rows)
        pages = [index.trace_dock_sources("REQ", start) for start in (0, 100, 200)]
        self.assertEqual([item["id"] for p in pages for item in p["items"]], refs)
        self.assertIsNone(pages[-1]["items"][-1]["anchor"])
        self.assertEqual(pages[1]["items"][0]["anchor"]["snapshot"]["span"]["startLine"], 101)
        with self.assertRaises(ValueError):
            index.trace_dock_sources("REQ", 206)
        with self.assertRaises(KeyError):
            index.trace_dock_sources("MISSING")


if __name__ == "__main__":
    unittest.main()
