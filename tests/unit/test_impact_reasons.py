from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from browse import BrowseIndex


class ImpactReasonsTest(unittest.TestCase):
    def test_large_reason_pages_resume_and_rewind(self):
        index = BrowseIndex([])
        visited = []
        def refs(rid, anchor):
            for i in range(1000):
                visited.append(i)
                yield (rid, anchor, i)
        with patch.object(index, "_iter_reason_refs", side_effect=refs) as scan:
            first = index._large_reason_page("ROOT", "ANCHOR", 0)
            second = index._large_reason_page("ROOT", "ANCHOR", 20)
            self.assertEqual([r[2] for r in first + second], list(range(40)))
            self.assertEqual(len(visited), 40)
            third = index._large_reason_page("ROOT", "ANCHOR", 100)
            self.assertEqual([r[2] for r in third], list(range(100, 120)))
            self.assertEqual(len(visited), 120)
            back = index._large_reason_page("ROOT", "ANCHOR", 5)
            self.assertEqual([r[2] for r in back], list(range(5, 25)))
            self.assertEqual(scan.call_count, 2)

    def test_all_reasons_are_paged_in_impact_order(self):
        rows = [dict(id="ROOT", kind="Requirement", sourceAnchors=[]),
                dict(id="CHILD", kind="Requirement", parent="ROOT", sourceAnchors=[]),
                dict(id="ANCHOR", kind="Anchor", valid=True, artifact="RTL",
                     snapshot=dict(span=dict(startLine=1, endLine=1, startColumn=1, endColumn=2)))]
        for i in range(47):
            rows.append(dict(id=f"TRACE-{i}", kind="Trace", relation="implemented_by",
                             reviewState="approved", rationale=f"Reason {i}",
                             **{"from": {"id": "ROOT" if i < 23 else "CHILD"}, "to": {"id": "RTL"}},
                             anchors=[dict(anchorId="ANCHOR", role="implementation")]))
        index = BrowseIndex(rows)
        impact = index.implementation("ROOT")
        class NoScan(list):
            def __iter__(self):
                raise AssertionError("anchor membership scanned the target list")
        impact["targets"] = NoScan(impact["targets"])
        self.assertTrue(index.impact_has_anchor("ROOT", "ANCHOR"))
        self.assertFalse(index.impact_has_anchor("ROOT", "MISSING"))
        with patch.object(index, "_iter_reason_refs", wraps=index._iter_reason_refs) as scan:
            pages = [index.impact_reason_page("ROOT", "ANCHOR", start) for start in (0, 20, 40)]
            self.assertEqual(scan.call_count, 1)
        self.assertEqual([p["total"] for p in pages], [47, 47, 47])
        self.assertEqual([len(p["items"]) for p in pages], [20, 20, 7])
        self.assertEqual([r["t"]["id"] for p in pages for r in p["items"]],
                         [f"TRACE-{i}" for i in range(47)])
        self.assertEqual(index.impact_reason_page("ROOT", "ANCHOR", 1)["items"][0]["t"]["rationale"], "Reason 1")
        with patch("browse.REASON_INDEX_LIMIT", 30):
            large = BrowseIndex(rows)
            pages = [large.impact_reason_page("ROOT", "ANCHOR", start) for start in (0, 20, 40)]
            self.assertEqual([r["t"]["id"] for p in pages for r in p["items"]],
                             [f"TRACE-{i}" for i in range(47)])
        self.assertEqual(index.impact_reason_page("ROOT", "ANCHOR", 100)["items"], [])
        with self.assertRaises(KeyError):
            index.impact_reason_page("ROOT", "MISSING")


if __name__ == "__main__":
    unittest.main()
