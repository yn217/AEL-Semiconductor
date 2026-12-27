from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import elaboration
from sael.core.elaboration_impact_comparison_candidate import compare_full_impact


class ImpactComparisonTest(unittest.TestCase):
    def setUp(self):
        self.data = dict(tops=["top"], defines={"A": "1"}, parameters={"W": 8}, includeDirs=[],
                         sources=[dict(id="F1", path="a.sv", text="module top; endmodule"),
                                  dict(id="F2", path="b.sv", text="module leaf; endmodule")],
                         includes=[], includeEdges={})
        self.items = [dict(path="top", parent=None, module="top", artifactId="F1"),
                      dict(path="top.u", parent="top", module="leaf", artifactId="F2")]
        self.stored = dict(configDigest=elaboration.config_digest(self.data),
                           configParts=elaboration.config_parts(self.data),
                           fileDigests=elaboration.file_digests(self.data), includeEdges={}, items=self.items)

    def test_full_comparison_detects_missed_semantics(self):
        data = deepcopy(self.data)
        data["sources"][1]["text"] = "module leaf; wire x; endmodule"
        before = {"top": "t1", "top.u": "u1"}
        after = {"top": "t1", "top.u": "u2"}
        result = compare_full_impact(self.stored, data, before, after, full_results_complete=True)
        self.assertEqual(result["comparison"], "matched")
        after["top"] = "t2"
        result = compare_full_impact(self.stored, data, before, after, full_results_complete=True)
        self.assertEqual((result["comparison"], result["missedPaths"]), ("mismatch", ["top"]))
        self.assertFalse(result["incrementalEnabled"])

    def test_incomplete_and_line_move_do_not_transfer_approval(self):
        data = deepcopy(self.data)
        data["sources"][1]["text"] = "\nmodule leaf; endmodule"
        result = compare_full_impact(self.stored, data, {"top.u": "same"}, {"top.u": "same"},
                                     current_items=[dict(self.items[1], path="top.v")])
        self.assertEqual(result["comparison"], "unknown")
        self.assertFalse(result["approvalTransferred"])
        self.assertFalse(result["impact"]["reresolution"][0]["autoReplaced"])

    def test_profile_changes_invalidate_all(self):
        for change in (lambda d: d["defines"].update(B="2"),
                       lambda d: d["parameters"].update(W=16),
                       lambda d: d["sources"].reverse()):
            data = deepcopy(self.data)
            change(data)
            result = compare_full_impact(self.stored, data, {"top": "a"}, {"top": "b"},
                                         full_results_complete=True)
            self.assertEqual(result["impact"]["scope"], "all")
            self.assertEqual(result["comparison"], "matched")


if __name__ == "__main__":
    unittest.main()
