import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex, PATTERN_PAGE, PATTERN_WINDOW_LIMIT


class PatternPageTest(unittest.TestCase):
    def test_verification_ranges_include_anchors_beyond_first_page(self):
        rows = [dict(id="REQ-ONE", kind="Requirement", title="One", sourceAnchors=[])]
        for i in range(PATTERN_WINDOW_LIMIT + 5):
            pid, aid = f"VP-{i:04}", f"ANC-{i:04}"
            rows.extend([
                dict(id=pid, kind="VerificationPattern", title=str(i), profiles=[],
                     lifecycle="draft", requirements=["REQ-ONE"]),
                dict(id=aid, kind="Anchor", valid=True, artifact="ART-SVA",
                     snapshot=dict(span=dict(startLine=i + 1, endLine=i + 1,
                                             startColumn=1, endColumn=3))),
                dict(id=f"TR-{i:04}", kind="Trace", **{"from": {"id": pid}, "to": {"id": "ART-SVA"}},
                     relation="observed_by", reviewState="approved", anchors=[dict(anchorId=aid)]),
            ])
        index = BrowseIndex(rows)
        self.assertEqual(index.verification_page("REQ-ONE")["activeCount"], PATTERN_WINDOW_LIMIT + 5)
        last = PATTERN_WINDOW_LIMIT + 5
        ranges = index.impact_ranges("REQ-ONE", "ART-SVA", last, last, verification=True)
        self.assertEqual([a["id"] for a in ranges], [f"ANC-{last - 1:04}"])

    def test_direct_and_linked_patterns_are_paged_and_resolvable(self):
        rows = [dict(id="REQ-ONE", kind="Requirement", title="One", sourceAnchors=[])]
        for i in range(PATTERN_WINDOW_LIMIT + 10):
            rows.append(dict(id=f"VP-{i:04}", kind="VerificationPattern", title=str(i),
                             profiles=[], lifecycle="draft", requirements=["REQ-ONE"]))
        rows.append(dict(id="VP-Z", kind="VerificationPattern", title="Linked",
                         profiles=[], lifecycle="draft", requirements=[]))
        rows.append(dict(id="TR-LINK", kind="Trace", **{"from": {"id": "REQ-ONE"},
            "to": {"id": "VP-Z"}}, relation="verified_by", reviewState="approved", anchors=[]))
        index = BrowseIndex(rows)
        window = index.window("REQ-ONE")
        self.assertEqual(len(window["patternPage"]["ids"]), PATTERN_PAGE)
        self.assertFalse(any(row["id"] == "VP-Z" for row in window["records"]))
        page = index.pattern_page("REQ-ONE", pattern="VP-Z")
        self.assertIn("VP-Z", page["ids"])
        self.assertEqual(page["total"], PATTERN_WINDOW_LIMIT + 11)
        self.assertEqual(page["offset"] % PATTERN_PAGE, 0)
        with self.assertRaises(KeyError):
            index.pattern_page("REQ-ONE", pattern="VP-MISSING")
