"""Node-type contract tests for the candidate semiconductor IR (docs/89 8.3, IR-D01/02/05/06/07)."""
import copy
import json
import sys
import unittest
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import semiconductor_ir as ir

ORIGIN = {"adapter": "fixture", "version": "1", "inputDigest": "sha256:0", "sourceSpans": [{"artifactId": "a"}]}


def node(kind, id, **fields):
    base = {"id": id, "kind": kind, "layer": "elaborated", "snapshotId": "s1", "profileId": "p1",
            "origin": copy.deepcopy(ORIGIN), "quality": "complete", "diagnosticRefs": []}
    base.update(fields)
    return base


def bits(id, left=7, right=0, **extra):
    width = str(abs(left - right) + 1)
    return node("Type", id, typeKind="Bits", widthState="known", width=width, signedness="unsigned",
                logicStates="4-state", dimensions={"packed": [{"left": left, "right": right}], "unpacked": []}, **extra)


SAMPLES = [
    node("DesignUnit", "u1", name="fifo", unitKind="module", declarationRefs=[], parameterRefs=[], portRefs=["p1x"]),
    node("Instance", "i1", definitionRef="u1", parentRef=None, pathSegments=["top"], parameterBindings={"W": 8}),
    node("Port", "p1x", ownerRef="u1", name="d", direction="input", typeRef="t8", domainRefs=["d1"]),
    node("Signal", "sg1", ownerRef="u1", name="q", typeRef="t8", storageKind="variable"),
    bits("t8"),
    node("Endpoint", "e1", instanceRef="i1", portOrSignalRef="sg1", selection={"selectionKind": "whole"}),
    node("Connection", "c1", sourceEndpoints=["e1"], targetEndpoints=["e1"], sourceSpans=[],
         bitMapping=[{"sourceEndpointId": "e1", "targetEndpointId": "e1", "sourceLsbOffset": 0,
                      "targetLsbOffset": 0, "length": 8, "order": "forward"}],
         conversion={"kind": "none", "sourceWidth": "8", "targetWidth": "8"}),
    node("Process", "pr1", ownerRef="u1", processKind="ff", eventRefs=[], assignmentRefs=["a1"]),
    node("Assignment", "a1", targetRef="sg1", exprRef="x", guardRefs=[], updatePhase="nba", processRef="pr1"),
    node("Domain", "d1", domainKind="clock", signalRef="sg1", edge="posedge", relationRefs=[]),
    node("Operation", "o1", layer="intent", phaseRefs=[], resourceRefs=["r1"], guardRefs=[], effectRefs=[]),
    node("Resource", "r1", ownerRef="u1", resourceKind="queue", identityKeys=["entry"]),
    node("Dependency", "dp1", fromRef="sg1", toRef="e1", dependencyKind="data", certainty="definite", guardRefs=[]),
]
SAMPLES[10].pop("snapshotId")
SAMPLES[10].pop("profileId")


def paths(n):
    return {p for p, _ in ir.validate_node(n)}


class NodeTypeTest(unittest.TestCase):
    def test_every_kind_has_a_valid_sample(self):
        self.assertEqual({n["kind"] for n in SAMPLES}, set(ir.SPECS))
        for n in SAMPLES:
            self.assertEqual(ir.validate_node(n), [], n["kind"])

    def test_missing_required_field_per_kind(self):
        for n in SAMPLES:
            for field in ir.SPECS[n["kind"]][0]:
                broken = {k: v for k, v in n.items() if k != field}
                self.assertIn(field, paths(broken), (n["kind"], field))

    def test_unknown_and_approval_fields_rejected(self):
        self.assertIn("approved", paths({**SAMPLES[0], "approved": True}))
        self.assertIn("kind", paths({**SAMPLES[0], "kind": "Expr"}))

    def test_analysis_nodes_need_snapshot_and_profile(self):
        self.assertIn("snapshotId", paths({k: v for k, v in SAMPLES[0].items() if k != "snapshotId"}))
        self.assertIn("profileId", paths({**SAMPLES[0], "profileId": ""}))

    def test_operation_must_be_intent(self):
        self.assertIn("layer", paths({**SAMPLES[10], "layer": "elaborated", "snapshotId": "s", "profileId": "p"}))

    def test_reduced_quality_needs_diagnostic(self):
        self.assertIn("diagnosticRefs", paths({**SAMPLES[0], "quality": "partial"}))
        self.assertEqual(ir.validate_node({**SAMPLES[0], "quality": "partial", "diagnosticRefs": ["dg"]}), [])

    def test_generated_node_without_span_states_reason(self):
        n = copy.deepcopy(SAMPLES[0])
        n["origin"]["sourceSpans"] = []
        self.assertIn("origin.reason", paths(n))
        n["origin"]["reason"] = "generated wrapper"
        self.assertEqual(ir.validate_node(n), [])

    def test_instance_definition_or_unresolved_exactly_one(self):
        inst = SAMPLES[1]
        both = {**inst, "unresolvedReason": "blackbox"}
        neither = {k: v for k, v in inst.items() if k != "definitionRef"}
        self.assertIn("definitionRef", paths(both))
        self.assertIn("definitionRef", paths(neither))
        self.assertEqual(ir.validate_node({**neither, "unresolvedReason": "blackbox"}), [])
        self.assertIn("pathSegments", paths({**inst, "pathSegments": []}))

    def test_port_direction_and_unsupported_is_explicit(self):
        port = SAMPLES[2]
        self.assertIn("direction", paths({**port, "direction": "in"}))
        self.assertIn("unsupportedReason", paths({**port, "direction": "unsupported"}))
        self.assertEqual(ir.validate_node({**port, "direction": "unsupported", "unsupportedReason": "modport"}), [])
        for d in ("input", "output", "inout", "ref"):
            self.assertEqual(ir.validate_node({**port, "direction": d}), [])

    def test_signal_storage_kinds(self):
        for k in ("net", "variable", "parameter"):
            self.assertEqual(ir.validate_node({**SAMPLES[3], "storageKind": k}), [])
        self.assertIn("storageKind", paths({**SAMPLES[3], "storageKind": "wire"}))

    def test_unit_kinds(self):
        for k in ("module", "interface", "package", "unknown"):
            self.assertEqual(ir.validate_node({**SAMPLES[0], "unitKind": k}), [])
        self.assertIn("unitKind", paths({**SAMPLES[0], "unitKind": "class"}))


class TypeWidthTest(unittest.TestCase):
    def test_width_from_left_right_both_directions(self):
        self.assertEqual(ir.validate_node(bits("a", 7, 0)), [])
        self.assertEqual(ir.validate_node(bits("a", 0, 7)), [])
        self.assertIn("width", paths({**bits("a", 0, 7), "width": "9"}))

    def test_multiple_packed_dimensions_multiply(self):
        t = bits("a")
        t["dimensions"]["packed"] = [{"left": 3, "right": 0}, {"left": 0, "right": 1}]
        t["width"] = "8"
        self.assertEqual(ir.validate_node(t), [])
        t["width"] = "6"
        self.assertIn("width", paths(t))

    def test_unpacked_keeps_count_and_direction_separately(self):
        t = bits("a")
        t["dimensions"]["unpacked"] = [{"count": 4, "direction": "descending"}]
        self.assertEqual(ir.validate_node(t), [])
        self.assertEqual(t["width"], "8")
        t["dimensions"]["unpacked"] = [{"count": 0, "direction": "ascending"}]
        self.assertTrue(paths(t))
        t["dimensions"]["unpacked"] = [{"count": 2}]
        self.assertTrue(paths(t))

    def test_zero_and_malformed_width_are_errors(self):
        for w in ("0", "08", "-1", 8, "", None):
            self.assertIn("width", paths({**bits("a"), "width": w}), repr(w))

    def test_unknown_width_is_null_with_reason_never_zero(self):
        t = {**bits("bb"), "widthState": "unknown", "width": None, "widthReason": "blackbox"}
        t["dimensions"] = {"packed": [], "unpacked": []}
        self.assertEqual(ir.validate_node(t), [])
        self.assertIn("widthReason", paths({k: v for k, v in t.items() if k != "widthReason"}))
        self.assertIn("width", paths({**t, "width": "0"}))
        self.assertIn("width", paths({k: v for k, v in t.items() if k != "width"}))
        self.assertEqual(ir.validate_node({**t, "widthState": "unsupported"}), [])

    def test_type_kind_and_state_enums(self):
        self.assertIn("typeKind", paths({**bits("a"), "typeKind": "logic"}))
        self.assertIn("widthState", paths({**bits("a"), "widthState": "maybe"}))


class EndpointConnectionTest(unittest.TestCase):
    def test_selection_variants(self):
        ep = SAMPLES[5]
        good = [{"selectionKind": "packed_slice", "left": 3, "right": 0}, {"selectionKind": "unpacked_index", "index": 2},
                {"selectionKind": "dynamic", "certainty": "conservative", "rangeLeft": 7, "rangeRight": 0},
                {"selectionKind": "dynamic", "certainty": "unknown", "rangeLeft": 7, "rangeRight": 0}]
        for sel in good:
            self.assertEqual(ir.validate_node({**ep, "selection": sel}), [], sel)
        bad = [{"selectionKind": "packed_slice", "left": 3}, {"selectionKind": "whole", "left": 1},
               {"selectionKind": "dynamic", "certainty": "exact", "rangeLeft": 1, "rangeRight": 0},
               {"selectionKind": "bit"}, "whole"]
        for sel in bad:
            self.assertTrue({p.split(".")[0] for p in paths({**ep, "selection": sel})} & {"selection"}, sel)

    def test_connection_mapping_and_conversion(self):
        c = copy.deepcopy(SAMPLES[6])
        c["bitMapping"][0]["order"] = "reverse"
        c["conversion"] = {"kind": "sign_extend", "sourceWidth": "4", "targetWidth": "8"}
        self.assertEqual(ir.validate_node(c), [])
        c["bitMapping"][0]["length"] = 0
        self.assertIn("bitMapping[0].length", paths(c))
        c = copy.deepcopy(SAMPLES[6])
        c["conversion"]["kind"] = "widen"
        self.assertIn("conversion", paths(c))
        c = copy.deepcopy(SAMPLES[6])
        c["conversion"]["targetWidth"] = "0"
        self.assertIn("conversion.targetWidth", paths(c))
        c["sourceEndpoints"] = []
        self.assertIn("sourceEndpoints", paths(c))

    def test_enum_checks_for_remaining_kinds(self):
        cases = [(8, "updatePhase", "latched"), (7, "processKind", "task"), (9, "domainKind", "power"),
                 (9, "edge", "rise"), (11, "resourceKind", "cache"), (12, "dependencyKind", "power"),
                 (12, "certainty", "maybe")]
        for index, field, value in cases:
            self.assertIn(field, paths({**SAMPLES[index], field: value}), field)
        self.assertEqual(ir.validate_node({**SAMPLES[9], "domainKind": "unknown", "edge": "unknown"}), [])
        self.assertIn("identityKeys", paths({**SAMPLES[11], "identityKeys": []}))


class GraphTest(unittest.TestCase):
    def test_valid_graph(self):
        result = ir.validate_graph(copy.deepcopy(SAMPLES))
        self.assertEqual(result["isolated"], {})
        self.assertEqual(len(result["valid"]), len(SAMPLES))

    def test_two_instances_of_one_definition_keep_distinct_bindings(self):
        nodes = copy.deepcopy(SAMPLES) + [
            node("Instance", "i2", definitionRef="u1", parentRef="i1", pathSegments=["top", "b"], parameterBindings={"W": 16})]
        result = ir.validate_graph(nodes)
        self.assertEqual(result["isolated"], {})

    def test_dangling_and_cross_snapshot_refs_are_isolated(self):
        nodes = copy.deepcopy(SAMPLES)
        nodes[3]["typeRef"] = "missing"
        nodes[2]["snapshotId"] = "s2"
        result = ir.validate_graph(nodes)
        self.assertIn("sg1", result["isolated"])
        self.assertIn("p1x", result["isolated"])
        self.assertIn("u1", result["valid"] + list(result["isolated"]))

    def test_parent_cycle_rejected_but_dependency_cycle_kept(self):
        a = node("Instance", "ia", definitionRef="u1", parentRef="ib", pathSegments=["a"], parameterBindings={})
        b = node("Instance", "ib", definitionRef="u1", parentRef="ia", pathSegments=["b"], parameterBindings={})
        result = ir.validate_graph(copy.deepcopy(SAMPLES) + [a, b])
        self.assertIn("ia", result["isolated"])
        self.assertIn("ib", result["isolated"])
        d1 = node("Dependency", "x1", fromRef="sg1", toRef="e1", dependencyKind="data", certainty="definite", guardRefs=[])
        d2 = node("Dependency", "x2", fromRef="e1", toRef="sg1", dependencyKind="data", certainty="definite", guardRefs=[])
        result = ir.validate_graph(copy.deepcopy(SAMPLES) + [d1, d2])
        self.assertEqual(result["isolated"], {})

    def test_duplicate_id_isolated(self):
        result = ir.validate_graph([SAMPLES[0], copy.deepcopy(SAMPLES[0])])
        self.assertIn("u1", result["isolated"])


class SchemaTest(unittest.TestCase):
    def schema(self):
        return json.loads((ROOT / "schemas" / "semiconductor-ir-candidate.schema.json").read_text(encoding="utf8"))

    def test_schema_file_matches_generator(self):
        self.assertEqual(self.schema(), ir.candidate_schema())

    def test_schema_accepts_samples_and_rejects_bad_enum(self):
        Draft202012Validator.check_schema(self.schema())
        v = Draft202012Validator(self.schema())
        for n in SAMPLES:
            self.assertEqual(list(v.iter_errors(n)), [], n["kind"])
        self.assertTrue(list(v.iter_errors({**SAMPLES[2], "direction": "in"})))
        self.assertTrue(list(v.iter_errors({**bits("a"), "width": "0"})))
        self.assertTrue(list(v.iter_errors({k: x for k, x in SAMPLES[2].items() if k != "typeRef"})))


if __name__ == "__main__":
    unittest.main()
