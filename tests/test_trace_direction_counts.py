import sys
import unittest
from collections import OrderedDict
from pathlib import Path
from threading import Lock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex


class TraceDirectionCountsTest(unittest.TestCase):
    def test_counts_and_nearest_targets_are_scoped_and_reused(self):
        def anchor(name, artifact, line):
            return dict(id=name, artifact=artifact, valid=True, snapshot=dict(span=dict(
                startLine=line, startColumn=1, endLine=line, endColumn=4)))

        index = BrowseIndex.__new__(BrowseIndex)
        index.records = {"REQ": dict(kind="Requirement", sourceAnchors=["S", "S-2", "S-3", "S-4", "S-4"])}
        index.anchors = {"S": anchor("S", "SPEC", 1), "S-2": anchor("S-2", "SPEC", 2),
                         "S-3": anchor("S-3", "SPEC", 3), "S-4": anchor("S-4", "SPEC", 4)}
        index.impact_links = {"REQ": []}
        for n in range(1, 7):
            name = f"D-{n}"
            index.anchors[name] = anchor(name, "RTL", n)
            index.impact_links["REQ"].append(dict(id=f"T-{n}", relation="implemented_by",
                reviewState="approved", anchors=[dict(anchorId=name)]))
        index.impact_links["REQ"].append(dict(id="T-P", relation="implemented_by", reviewState="proposed",
            anchors=[dict(anchorId="D-6")]))
        index.impact_links["REQ"].append(dict(id="T-S", relation="implemented_by", reviewState="stale",
            anchors=[dict(anchorId="D-1")]))
        index.anchors["INVALID"] = dict(anchor("INVALID", "RTL", 1), valid=False)
        index.impact_links["REQ"].append(dict(id="T-X", relation="implemented_by", reviewState="stale",
            anchors=[dict(anchorId="INVALID")]))
        index.trace_edge_cache = OrderedDict()
        index.impact_builds, index.impact_lock = {}, Lock()
        result = index.trace_edge_window("REQ", "RTL", 3, 4, "approved", "SPEC", 2, 3, grouped=True)
        directions = result["offscreen"]
        self.assertEqual((directions["above"], directions["below"]), (2, 2))
        self.assertEqual(directions["aboveTarget"]["span"]["startLine"], 2)
        self.assertEqual(directions["belowTarget"]["span"]["startLine"], 5)
        self.assertEqual(directions["state"], "approved")
        self.assertEqual((directions["source"]["above"], directions["source"]["below"]), (1, 1))
        self.assertEqual(directions["source"]["aboveTarget"]["span"]["startLine"], 1)
        self.assertEqual(directions["source"]["belowTarget"]["span"]["startLine"], 4)
        first = index._cached_impact(("trace-edges", "REQ"), dict)["edgeDirectionIndexes"]
        again = index.trace_edge_window("REQ", "RTL", 1, 6, "approved", "SPEC", 1, 1, grouped=True)
        self.assertEqual((again["offscreen"]["above"], again["offscreen"]["below"]), (0, 0))
        self.assertEqual(len(first), 3)
        self.assertEqual(directions["states"]["proposed"]["below"], 1)
        self.assertEqual(directions["states"]["stale"]["above"], 1)
        self.assertEqual(directions["states"]["stale"]["aboveTarget"]["span"]["startLine"], 1)
        unrelated = index.trace_edge_window("REQ", "RTL", 3, 4, "approved", "OTHER", 1, 1, grouped=True)
        self.assertEqual((unrelated["offscreen"]["above"], unrelated["offscreen"]["below"]), (0, 0))


if __name__ == '__main__':
    unittest.main()
