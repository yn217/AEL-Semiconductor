from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex, TRACE_WIRE_LIMIT, TRACE_WINDOW_REF_BUDGET, PATTERN_OWNER_LIMIT


class PatternFieldPagesTest(unittest.TestCase):
    def test_medium_patterns_share_the_window_wire_budget(self):
        rows = [dict(id="REQ", kind="Requirement", sourceAnchors=[]),
                dict(id="ART", kind="Artifact", artifactKind="sva", path="checks.sv"),
                dict(id="ANC", kind="Anchor", artifact="ART", valid=True,
                     snapshot=dict(span=dict(startLine=1, endLine=1, startColumn=1, endColumn=2)))]
        size = TRACE_WINDOW_REF_BUDGET // 5 + 1
        for i in range(5):
            pid = f"VP-{i}"
            rows.append(dict(id=pid, kind="VerificationPattern", title=pid, profiles=[],
                             lifecycle="active", requirements=["REQ"]))
            rows.append(dict(id=f"TR-{i}", kind="Trace", relation="observed_by", reviewState="proposed",
                             **{"from": {"id": pid, "fieldId": "CP"}, "to": {"id": "ART"}},
                             anchors=[dict(anchorId="ANC", order=j) for j in range(size)]))
        index = BrowseIndex(rows)
        self.assertIsNone(index.deferred_pattern("VP-0"))
        window = index.window("REQ")
        self.assertEqual(set(window["deferredPatterns"]), {f"VP-{i}" for i in range(5)})
        self.assertFalse(any(row["kind"] == "Trace" for row in window["records"]))
        self.assertEqual(len(index.pattern_field_page("VP-0", "observed", "CP", 20)["items"]), 20)
        page = index.pattern_page("REQ")
        self.assertEqual(set(page["deferredPatterns"]), {f"VP-{i}" for i in range(5)})

    def test_shared_pattern_owners_are_paged(self):
        count = PATTERN_OWNER_LIMIT + 1
        rows = [dict(id="PAT", kind="VerificationPattern", title="Shared", profiles=[],
                     lifecycle="active", requirements=["REQ-EXTRA"]),
                dict(id="REQ-EXTRA", kind="Requirement", sourceAnchors=[])]
        for i in range(count):
            rid = f"REQ-{i:05}"
            rows.append(dict(id=rid, kind="Requirement", sourceAnchors=[]))
            rows.append(dict(id=f"TR-{i}", kind="Trace", relation="verified_by", reviewState="proposed",
                             **{"from": {"id": rid}, "to": {"id": "PAT"}}, anchors=[]))
        index = BrowseIndex(rows)
        window = index.window("REQ-00000")
        self.assertNotIn("PAT", window["incoming"])
        self.assertEqual(window["deferredPatternOwners"]["PAT"], count+1)
        first = index.pattern_owner_page("PAT")
        last = index.pattern_owner_page("PAT", count // 20 * 20)
        self.assertEqual(first["total"], count+1)
        self.assertEqual(first["items"][0], "REQ-00000")
        self.assertEqual(last["items"][-1], "REQ-EXTRA")
        self.assertEqual(index.pattern_page("REQ-00000")["deferredPatternOwners"]["PAT"], count+1)

    def test_many_verified_traces_are_paged_for_review(self):
        rows = [dict(id="REQ", kind="Requirement", sourceAnchors=[]),
                dict(id="PAT", kind="VerificationPattern", title="Pattern", profiles=[],
                     lifecycle="active", requirements=["REQ"])]
        rows.extend(dict(id=f"TR-{i}", kind="Trace", relation="verified_by", reviewState="proposed",
                         **{"from": {"id": "REQ"}, "to": {"id": "PAT"}}, anchors=[]) for i in range(125))
        index = BrowseIndex(rows)
        window = index.window("REQ")
        self.assertEqual(window["deferredVerified"]["REQ"], 125)
        self.assertEqual(list(window["patternPage"]["ids"]), ["PAT"])
        self.assertFalse(any(row["kind"] == "Trace" for row in window["records"]))
        self.assertEqual(index.verified_trace_page("REQ", 120)["items"][-1]["id"], "TR-124")
        self.assertEqual(index.verified_trace_page("REQ", 20)["items"][0]["id"], "TR-20")
        with self.assertRaises(KeyError):
            index.verified_trace_page("MISSING")
        self.assertEqual(index.verified_trace_page("PAT")["total"], 0)
        with self.assertRaises(KeyError):
            index.verified_trace_page("TR-0")

    def test_many_medium_verified_edges_share_window_budget(self):
        rows = [dict(id="REQ", kind="Requirement", sourceAnchors=[]),
                dict(id="PAT", kind="VerificationPattern", title="Pattern", profiles=[],
                     lifecycle="active", requirements=["REQ"])]
        refs = [dict(anchorId=f"ANC-{i}", order=i) for i in range(TRACE_WIRE_LIMIT)]
        for i in range(TRACE_WINDOW_REF_BUDGET // len(refs) + 1):
            rows.append(dict(id=f"TR-{i}", kind="Trace", relation="verified_by", reviewState="approved",
                             **{"from": {"id": "REQ"}, "to": {"id": "PAT"}}, anchors=refs))
        window = BrowseIndex(rows).window("REQ")
        traces = [row for row in window["records"] if row["kind"] == "Trace"]
        self.assertTrue(all(not row["anchors"] and row["deferredAnchorCount"] == len(refs) for row in traces))
        self.assertEqual(len(traces), len(rows)-2)

    def test_large_verified_by_edge_remains_navigable_without_inline_ranges(self):
        count = TRACE_WIRE_LIMIT + 1
        rows = [dict(id="REQ", kind="Requirement", sourceAnchors=[]),
                dict(id="PAT", kind="VerificationPattern", title="Pattern", profiles=[],
                     lifecycle="active", requirements=["REQ"])]
        rows.extend(dict(id=f"ANC-{i}", kind="Anchor", artifact="ART", valid=True,
                         snapshot=dict(span=dict(startLine=i+1, endLine=i+1, startColumn=1, endColumn=2)))
                    for i in range(count))
        rows.append(dict(id="TR", kind="Trace", relation="verified_by", reviewState="approved",
                         **{"from": {"id": "REQ"}, "to": {"id": "PAT"}},
                         anchors=[dict(anchorId=f"ANC-{i}", order=i) for i in range(count)]))
        index = BrowseIndex(rows)
        window = index.window("REQ")
        trace = next(row for row in window["records"] if row["id"] == "TR")
        self.assertEqual(trace["anchors"], [])
        self.assertEqual(trace["deferredAnchorCount"], count)
        self.assertFalse(any(row["kind"] == "Anchor" for row in window["records"]))
        self.assertEqual(index.trace_preview_page("TR", count-1)["ids"], [f"ANC-{count-1}"])
        self.assertEqual(index.reverse_many(["ANC-0"])["total"], 1)

    def test_trace_preview_pages_source_and_ordered_ranges(self):
        rows = [dict(id="REQ", kind="Requirement", sourceAnchors=["SRC-1", "SRC-2"]),
                dict(id="TR", kind="Trace", relation="implemented_by", reviewState="proposed",
                     **{"from": {"id": "REQ"}, "to": {"id": "RTL"}},
                     anchors=[dict(anchorId=f"ANC-{i}", order=i) for i in reversed(range(45))])]
        index = BrowseIndex(rows)
        first = index.trace_preview_page("TR")
        middle = index.trace_preview_page("TR", 20)
        last = index.trace_preview_page("TR", 40)
        self.assertEqual(first["total"], 47)
        self.assertEqual(first["ids"][:3], ["SRC-1", "SRC-2", "ANC-0"])
        self.assertEqual(middle["ids"][0], "ANC-18")
        self.assertEqual(last["ids"][-1], "ANC-44")
        self.assertEqual(index.trace_preview_page("TR", 100)["ids"], [])
        with self.assertRaises(ValueError):
            index.trace_preview_page("TR", -1)

    def test_large_pattern_is_deferred_and_all_links_are_pageable(self):
        rows = [
            dict(id="REQ", kind="Requirement", sourceAnchors=[]),
            dict(id="PAT", kind="VerificationPattern", title="Pattern", profiles=[],
                 lifecycle="active", requirements=["REQ"]),
            dict(id="RTL", kind="Artifact", artifactKind="sva", path="check.sv"),
        ]
        for i in range(1100):
            rows.append(dict(id=f"ANC-{i}", kind="Anchor", artifact="RTL", valid=True,
                snapshot=dict(span=dict(startLine=i+1, endLine=i+1, startColumn=1, endColumn=2))))
        rows.append(dict(id="TRACE", kind="Trace", relation="observed_by", reviewState="approved",
            **{"from": {"id": "PAT", "fieldId": "CP-1"}, "to": {"id": "RTL"}},
            anchors=[dict(anchorId=f"ANC-{i}") for i in range(1100)]))
        index = BrowseIndex(rows)
        window = index.window("REQ")
        self.assertEqual(window["deferredPatterns"]["PAT"][0]["total"], 1100)
        self.assertNotIn("TRACE", {r["id"] for r in window["records"]})
        page = index.pattern_page("REQ")
        self.assertIn("PAT", page["deferredPatterns"])
        first = index.pattern_field_page("PAT", "observed", "CP-1")
        last = index.pattern_field_page("PAT", "observed", "CP-1", 1080)
        self.assertEqual(first["items"][0]["anchor"]["id"], "ANC-0")
        self.assertEqual(last["items"][-1]["anchor"]["id"], "ANC-1099")
        self.assertTrue(last["items"][-1]["approved"])
        self.assertEqual(last["items"][-1]["traceId"], "TRACE")
        self.assertEqual(index.verified_trace_page("PAT")["items"][0]["id"], "TRACE")
        with self.assertRaises(KeyError):
            index.pattern_field_page("MISSING", "observed", "CP-1")
