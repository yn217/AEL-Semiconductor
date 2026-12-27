"""Regression tests for the §8.3 node contract at both validation entry points."""
import unittest

from sael.core import semiconductor_ir as ir


def record(kind, **fields):
    return {
        "id": "n1", "kind": kind, "layer": "elaborated", "snapshotId": "s1", "profileId": "p1",
        "origin": {"adapter": "fixture", "version": "1", "inputDigest": "a" * 64,
                   "sourceSpans": [], "generatedReason": "fixture"},
        "quality": "complete", "diagnosticRefs": [], **fields,
    }


class NodeFormatTest(unittest.TestCase):
    def assert_formats(self, node, valid):
        self.assertEqual(not ir.validate_node(node), valid)
        self.assertEqual(not ir.check_format(node, "s1", "p1"), valid)

    def test_unresolved_instance_requires_a_reason(self):
        instance = record("Instance", parentRef=None, pathSegments=["top"], parameterBindings={})
        for reason in (None, "", "  ", 42):
            self.assert_formats({**instance, "unresolvedReason": reason}, False)
        self.assert_formats({**instance, "unresolvedReason": "blackbox"}, True)

    def test_parameter_binding_names_are_nonempty(self):
        instance = record("Instance", parentRef=None, pathSegments=["top"], definitionRef="u1")
        self.assert_formats({**instance, "parameterBindings": {"W": 8}}, True)
        self.assert_formats({**instance, "parameterBindings": {"": 8}}, False)

    def test_selection_variants_reject_fields_from_other_variants(self):
        endpoint = record("Endpoint", instanceRef="i1", portOrSignalRef="p2")
        for selection in ({"kind": "whole", "index": 1},
                          {"kind": "packed_slice", "left": 2, "right": 0, "index": 1},
                          {"kind": "unpacked_index", "index": 1, "left": 2},
                          {"kind": "dynamic", "certainty": "unknown", "index": 1}):
            self.assert_formats({**endpoint, "selection": selection}, False)
        # Declared packed indices can be negative.
        self.assert_formats({**endpoint, "selection": {"kind": "dynamic", "certainty": "conservative",
                                                       "low": -4, "high": -1}}, True)

    def test_invalid_instance_is_quarantined_before_graph_checks(self):
        instance = record("Instance", parentRef=None, pathSegments=["top"], parameterBindings={}, unresolvedReason=None)
        result = ir.build_snapshot([instance], "s1", "p1").data
        self.assertIn("n1", result["quarantined"])
        self.assertNotIn("n1", result["nodes"])


if __name__ == "__main__":
    unittest.main()
