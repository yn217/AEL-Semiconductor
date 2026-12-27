import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".."))
import integer_partitions as ip


def base(**overrides):
    args = dict(axis="occupancy", lower="0", upper="8", comparisons=[], boundaries=[], context={})
    return dict(args, **overrides)


class PartitionExplorationCases(unittest.TestCase):
    def test_pe01_hole_is_diagnosed(self):
        parts = [dict(lower="0", upper="2"), dict(lower="4", upper="8")]
        self.assertEqual(ip.diagnose("0", "8", parts), [dict(kind="gap", lower="3", upper="3")])

    def test_pe02_duplicate_is_diagnosed(self):
        parts = [dict(lower="0", upper="4"), dict(lower="3", upper="8")]
        self.assertEqual(ip.diagnose("0", "8", parts), [dict(kind="overlap", lower="3", upper="4")])

    def test_pe03_empty_partition_blocks_completion(self):
        findings = ip.diagnose("0", "8", [dict(lower="5", upper="4"), dict(lower="0", upper="8")])
        self.assertEqual(findings, [dict(kind="empty", lower="5", upper="4")])
        self.assertNotEqual(findings, [])

    def test_pe05_arithmetic_comparison_is_unknown(self):
        for constant in ("x+1", "2*y", "3'b101"):
            result = ip.propose_contract(**base(comparisons=[dict(operator="<", constant=constant)]))
            self.assertEqual(result["status"], "unknown")
            self.assertEqual(result["partitions"], [])

    def test_pe06_x_z_constant_is_unknown_not_binarized(self):
        for constant in ("x", "z", "4'bx0"):
            result = ip.propose_contract(**base(comparisons=[dict(operator="==", constant=constant)]))
            self.assertEqual(result["status"], "unknown")
        self.assertEqual(ip.propose_contract(**base())["status"], "draft")

    def test_unknown_does_not_hide_domain_errors(self):
        with self.assertRaises(ValueError):
            ip.propose_contract(**base(lower="5", upper="4"))
        with self.assertRaises(ValueError):
            ip.propose_contract(**base(comparisons=[dict(operator="<", constant="x")], lower="5", upper="4"))

    def test_pe08_changed_cut_yields_new_ids(self):
        before = ip.propose(**base(comparisons=[dict(operator="<", constant="3")]))
        after = ip.propose(**base(comparisons=[dict(operator="<", constant="4")]))
        self.assertTrue({p["id"] for p in before["partitions"]}.isdisjoint(p["id"] for p in after["partitions"]))
        self.assertNotEqual(before["scopeDigest"], after["scopeDigest"])

    def test_partitions_carry_predicates_and_domain(self):
        result = ip.propose(**base(lower="0", upper="3", comparisons=[], boundaries=[]))
        self.assertEqual(result["domainPredicate"], "0 <= occupancy <= 3")
        self.assertEqual(result["partitions"][1]["predicate"], "1 <= occupancy <= 1")


if __name__ == "__main__":
    unittest.main()
