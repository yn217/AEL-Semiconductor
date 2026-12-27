import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from browse import (BrowseIndex, SUBTREE_WINDOW_LIMIT, IMPLEMENTATION_WINDOW_LIMIT,
                    IMPLEMENTATION_REF_WINDOW_LIMIT)
import browse


class CompactImpactTest(unittest.TestCase):
    def test_target_pagination_does_not_build_range_groups(self):
        index = BrowseIndex([dict(id="REQ-ROOT", kind="Requirement", title="Root", sourceAnchors=[])])
        with patch.object(index, "prepare_ranges", side_effect=AssertionError("unexpected full scan")):
            page = index.impact_page("REQ-ROOT", start=100, include_ranges=False)
            summary = index.impact_page("REQ-ROOT")
        self.assertEqual(page, dict(targets=[], targetCount=0, offset=100))
        self.assertEqual(summary["activeCount"], 0)
        self.assertNotIn("rangeAnchors", index.implementation("REQ-ROOT"))

    def test_impact_overview_covers_whole_file_and_respects_review_state(self):
        rows = [dict(id="REQ", kind="Requirement", title="Root", sourceAnchors=[])]
        for aid, start, end, column, state in [("A", 2, 5, 1, "approved"),
                                               ("B", 900, 900, 4, "proposed")]:
            rows.append(dict(id=aid, kind="Anchor", valid=True, artifact="RTL",
                             snapshot=dict(span=dict(startLine=start, startColumn=1,
                                                     endLine=end, endColumn=column))))
            rows.append(dict(id="TR-" + aid, kind="Trace", relation="implemented_by", reviewState=state,
                             **{"from": {"id": "REQ"}, "to": {"id": "RTL"}}, anchors=[dict(anchorId=aid)]))
        index = BrowseIndex(rows)
        all_ranges = index.impact_overview("REQ", "RTL", 1000)
        approved = index.impact_overview("REQ", "RTL", 1000, approved_only=True)
        proposed = index.impact_overview("REQ", "RTL", 1000, proposed_only=True)
        self.assertEqual(len(all_ranges), 512)
        self.assertTrue(all_ranges[0])
        self.assertTrue(all_ranges[460])
        self.assertFalse(approved[460])
        self.assertFalse(proposed[0])
        self.assertTrue(proposed[460])
        self.assertIs(all_ranges, index.impact_overview("REQ", "RTL", 1000))
        with self.assertRaises(ValueError):
            index.impact_overview("REQ", "RTL", 1000, approved_only=True, proposed_only=True)

    def test_long_line_keeps_only_next_offscreen_start(self):
        rows = [dict(id="REQ", kind="Requirement", title="Root", sourceAnchors=[])]
        spans = [(1, 1, 2, 4), (1, 1, 5000, 5005), (1, 1, 9000, 9005),
                 (2, 2, 6000, 6004)]
        for i, (first, last, col, end) in enumerate(spans):
            aid = f"ANC-{i}"
            rows.append(dict(id=aid, kind="Anchor", artifact="RTL", valid=True,
                             snapshot=dict(span=dict(startLine=first, endLine=last,
                                                     startColumn=col, endColumn=end))))
            rows.append(dict(id=f"TR-{i}", kind="Trace", relation="implemented_by", reviewState="approved",
                             **{"from": {"id": "REQ"}, "to": {"id": "RTL"}},
                             anchors=[dict(anchorId=aid, role="implementation")]))
        index = BrowseIndex(rows)
        result = index.impact_ranges("REQ", "RTL", 1, 2, columns=4096, include_next=True)
        self.assertEqual([(r["snapshot"]["span"]["startLine"], r["snapshot"]["span"]["startColumn"])
                          for r in result], [(1, 2), (1, 5000), (2, 6000)])
        self.assertEqual(len(index.impact_ranges("REQ", "RTL", 1, 2, columns=4096)), 1)
        # Empty source rows must not each trigger a range-index search.
        with patch.object(browse, "bisect_right", wraps=browse.bisect_right) as seek:
            index.impact_ranges("REQ", "RTL", 1, 192, columns=4096, include_next=True)
        self.assertLessEqual(seek.call_count, 4)

    def test_impact_uses_relation_index_with_large_verification_fanout(self):
        rows = [dict(id="REQ", kind="Requirement", title="Root", sourceAnchors=[]),
                dict(id="ANC", kind="Anchor", valid=True, artifact="RTL",
                     snapshot=dict(span=dict(startLine=1, endLine=1, startColumn=1, endColumn=2))),
                dict(id="TR", kind="Trace", relation="implemented_by", reviewState="approved",
                     **{"from": {"id": "REQ"}, "to": {"id": "RTL"}}, anchors=[dict(anchorId="ANC")])]
        rows.extend(dict(id=f"V-{i}", kind="Trace", relation="verified_by", reviewState="approved",
                         **{"from": {"id": "REQ"}, "to": {"id": "PAT"}}, anchors=[])
                    for i in range(10000))
        index = BrowseIndex(rows)
        class NoScan(list):
            def __iter__(self):
                raise AssertionError("unrelated links scanned")
        index.links["REQ"] = NoScan(index.links["REQ"])
        self.assertEqual(index.implementation("REQ")["direct"], 1)
        self.assertEqual(list(index._iter_reason_refs("REQ", "ANC"))[0][0], "TR")

    def test_single_trace_with_many_ranges_uses_aggregate(self):
        count = IMPLEMENTATION_REF_WINDOW_LIMIT + 1
        rows = [dict(id="REQ", kind="Requirement", title="Root", sourceAnchors=[]),
                dict(id="ART", kind="Artifact", artifactKind="rtl", path="rtl.sv")]
        rows.extend(dict(id=f"ANC-{i}", kind="Anchor", artifact="ART", valid=True,
                         snapshot=dict(span=dict(startLine=i+1, endLine=i+1, startColumn=1, endColumn=2)))
                    for i in range(count))
        rows.append(dict(id="TR", kind="Trace", relation="implemented_by", reviewState="approved",
                         **{"from": {"id": "REQ"}, "to": {"id": "ART"}},
                         anchors=[dict(anchorId=f"ANC-{i}", order=i) for i in range(count)]))
        index = BrowseIndex(rows)
        window = index.window("REQ")
        self.assertFalse(any(row["id"] == "TR" for row in window["records"]))
        self.assertEqual(window["impact"]["value"]["activeCount"], count)
        self.assertEqual(index.trace_preview_page("TR", count-1)["ids"][-1], f"ANC-{count-1}")

    def test_concurrent_impact_build_is_shared_and_failure_can_retry(self):
        index = BrowseIndex([dict(id="REQ-ROOT", kind="Requirement", title="Root", sourceAnchors=[])])
        started, release = Event(), Event()
        build = index._build_implementation

        def blocked(rid):
            started.set()
            if not release.wait(5):
                raise TimeoutError()
            return build(rid)

        with patch.object(index, "_build_implementation", side_effect=blocked) as mocked:
            with ThreadPoolExecutor(max_workers=4) as pool:
                jobs = [pool.submit(index.impact_page, "REQ-ROOT") for _ in range(4)]
                self.assertTrue(started.wait(5))
                release.set()
                self.assertTrue(all(job.result()["direct"] == 0 for job in jobs))
            self.assertEqual(mocked.call_count, 1)
        index.impact_cache.clear()
        with patch.object(index, "_build_implementation", side_effect=ValueError("failed")):
            with self.assertRaises(ValueError):
                index.implementation("REQ-ROOT")
        self.assertEqual(index.impact_page("REQ-ROOT")["direct"], 0)

    def test_single_requirement_fanout_uses_aggregate(self):
        rows = [
            dict(id="REQ-ROOT", kind="Requirement", title="Root", sourceAnchors=[]),
            dict(id="ANC-ONE", kind="Anchor", artifact="ART-ONE", valid=True,
                 snapshot=dict(span=dict(startLine=1, endLine=1, startColumn=1, endColumn=3))),
        ]
        for i in range(IMPLEMENTATION_WINDOW_LIMIT + 100):
            rows.append(dict(id=f"TR-{i}", kind="Trace", **{"from": {"id": "REQ-ROOT"},
                "to": {"id": "ART-ONE"}}, relation="implemented_by", reviewState="approved",
                anchors=[dict(anchorId="ANC-ONE", role="implementation")]))
        window = BrowseIndex(rows).window("REQ-ROOT")
        self.assertEqual(window["loaded"], ["REQ-ROOT"])
        self.assertFalse(any(row["kind"] == "Trace" for row in window["records"]))
        impact = window["impact"]["value"]
        self.assertEqual(impact["direct"], IMPLEMENTATION_WINDOW_LIMIT + 100)
        self.assertEqual(impact["targets"][0]["count"], IMPLEMENTATION_WINDOW_LIMIT + 100)
        self.assertEqual(impact["activeCount"], 1)

    def test_paint_ranges_are_windowed_and_merged(self):
        rows = [dict(id="REQ-ROOT", kind="Requirement", title="Root", sourceAnchors=[])]
        spans = [(1, 3, 1, 5), (2, 4, 1, 8), (300, 300, 2, 4), (300, 300, 8, 10)]
        for i, (start, end, col, end_col) in enumerate(spans):
            aid = f"ANC-{i}"
            rows.append(dict(id=aid, kind="Anchor", valid=True, artifact="ART-ONE",
                             snapshot=dict(span=dict(startLine=start, endLine=end,
                                                     startColumn=col, endColumn=end_col))))
            rows.append(dict(id=f"TR-{i}", kind="Trace", **{"from": {"id": "REQ-ROOT"},
                "to": {"id": "ART-ONE"}}, relation="implemented_by", reviewState="approved",
                anchors=[dict(anchorId=aid, role="implementation")]))
        index = BrowseIndex(rows)
        with patch.object(index, "_group_range_anchors", side_effect=AssertionError("unexpected full scan")):
            page = index.impact_page("REQ-ROOT")
            self.assertEqual(index.impact_page("REQ-ROOT", start=2, include_ranges=False)["targetCount"], 4)
        self.assertEqual(page["activeCount"], 4)
        self.assertEqual(len(page["active"]), 1)
        self.assertEqual(len(index.impact_ranges("REQ-ROOT", "ART-ONE", 3, 5)), 1)
        self.assertEqual(len(index.impact_ranges("REQ-ROOT", "ART-ONE", 192, 310)), 2)
        self.assertEqual(index.impact_ranges("REQ-ROOT", "ART-OTHER", 1, 10), [])
        self.assertEqual(len(index.impact_ranges("REQ-ROOT", "ART-ONE", 300, 300, columns=5)), 1)
        from browse import pack_display_spans_binary
        for first, last, options in ((3, 5, {}), (192, 310, {}), (300, 300, {"columns": 5}),
                                     (300, 300, {"column_first": 5, "column_last": 10})):
            full = index.impact_ranges("REQ-ROOT", "ART-ONE", first, last, **options)
            packed = index.impact_ranges("REQ-ROOT", "ART-ONE", first, last, binary=True, **options)
            self.assertEqual(packed, pack_display_spans_binary(full))
        self.assertEqual(index.impact_ranges("REQ-ROOT", "ART-OTHER", 1, 10, binary=True), b"")
        with self.assertRaises(ValueError):
            index.impact_ranges("REQ-ROOT", "ART-ONE", 1, 193)

    def test_large_tree_aggregates_without_hydrating_descendant_traces(self):
        rows = [
            dict(id="REQ-ROOT", kind="Requirement", title="Root", sourceAnchors=[]),
            dict(id="CMP-ONE", kind="Component", title="Component"),
            dict(id="ANC-ONE", kind="Anchor", artifact="ART-ONE", valid=True,
                 snapshot=dict(span=dict(startLine=1, endLine=2, startColumn=1, endColumn=2))),
        ]
        def trace(key, owner, relation, target, anchors, state="approved"):
            return dict(id=key, kind="Trace", **{"from": {"id": owner}, "to": {"id": target}},
                        relation=relation, anchors=anchors, reviewState=state)
        rows.append(trace("TR-ALLOC", "REQ-ROOT", "allocated_to", "CMP-ONE", []))
        for i in range(SUBTREE_WINDOW_LIMIT + 10):
            rid = f"REQ-{i:04}"
            rows.append(dict(id=rid, kind="Requirement", title=rid, parent="REQ-ROOT", sourceAnchors=[]))
            rows.append(trace(f"TR-{i}", rid, "implemented_by", "ART-ONE", [{"anchorId": "ANC-ONE"}]))
        rows.append(trace("TR-REJECT", "REQ-ROOT", "implemented_by", "ART-ONE",
                          [{"anchorId": "ANC-ONE"}], "rejected"))
        index = BrowseIndex(rows)
        window = index.window("REQ-ROOT")
        self.assertEqual(window["loaded"], ["REQ-ROOT"])
        self.assertFalse(any(row["id"].startswith("TR-0") for row in window["records"]))
        impact = window["impact"]["value"]
        self.assertEqual(impact["direct"], 0)
        self.assertEqual(impact["indirect"], SUBTREE_WINDOW_LIMIT + 10)
        self.assertEqual(impact["targets"][0]["count"], SUBTREE_WINDOW_LIMIT + 10)
        self.assertEqual(len(impact["targets"][0]["refs"]), 20)
        self.assertEqual(impact["components"][0]["direct"], 1)
        self.assertEqual(impact["activeCount"], 1)
        self.assertEqual(len(impact["active"]), 1)
        self.assertIs(index.implementation("REQ-ROOT"), index.implementation("REQ-ROOT"))

    def test_inherited_allocation_for_leaf_in_large_tree_window(self):
        rows = [dict(id="REQ-ROOT", kind="Requirement", title="Root", sourceAnchors=[]),
                dict(id="CMP-ONE", kind="Component", title="Component"),
                dict(id="TR-ALLOC", kind="Trace", **{"from": {"id": "REQ-ROOT"},
                     "to": {"id": "CMP-ONE"}}, relation="allocated_to", anchors=[], reviewState="approved")]
        for i in range(SUBTREE_WINDOW_LIMIT + 1):
            rows.append(dict(id=f"REQ-{i:04}", kind="Requirement", title="Leaf",
                             parent="REQ-ROOT", sourceAnchors=[]))
        impact = BrowseIndex(rows).window("REQ-ROOT")["impact"]["value"]
        self.assertEqual(impact["components"][0]["inherited"], 0)
        leaf = BrowseIndex(rows).implementation("REQ-0000")
        self.assertEqual(leaf["components"][0]["inheritedFrom"], ["REQ-ROOT"])
