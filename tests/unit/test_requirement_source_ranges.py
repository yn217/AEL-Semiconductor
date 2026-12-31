import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from browse import BrowseIndex


class RequirementSourceRangesTest(unittest.TestCase):
    def test_missing_and_invalid_sources_remain_visible_outside_file_counts(self):
        anchor = dict(id='A', kind='Anchor', valid=False, artifact='F',
                      snapshot=dict(span=dict(startLine=1, startColumn=1, endLine=1, endColumn=2)))
        index = BrowseIndex([dict(id='R', kind='Requirement', title='R', sourceAnchors=['A', 'MISSING', 'A']), anchor])
        self.assertEqual(index.source_files('R')['unresolvedCount'], 2)
        self.assertEqual(index.source_files('R')['totalRanges'], 0)
        self.assertEqual([r['state'] for r in index.unresolved_sources('R')['items']], ['invalid', 'missing'])

    def test_file_navigation_reuses_requirement_anchor_grouping(self):
        class CountingAnchors(dict):
            reads = 0
            def get(self, *args):
                self.reads += 1
                return super().get(*args)
        files = [dict(id=f'F{i}', kind='Artifact', artifactKind='spec', path=f'{i}.md') for i in range(4)]
        anchors = [dict(id=f'A{i}', kind='Anchor', valid=True, artifact=f'F{i}',
                        snapshot=dict(span=dict(startLine=1, startColumn=1, endLine=1, endColumn=2))) for i in range(4)]
        index = BrowseIndex([dict(id='R', kind='Requirement', title='R', sourceAnchors=[a['id'] for a in anchors]),
                             *files, *anchors])
        index.anchors = CountingAnchors(index.anchors)
        index.source_files('R')
        reads = index.anchors.reads
        for file in files:
            self.assertEqual(index.source_locations('R', file['id'])['total'], 1)
        self.assertEqual(index.anchors.reads, reads)

    def test_source_files_are_distinct_searchable_and_paged(self):
        files = [dict(id=f"ART-{i:02}", kind="Artifact", artifactKind="spec", path=f"spec/{i:02}.md")
                 for i in range(55)]
        anchors = [dict(id=f"ANC-{i}", kind="Anchor", valid=True, artifact=f["id"],
                        snapshot=dict(span=dict(startLine=i+2, startColumn=1, endLine=i+2, endColumn=2)))
                   for i, f in enumerate(files)]
        req = dict(id="REQ-ONE", kind="Requirement", title="One",
                   sourceAnchors=[a["id"] for a in anchors] + ["ANC-0"])
        index = BrowseIndex([req, *files, *anchors])
        first = index.source_files("REQ-ONE")
        self.assertEqual(first["total"], 55)
        self.assertEqual(len(first["items"]), 50)
        self.assertEqual(first["items"][0]["count"], 1)
        self.assertEqual(first["totalRanges"], 55)
        self.assertEqual(index.source_files("REQ-ONE", query="SPEC/54")["totalRanges"], 1)
        self.assertEqual(len(index.source_files("REQ-ONE", 50)["items"]), 5)
        self.assertEqual(index.source_files("REQ-ONE", query="SPEC/54")["items"][0]["id"], "ART-54")
        selected = index.impact_ranges("REQ-ONE", "ART-54", 56, 56, source_only=True)
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["artifact"], "ART-54")
        self.assertEqual(selected[0]["snapshot"]["span"]["startLine"], 56)
        self.assertEqual(index.impact_ranges("REQ-ONE", "ART-00", 56, 56, source_only=True), [])
        locations = index.source_locations("REQ-ONE", "ART-00")
        self.assertEqual(locations["total"], 1)
        self.assertEqual([a["id"] for a in locations["items"]], ["ANC-0"])
        with self.assertRaises(ValueError):
            index.source_files("REQ-ONE", -1)

    def test_large_window_defers_anchors_and_serves_only_requested_ranges(self):
        anchors = [dict(id=f"ANC-{i}", kind="Anchor", valid=True, artifact="ART-SPEC",
                        snapshot=dict(span=dict(startLine=i+1, startColumn=2,
                                                endLine=i+1, endColumn=4)))
                   for i in range(5001)]
        req = dict(id="REQ-ONE", kind="Requirement", title="One",
                   sourceAnchors=[a["id"] for a in anchors])
        index = BrowseIndex([req, *anchors])
        rows = index.window("REQ-ONE")["records"]
        item = next(r for r in rows if r["id"] == "REQ-ONE")
        self.assertEqual(item["deferredSourceCount"], 5001)
        self.assertEqual(item["sourceAnchors"], [])
        self.assertFalse(any(r["kind"] == "Anchor" for r in rows))
        page = index.trace_dock_sources("REQ-ONE", 5000)
        self.assertEqual(page["total"], 5001)
        self.assertEqual(page["items"][0]["id"], "ANC-5000")
        locations = index.source_locations("REQ-ONE", "ART-SPEC", 4000)
        self.assertEqual(locations["total"], 5001)
        self.assertEqual(locations["items"][0]["id"], "ANC-4000")
        self.assertEqual(len(locations["items"]), 50)
        self.assertEqual(index.source_locations("REQ-ONE", "ART-OTHER")["total"], 0)
        data = index.impact_ranges("REQ-ONE", "ART-SPEC", 4000, 4001,
                                   source_only=True, binary=True)
        self.assertEqual(struct.unpack("<8d", data), (4000, 2, 4000, 4, 4001, 2, 4001, 4))
        self.assertEqual(index.impact_ranges("REQ-ONE", "ART-OTHER", 1, 2,
                                             source_only=True, binary=True), b"")
