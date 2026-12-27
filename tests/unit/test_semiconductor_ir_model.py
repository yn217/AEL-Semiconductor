"""Tests for the candidate semiconductor IR: store/mappings, common records (8.2) and node-type contract (docs/89 8.3, IR-D01/02/05/06/07)."""
import copy
import json
import sys
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import semiconductor_ir as ir
from semiconductor_ir import IRStore, IRError, validate_record, validate_records



def syn(i="u1", **kw):
    n = {"id": i, "kind": "DesignUnit", "layer": "syntax", "snapshotId": "s1", "profileId": "p1",
         "origin": {"adapter": "x", "version": "1", "inputDigest": "a" * 64, "sourceSpans": [{"artifactId": "A", "start": 0, "end": 4}]},
         "quality": "complete", "diagnosticRefs": []}
    n.update(kw)
    return n


def intent(i="u1"):
    return {"id": i, "kind": "DesignUnit", "layer": "intent", "specVersion": "1", "basis": "docs/89 8.1",
            "name": "u", "unitKind": "module", "declarationRefs": [], "parameterRefs": [], "portRefs": []}


def ref(l, i):
    return {"layer": l, "id": i}


class StoreTest(unittest.TestCase):
    def test_records_and_mappings_cannot_be_mutated_through_callers(self):
        store = IRStore()
        node = syn()
        store.add(node)
        node["origin"]["adapter"] = "changed"
        store.get("syntax", "u1")["origin"]["adapter"] = "changed again"
        store.same_id("u1")["syntax"]["origin"]["adapter"] = "third"
        self.assertEqual(store.get("syntax", "u1")["origin"]["adapter"], "x")
        store.add(intent())
        mapping = dict(id="m", fromRef=ref("intent", "u1"), toRef=ref("syntax", "u1"), basis="structural")
        store.add_mapping(mapping)
        mapping["toRef"]["id"] = "bad"
        store.mappings_for("syntax", "u1")[0]["toRef"]["id"] = "bad"
        self.assertEqual(store.mappings_for("syntax", "u1")[0]["toRef"]["id"], "u1")
        with self.assertRaises(IRError):
            store.add(syn("bad", kind="unknown"))

    def test_same_id_across_layers_coexist(self):
        s = IRStore()
        s.add(intent()); s.add(syn())
        self.assertEqual(set(s.same_id("u1")), {"intent", "syntax"})

    def test_overwrite_rejected(self):
        s = IRStore(); s.add(syn())
        with self.assertRaises(IRError): s.add(syn())

    def test_analysis_requires_snapshot_profile_origin(self):
        for k in ("snapshotId", "profileId", "origin"):
            n = syn(); del n[k]
            with self.assertRaises(IRError): IRStore().add(n)

    def test_bad_layer_and_quality(self):
        with self.assertRaises(IRError): IRStore().add(syn(layer="x"))
        with self.assertRaises(IRError): IRStore().add(syn(quality="ok"))

    def test_degraded_quality_needs_diagnostic(self):
        with self.assertRaises(IRError): IRStore().add(syn(quality="partial"))
        IRStore().add(syn(quality="partial", diagnosticRefs=["d1"]))

    def test_no_approval_flag_on_parser_output(self):
        with self.assertRaises(IRError): IRStore().add(syn(approved=True))

    def test_no_approval_flag_on_intent_either(self):
        with self.assertRaises(IRError): IRStore().add(dict(intent(), approved=True))

    def test_origin_version_required(self):
        n = syn(); del n["origin"]["version"]
        with self.assertRaises(IRError): IRStore().add(n)

    def test_analysis_id_is_scoped_per_snapshot_and_profile(self):
        s = IRStore(); s.add(syn("a")); s.add(syn("a", snapshotId="s2"))
        s.add(syn("a", profileId="p2"))
        with self.assertRaises(IRError): s.get("syntax", "a")
        with self.assertRaises(IRError): s.same_id("a")
        with self.assertRaises(IRError): s.add(syn("a"))
        self.assertEqual(set(IRStore().same_id("missing")), set())

    def test_single_analysis_id_is_retrievable(self):
        s = IRStore(); s.add(syn("a"))
        self.assertEqual(s.get("syntax", "a")["snapshotId"], "s1")
        self.assertIsNone(s.get("syntax", "zz"))

    def test_intent_id_is_canonical_across_snapshots(self):
        s = IRStore(); s.add(intent("u1"))
        with self.assertRaises(IRError): s.add(intent("u1"))

    def test_mapping_to_ambiguous_analysis_id_is_refused(self):
        s = IRStore(); s.add(intent()); s.add(syn("a")); s.add(syn("a", snapshotId="s2"))
        with self.assertRaises(IRError):
            s.add_mapping({"id": "m", "fromRef": ref("intent", "u1"), "toRef": ref("syntax", "a"), "basis": "name"})

    def test_make_node_origin_has_version(self):
        self.assertEqual(ir.make_node("Signal", [], "gen")["origin"]["version"], "1")

    def _two(self):
        s = IRStore(); s.add(intent()); s.add(syn("a")); return s

    def test_mapping_defaults_unknown(self):
        s = self._two()
        s.add_mapping({"id": "m", "fromRef": ref("intent", "u1"), "toRef": ref("syntax", "a"), "basis": "structural"})
        self.assertEqual(s.mappings_for("syntax", "a")[0]["functionalMatch"], "unknown")

    def test_structural_match_not_functional(self):
        s = self._two()
        with self.assertRaises(IRError):
            s.add_mapping({"id": "m", "fromRef": ref("intent", "u1"), "toRef": ref("syntax", "a"),
                           "basis": "structural", "functionalMatch": "match"})

    def test_mapping_errors(self):
        s = self._two(); s.add(syn("b", snapshotId="s2")); s.add(syn("c", kind="Port", layer="elaborated"))
        with self.assertRaises(IRError):
            s.add_mapping({"id": "m1", "fromRef": ref("intent", "u1"), "toRef": ref("syntax", "zz"), "basis": "name"})
        with self.assertRaises(IRError):
            s.add_mapping({"id": "m2", "fromRef": ref("elaborated", "c"), "toRef": ref("syntax", "b"), "basis": "name"})
        with self.assertRaises(IRError):
            s.add_mapping({"id": "m3", "fromRef": ref("syntax", "a"), "toRef": ref("syntax", "b"), "basis": "name"})
        with self.assertRaises(IRError):
            s.add_mapping({"id": "m4", "fromRef": ref("intent", "u1"), "toRef": ref("syntax", "a"), "basis": "trace"})

    def test_profile_mismatch(self):
        s = IRStore(); s.add(syn("a")); s.add(syn("e", layer="elaborated", profileId="p2"))
        with self.assertRaises(IRError):
            s.add_mapping({"id": "m", "fromRef": ref("syntax", "a"), "toRef": ref("elaborated", "e"), "basis": "name"})

    def test_schema_parses_and_not_in_record_schema(self):
        root = Path(__file__).resolve().parents[2]
        json.loads((root / "contracts/schemas/semiconductor-ir-candidate.schema.json").read_text(encoding="utf-8"))
        self.assertNotIn("semiconductor-ir", (root / "contracts/schemas/record.schema.json").read_text(encoding="utf-8"))


GOOD = {
    "id": "n1", "kind": "Port", "layer": "syntax", "snapshotId": "s1", "profileId": "p1",
    "origin": {"adapter": "sv", "version": "1", "inputDigest": "a" * 64,
               "sourceSpans": [{"artifactId": "A1", "start": 0, "end": 4}]},
    "quality": "complete", "diagnosticRefs": [],
}


def rules(record):
    return {rule for rule, _ in validate_record(record)}


def variant(**changes):
    record = copy.deepcopy(GOOD)
    record.update(changes)
    return record


class CommonRecordTest(unittest.TestCase):
    def test_valid_record(self):
        self.assertEqual(validate_record(GOOD), [])

    def test_all_kinds_layers_qualities(self):
        for kind in ("DesignUnit", "Dependency", "Resource"):
            self.assertEqual(validate_record(variant(kind=kind)), [])
        for layer in ("intent", "elaborated"):
            self.assertEqual(validate_record(variant(layer=layer)), [])
        self.assertEqual(validate_record(variant(layer="evidence", observation=dict(command="c", input="i", result="r"))), [])
        for quality in ("partial", "unsupported", "unresolved"):
            self.assertEqual(validate_record(variant(quality=quality, diagnosticRefs=["d1"])), [])

    def test_form_errors(self):
        self.assertEqual(rules(variant(kind="Widget")), {"IR-FORM"})
        self.assertEqual(rules(variant(layer="unknown")), {"IR-FORM"})
        self.assertEqual(rules(variant(quality="ok")), {"IR-FORM"})
        self.assertEqual(rules(variant(id="")), {"IR-FORM"})
        self.assertEqual(rules(variant(diagnosticRefs=["d", "d"])), {"IR-FORM"})
        self.assertEqual(rules(variant(origin={**GOOD["origin"], "inputDigest": "ABC"})), {"IR-FORM"})
        self.assertEqual(rules("x"), {"IR-FORM"})
        missing = copy.deepcopy(GOOD)
        del missing["origin"]
        self.assertEqual(rules(missing), {"IR-FORM"})

    def test_analysis_results_need_snapshot_and_profile(self):
        for layer in ("syntax", "elaborated"):
            for field in ("snapshotId", "profileId"):
                record = variant(layer=layer)
                del record[field]
                self.assertEqual(rules(record), {"IR-SNAPSHOT"})

    def test_no_approval_flag(self):
        self.assertEqual(rules(variant(approved=True)), {"IR-APPROVAL"})
        self.assertEqual(rules(variant(layer="intent", lifecycle="approved")), {"IR-APPROVAL"})

    def test_spans_and_generated_nodes(self):
        bad = variant(origin={**GOOD["origin"], "sourceSpans": [{"artifactId": "A", "start": 4, "end": 4}]})
        self.assertEqual(rules(bad), {"IR-SPAN"})
        bare = variant(origin={**GOOD["origin"], "sourceSpans": []})
        self.assertEqual(rules(bare), {"IR-SPAN"})
        bare["origin"]["generatedReason"] = "implicit net"
        self.assertEqual(validate_record(bare), [])

    def test_degraded_quality_needs_diagnostics(self):
        self.assertEqual(rules(variant(quality="partial")), {"IR-QUALITY"})

    def test_set_checks(self):
        diagnostics = {"d1": ("s1", "p1"), "dz": ("s2", "p1")}
        a = variant(quality="partial", diagnosticRefs=["d1"])
        self.assertEqual(validate_records([a], diagnostics), [])
        found = {r for r, _ in validate_records([a, copy.deepcopy(a)], diagnostics)}
        self.assertEqual(found, {"IR-ID"})
        other_layer = variant(layer="elaborated", quality="partial", diagnosticRefs=["d1"])
        self.assertEqual(validate_records([a, other_layer], diagnostics), [])
        cross = variant(quality="partial", diagnosticRefs=["dz"])
        self.assertEqual({r for r, _ in validate_records([cross], diagnostics)}, {"IR-XVERSION"})
        missing = variant(quality="partial", diagnosticRefs=["nope"])
        self.assertEqual({r for r, _ in validate_records([missing], diagnostics)}, {"IR-XVERSION"})



ORIGIN = {"adapter": "fixture", "version": "1", "inputDigest": "sha256:0",
          "sourceSpans": [{"artifactId": "a", "start": 0, "end": 1}]}


def node(kind, id, **fields):
    base = {"id": id, "kind": kind, "layer": "elaborated", "snapshotId": "s1", "profileId": "p1",
            "origin": copy.deepcopy(ORIGIN), "quality": "complete", "diagnosticRefs": []}
    base.update(fields)
    return base


def bits(id, left=7, right=0, **extra):
    width = str(abs(left - right) + 1)
    return node("Type", id, typeKind="Bits", widthState="known", width=width, signedness="unsigned",
                logicStates="4-state", dimensions={"packed": [{"left": left, "right": right}], "unpacked": []},
                unit=None, domain=None, **extra)


SAMPLES = [
    node("DesignUnit", "u1", name="fifo", unitKind="module", declarationRefs=[], parameterRefs=[], portRefs=["p1x"]),
    node("Instance", "i1", definitionRef="u1", parentRef=None, pathSegments=["top"], parameterBindings={"W": 8}),
    node("Port", "p1x", ownerRef="u1", name="d", direction="input", typeRef="t8", domainRefs=["d1"]),
    node("Signal", "sg1", ownerRef="u1", name="q", typeRef="t8", storageKind="variable"),
    bits("t8"),
    node("Endpoint", "e1", instanceRef="i1", portOrSignalRef="sg1", selection={"kind": "whole"}),
    node("Connection", "c1", sourceEndpoints=["e1"], targetEndpoints=["e1"], sourceSpans=[],
         bitMapping=[{"sourceEndpointId": "e1", "targetEndpointId": "e1", "sourceLsbOffset": 0,
                      "targetLsbOffset": 0, "length": 8, "order": "forward"}],
         conversion={"kind": "none", "sourceWidth": "8", "targetWidth": "8"}),
    node("Process", "pr1", ownerRef="u1", processKind="ff", eventRefs=[], assignmentRefs=["a1"]),
    node("Assignment", "a1", targetRef="sg1", exprRef="x", guardRefs=[], updatePhase="nba", processRef="pr1"),
    node("Domain", "d1", domainKind="clock", signalRef="sg1", edge="posedge", relationRefs=[]),
    node("Operation", "o1", layer="intent", phaseRefs=[], resourceRefs=[], guardRefs=[], effectRefs=[]),
    node("Resource", "r1", ownerRef="u1", resourceKind="queue", identityKeys=["entry"]),
    node("Dependency", "dp1", fromRef="sg1", toRef="e1", dependencyKind="data", certainty="definite", guardRefs=[]),
]
SAMPLES[10].pop("snapshotId")
SAMPLES[10].pop("profileId")
SAMPLES.append(node("Conversion", "cv1", connectionRef="c1", conversion="zero_extend", sourceEndpointId="e1",
                    targetEndpointId="e1", sourceWidth=8, targetWidth=16, widthState="known"))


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

    def test_generated_reason_field_and_real_digest_are_checked(self):
        n = copy.deepcopy(SAMPLES[0])
        n["origin"]["sourceSpans"] = []
        n["origin"]["generatedReason"] = "implicit net"
        self.assertEqual(ir.validate_node(n), [])
        self.assertIn("origin.inputDigest", paths({**SAMPLES[0], "origin": {**ORIGIN, "inputDigest": "none"}}))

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
    def test_conservative_dynamic_select_needs_a_candidate_range(self):
        ep = node("Endpoint", "e1", instanceRef="i1", portOrSignalRef="sg1", selection={"kind": "whole"})
        self.assertTrue(ir.validate_node({**ep, "selection": {"kind": "dynamic", "certainty": "conservative"}}))
        self.assertTrue(ir.validate_node({**ep, "selection": {"kind": "dynamic", "certainty": "conservative",
                                                              "low": 5, "high": 2}}))
        self.assertEqual(ir.validate_node({**ep, "selection": {"kind": "dynamic", "certainty": "unknown"}}), [])

    def test_selection_variants(self):
        ep = SAMPLES[5]
        good = [{"kind": "whole"}, {"kind": "packed_slice", "left": 3, "right": 0},
                {"kind": "unpacked_index", "index": 2},
                {"kind": "dynamic", "certainty": "conservative", "low": 0, "high": 7},
                {"kind": "dynamic", "certainty": "unknown", "low": 0, "high": 7},
                {"kind": "dynamic", "certainty": "unknown"}]
        for sel in good:
            self.assertEqual(ir.validate_node({**ep, "selection": sel}), [], sel)
        bad = [{"kind": "packed_slice", "left": 3}, {"kind": "whole", "left": 1},
               {"kind": "dynamic", "certainty": "exact", "low": 1, "high": 0},
               {"kind": "dynamic", "certainty": "unknown", "low": 1},
               {"kind": "dynamic"}, {"selectionKind": "whole"}, {"kind": "bit"}, "whole"]
        for sel in bad:
            self.assertTrue({p.split(".")[0] for p in paths({**ep, "selection": sel})} & {"selection"}, sel)

    def test_validate_node_and_check_format_agree_on_selection(self):
        ep = SAMPLES[5]
        samples = [{"kind": "whole"}, {"kind": "packed_slice", "left": 3, "right": 0},
                   {"kind": "packed_slice", "left": 3}, {"kind": "unpacked_index", "index": 2},
                   {"kind": "dynamic", "certainty": "conservative", "low": 0, "high": 7},
                   {"kind": "dynamic", "certainty": "unknown"}, {"kind": "dynamic", "certainty": "exact"},
                   {"kind": "dynamic", "certainty": "unknown", "low": 1}, {"kind": "bit"},
                   {"selectionKind": "whole"}]
        for sel in samples:
            node = {**ep, "selection": sel}
            strict = not ir.validate_node(node)
            fmt = not ir.check_format(node, node["snapshotId"], node["profileId"])
            self.assertEqual(strict, fmt, sel)

    def test_validate_node_and_check_format_agree_on_unpacked_direction(self):
        for direction in ("ascending", "descending", "up", "down", None):
            for count in (4, 0):
                t = bits("a")
                t["dimensions"]["unpacked"] = [{"count": count, "direction": direction}]
                strict = not ir.validate_node(t)
                fmt = not ir.check_format(t, t["snapshotId"], t["profileId"])
                self.assertEqual(strict, fmt, (direction, count))
                self.assertEqual(strict, direction in ("ascending", "descending") and count == 4)

    def test_connection_mapping_and_conversion(self):
        c = copy.deepcopy(SAMPLES[6])
        c["bitMapping"][0]["order"] = "reverse"
        c["bitMapping"][0]["length"] = 4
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
        self.assertIn(("elaborated", "sg1"), result["isolated"])
        self.assertIn(("elaborated", "p1x"), result["isolated"])
        self.assertIn(("elaborated", "u1"), result["valid"] + list(result["isolated"]))

    def test_parent_cycle_rejected_but_dependency_cycle_kept(self):
        a = node("Instance", "ia", definitionRef="u1", parentRef="ib", pathSegments=["a"], parameterBindings={})
        b = node("Instance", "ib", definitionRef="u1", parentRef="ia", pathSegments=["b"], parameterBindings={})
        result = ir.validate_graph(copy.deepcopy(SAMPLES) + [a, b])
        self.assertIn(("elaborated", "ia"), result["isolated"])
        self.assertIn(("elaborated", "ib"), result["isolated"])
        d1 = node("Dependency", "x1", fromRef="sg1", toRef="e1", dependencyKind="data", certainty="definite", guardRefs=[])
        d2 = node("Dependency", "x2", fromRef="e1", toRef="sg1", dependencyKind="data", certainty="definite", guardRefs=[])
        result = ir.validate_graph(copy.deepcopy(SAMPLES) + [d1, d2])
        self.assertEqual(result["isolated"], {})

    def test_duplicate_id_isolated(self):
        result = ir.validate_graph([SAMPLES[0], copy.deepcopy(SAMPLES[0])])
        self.assertIn(("elaborated", "u1"), result["isolated"])

    def test_same_id_in_two_layers_is_kept_for_each_layer(self):
        syntax_x = node("DesignUnit", "X", layer="syntax", name="x", unitKind="module", declarationRefs=[],
                        parameterRefs=[], portRefs=[], quality="complete", diagnosticRefs=[])
        elab_x = dict(syntax_x, layer="elaborated")
        result = ir.validate_graph([syntax_x, elab_x])
        self.assertEqual(result["isolated"], {})
        self.assertEqual(sorted(result["valid"]), [("elaborated", "X"), ("syntax", "X")])

    def test_reference_resolves_only_within_its_layer(self):
        elab = dict(SAMPLES[0], id="pu", portRefs=[])
        intent_unit = dict(SAMPLES[0], id="iu", layer="intent", portRefs=["pu"], specVersion="1", basis="1")
        del intent_unit["snapshotId"], intent_unit["profileId"]
        result = ir.validate_graph([elab, intent_unit])
        self.assertIn(("intent", "iu"), result["isolated"])
        self.assertIn(("elaborated", "pu"), result["valid"])


class SchemaTest(unittest.TestCase):
    def schema(self):
        return json.loads((ROOT / "contracts" / "schemas" / "semiconductor-ir-candidate.schema.json").read_text(encoding="utf8"))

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


CASES = ROOT / "tests/contracts/operation-combination-cases.json"


class ManualCaseReuseTest(unittest.TestCase):
    def test_cases_load_as_intent_nodes_and_enter_store(self):
        nodes = ir.load_manual_cases(CASES)
        raw = json.loads(CASES.read_text(encoding="utf8"))["cases"]
        self.assertEqual([n["id"] for n in nodes], [c["id"] for c in raw])
        s = IRStore()
        for n in nodes:
            self.assertEqual(n["layer"], "intent")
            s.add(n)
        self.assertEqual(s.get("intent", raw[0]["id"])["operations"], raw[0]["operations"])

    def test_states_are_carried_not_promoted(self):
        for n in ir.load_manual_cases(CASES):
            self.assertNotIn(n["verificationState"], ("pass", "verified"))
            self.assertNotEqual(n["executionState"], "pass")

    def test_missing_states_are_unknown(self):
        p = Path(self._tmp()) / "c.json"
        p.write_text(json.dumps({"cases": [{"id": "X1", "operations": ["a"]}]}), encoding="utf8")
        n = ir.load_manual_cases(p)[0]
        self.assertEqual((n["relation"], n["specificationState"], n["verificationState"], n["executionState"]),
                         ("unknown",) * 4)

    def test_bad_input_rejected(self):
        for bad in ({"cases": "x"}, {"cases": [{"id": "X", "operations": []}]}, {"cases": [{"operations": ["a"]}]}):
            p = Path(self._tmp()) / "b.json"
            p.write_text(json.dumps(bad), encoding="utf8")
            with self.assertRaises(IRError):
                ir.load_manual_cases(p)

    def test_not_mixed_into_record_schema_v1(self):
        text = (ROOT / "contracts/schemas/record.schema.json").read_text(encoding="utf8")
        self.assertNotIn("OperationCombinationCase", text)

    def _tmp(self):
        import tempfile
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        return d.name


class InsufficientEvidenceTest(unittest.TestCase):
    def _store(self):
        s = IRStore(traces={"T1"}); s.add(intent()); s.add(syn()); return s

    def test_structural_mapping_defaults_to_unknown(self):
        s = self._store()
        for basis, extra in (("structural", {}), ("name", {}), ("trace", {"traceRef": "T1"})):
            s.add_mapping({"id": "m-" + basis, "fromRef": ref("intent", "u1"), "toRef": ref("syntax", "u1"), "basis": basis, **extra})
        self.assertEqual({m["functionalMatch"] for m in s.mappings_for("intent", "u1")}, {"unknown"})

    def test_functional_match_cannot_be_asserted(self):
        s = self._store()
        for v in ("match", "verified", True):
            with self.assertRaises(IRError):
                s.add_mapping({"id": "m" + str(v), "fromRef": ref("intent", "u1"), "toRef": ref("syntax", "u1"),
                               "basis": "structural", "functionalMatch": v})

    def test_trace_basis_without_trace_ref_rejected(self):
        with self.assertRaises(IRError):
            self._store().add_mapping({"id": "m", "fromRef": ref("intent", "u1"), "toRef": ref("syntax", "u1"), "basis": "trace"})

    def test_unresolved_type_and_generated_node_are_explicit(self):
        t = ir.unresolved_type("missing", "a")
        self.assertEqual((t["width"], t["widthState"]), (None, "unknown"))
        with self.assertRaises(IRError):
            ir.make_node("Assignment", [], None)
        self.assertEqual(ir.make_node("Assignment", [], "gen")["origin"]["generatedReason"], "gen")
        self.assertEqual(ir.make_node("A", [], "r"), ir.make_node("A", [], "r"))

    def test_link_rejects_mixed_snapshot_and_profile(self):
        a = ir.make_node("S", [], "r", snapshotId="S1", profileId="P1")
        with self.assertRaises(IRError):
            ir.link([a, ir.make_node("S", [], "r", snapshotId="S2", profileId="P1")])
        with self.assertRaises(IRError):
            ir.link([a, ir.make_node("S", [], "r", snapshotId="S1", profileId="P2")])
        self.assertEqual(len(ir.link([a, a])), 2)


class IdScopeAnchorApprovalTest(unittest.TestCase):
    def test_id_scope_by_layer(self):
        self.assertEqual(ir.id_scope("intent"), "canonical")
        for layer in ("syntax", "elaborated", "evidence"):
            self.assertEqual(ir.id_scope(layer), "analysis")
        for bad in ("x", None, ""):
            with self.assertRaises(IRError):
                ir.id_scope(bad)

    def test_same_analysis_id_in_two_snapshots_is_two_records(self):
        a, b = variant(), variant(snapshotId="s2")
        self.assertEqual(validate_records([a, b], {}), [])
        dup = {r for r, _ in validate_records([a, copy.deepcopy(a)], {})}
        self.assertEqual(dup, {"IR-ID"})

    def test_analysis_id_is_not_an_anchor(self):
        anchors = {"ANC-1": {"artifactId": "A1", "start": 0, "end": 4}}
        self.assertEqual(ir.resolve_anchor("ANC-1", anchors), anchors["ANC-1"])
        s = IRStore(); s.add(syn("u1"))
        self.assertIsNone(ir.resolve_anchor("u1", anchors))
        self.assertIsNone(ir.resolve_anchor("u1", {}))
        self.assertIsNone(ir.resolve_anchor(None, anchors))
        self.assertIsNone(ir.resolve_anchor("ANC-1", None))

    def test_canonical_records_carry_no_approval_flag(self):
        for field, value in (("approved", True), ("approval", "ok"), ("approvedBy", "x"),
                             ("approvalState", "approved"), ("reviewId", "R1"),
                             ("lifecycle", "approved"), ("reviewStatus", "approved")):
            self.assertEqual(rules(variant(layer="intent", **{field: value})), {"IR-APPROVAL"}, field)
            with self.assertRaises(IRError):
                IRStore().add(syn(**{field: value}))

    def test_undefined_inputs_are_not_guessed(self):
        self.assertEqual(rules(variant(kind="Anchor")), {"IR-FORM"})
        self.assertEqual(rules(variant(profileId="")), {"IR-FORM"})
        self.assertEqual(rules({}), {"IR-FORM"})
        self.assertEqual(rules(variant(quality="unresolved")), {"IR-QUALITY"})
        self.assertEqual(ir.validate_records([variant(snapshotId="s1")], {"d": ("s1", "p1")}), [])


class IntentSpecTest(unittest.TestCase):
    def test_typed_intent_needs_fields_version_and_basis(self):
        empty = {"id": "x", "kind": "DesignUnit", "layer": "intent"}
        with self.assertRaises(IRError):
            IRStore().add(empty)
        with self.assertRaises(IRError):
            IRStore().add(dict(intent(), basis=None))
        with self.assertRaises(IRError):
            IRStore().add({k: v for k, v in intent().items() if k != "portRefs"})
        with self.assertRaises(IRError):
            IRStore().add({k: v for k, v in intent().items() if k != "specVersion"})
        s = IRStore()
        s.add(intent())
        self.assertEqual(s.get("intent", "u1")["basis"], "docs/89 8.1")

    def test_unknown_kind_intent_rejected(self):
        with self.assertRaises(IRError):
            IRStore().add({"id": "x", "kind": "Anything", "layer": "intent"})


class SyntaxProvenanceTest(unittest.TestCase):
    def test_syntax_without_spans_needs_generated_reason(self):
        n = syn()
        n["origin"]["sourceSpans"] = []
        with self.assertRaises(IRError):
            IRStore().add(n)
        n["origin"]["generatedReason"] = "implicit net"
        IRStore().add(n)

    def test_span_needs_artifact_start_and_end(self):
        for span in ({"artifactId": "A"}, {"artifactId": "A", "start": 0}, {"artifactId": "A", "start": 4, "end": 4},
                     {"artifactId": "", "start": 0, "end": 1}):
            n = syn()
            n["origin"]["sourceSpans"] = [span]
            with self.assertRaises(IRError):
                IRStore().add(n)
            self.assertIn("origin.sourceSpans[0]", paths({**copy.deepcopy(SAMPLES[0]), "origin": {**ORIGIN, "sourceSpans": [span]}}))

    def test_span_missing_start_or_end_is_rejected_by_record_check(self):
        record = variant(origin={**GOOD["origin"], "sourceSpans": [{"artifactId": "A"}]})
        self.assertEqual(rules(record), {"IR-FORM"})

    def test_analysis_quality_is_required(self):
        n = syn()
        del n["quality"]
        with self.assertRaises(IRError):
            IRStore().add(n)


class EvidenceTest(unittest.TestCase):
    OBS = {"command": "vsim -c tb", "input": "sha256:abc", "result": "pass"}

    def test_evidence_needs_command_input_and_result(self):
        with self.assertRaises(IRError):
            IRStore().add(syn("e1", layer="evidence"))
        for key in ("command", "input", "result"):
            obs = dict(self.OBS, **{key: ""})
            with self.assertRaises(IRError):
                IRStore().add(syn("e1", layer="evidence", observation=obs))
        s = IRStore()
        s.add(syn("e1", layer="evidence", observation=dict(self.OBS)))
        self.assertEqual(s.get("evidence", "e1")["observation"], self.OBS)

    def test_validate_node_and_record_check_observation(self):
        node = dict(copy.deepcopy(SAMPLES[0]), layer="evidence")
        self.assertIn("observation", paths(node))
        self.assertEqual(ir.validate_node(dict(node, observation=dict(self.OBS))), [])
        self.assertIn("observation", paths(dict(SAMPLES[0], observation=dict(self.OBS))))
        self.assertEqual(rules(variant(layer="evidence")), {"IR-EVIDENCE"})
        self.assertEqual(rules(variant(layer="evidence", observation=dict(self.OBS))), set())


class TraceRefTest(unittest.TestCase):
    def test_trace_basis_must_name_existing_trace(self):
        s = IRStore(traces={"T1"})
        s.add(intent())
        s.add(syn())
        s.add_mapping({"id": "m1", "fromRef": ref("intent", "u1"), "toRef": ref("syntax", "u1"),
                       "basis": "trace", "traceRef": "T1"})
        with self.assertRaises(IRError):
            s.add_mapping({"id": "m2", "fromRef": ref("intent", "u1"), "toRef": ref("syntax", "u1"),
                           "basis": "trace", "traceRef": "NO-SUCH-TRACE"})
        no_trace = IRStore()
        no_trace.add(intent())
        no_trace.add(syn())
        with self.assertRaises(IRError):
            no_trace.add_mapping({"id": "m3", "fromRef": ref("intent", "u1"), "toRef": ref("syntax", "u1"),
                                  "basis": "trace", "traceRef": "T1"})


class DigestTest(unittest.TestCase):
    def test_placeholder_digest_rejected(self):
        for digest in ("none", "d", "ABC", ""):
            n = syn()
            n["origin"]["inputDigest"] = digest
            with self.assertRaises(IRError):
                IRStore().add(n)

    def test_generated_and_connected_nodes_carry_real_digest(self):
        out = ir.connect("a", "b", 8, 8, snapshot_id="S1", profile_id="P1", reason="t")["connection"]
        self.assertRegex(out["origin"]["inputDigest"], r"^[a-f0-9]{64}$")
        IRStore().add(out)
        gen = ir.make_node("Signal", [], "gen", snapshotId="s", profileId="p")
        self.assertRegex(gen["origin"]["inputDigest"], r"^[a-f0-9]{64}$")
        IRStore().add(dict(gen, quality="complete", diagnosticRefs=[]))


class TypeUnitDomainTest(unittest.TestCase):
    def test_unit_and_domain_are_explicit(self):
        self.assertEqual(ir.validate_node(bits("a")), [])
        self.assertEqual(ir.validate_node({**bits("a"), "unit": "ns", "domain": "clk"}), [])
        self.assertIn("unit", paths({**bits("a"), "unit": ""}))
        self.assertIn("domain", paths({**bits("a"), "domain": "  "}))
        self.assertIn("domain", paths({k: v for k, v in bits("a").items() if k != "domain"}))


class TypeParameterTest(unittest.TestCase):
    def test_ref_needs_a_known_target_kind(self):
        t = {**bits("a"), "typeKind": "Ref", "refKind": "Port"}
        self.assertEqual(ir.validate_node(t), [])
        self.assertIn("refKind", paths({**t, "refKind": "Nope"}))
        self.assertIn("refKind", paths({k: v for k, v in t.items() if k != "refKind"}))
        self.assertIn("refKind", paths({**bits("a"), "refKind": "Port"}))

    def test_record_fields_are_typed_and_distinguish_required(self):
        fields = [{"name": "en", "typeRef": "t1", "required": True}, {"name": "data", "typeRef": "t2", "required": False}]
        r = {**bits("a"), "typeKind": "Record", "fields": fields}
        self.assertEqual(ir.validate_node(r), [])
        self.assertIn("fields", paths({**r, "fields": "en"}))
        self.assertIn("fields", paths({**r, "fields": [{"name": "", "typeRef": "t1", "required": True}]}))
        self.assertIn("fields", paths({**r, "fields": [{"name": "x", "typeRef": "bad id!", "required": True}]}))
        self.assertIn("fields", paths({**r, "fields": [{"name": "x", "typeRef": "t1", "required": "yes"}]}))
        self.assertIn("fields", paths({**r, "fields": fields + [{"name": "en", "typeRef": "t1", "required": True}]}))
        self.assertIn("fields", paths({**bits("a"), "fields": fields}))

    def test_quantity_unit_follows_the_listed_units_and_prefixes(self):
        q = {**bits("a"), "typeKind": "Quantity"}
        for unit in ("Hz", "kHz", "ms", "ns", "bit", "Mbyte", "mm2", "cycle", None):
            self.assertEqual(ir.validate_node({**q, "unit": unit}), [], unit)
        for unit in ("furlong", "", "kmm2", "kcycle", "nHz2"):
            self.assertIn("unit", paths({**q, "unit": unit}), unit)
        self.assertEqual(ir.validate_node({**bits("a"), "unit": "ns"}), [])


class AssignmentExprTest(unittest.TestCase):
    def assignment(self, **kw):
        n = syn("a1", kind="Assignment", targetRef="sg1", exprRef="x", guardRefs=[], updatePhase="nba",
                processRef="pr1")
        n.update(kw)
        return n

    def test_expr_ref_must_be_an_id_in_both_checkers(self):
        self.assertEqual(ir.validate_node(self.assignment()), [])
        for bad in (None, 123, ""):
            self.assertIn("exprRef", paths(self.assignment(exprRef=bad)), repr(bad))
            self.assertTrue(ir.check_format(self.assignment(exprRef=bad), "s1", "p1"), repr(bad))
        self.assertEqual(ir.check_format(self.assignment(), "s1", "p1"), [])


class DesignUnitRefTest(unittest.TestCase):
    def test_declaration_refs_elements_must_be_ids(self):
        du = syn("u1", kind="DesignUnit", name="m", unitKind="module", declarationRefs=[123, None],
                 parameterRefs=[], portRefs=[])
        self.assertIn("declarationRefs", paths(du))
        self.assertTrue(ir.check_format(du, "s1", "p1"))
        self.assertEqual(ir.validate_node({**du, "declarationRefs": ["d1"]}), [])


class ManualCaseCarryTest(unittest.TestCase):
    def test_initial_source_and_profile_are_kept(self):
        data = json.loads(CASES.read_text(encoding="utf8"))
        nodes = ir.load_manual_cases(CASES)
        for raw, n in zip(data["cases"], nodes):
            self.assertEqual(n["initial"], raw.get("initial"))
            self.assertEqual(n["source"], data["source"])
            self.assertEqual(n["profile"], data["profile"])
        self.assertEqual(nodes[0]["initial"], "Full (8)")


def pipeline_type(**kw):
    node = {"id": "t1", "kind": "Type", "layer": "syntax", "snapshotId": "S", "profileId": "P",
            "quality": "complete", "diagnosticRefs": [],
            "origin": {"adapter": "a", "version": "1", "inputDigest": "b" * 64,
                       "sourceSpans": [{"artifactId": "A", "start": 0, "end": 4}]},
            "typeKind": "Bits", "widthState": "known", "width": "8", "signedness": "unsigned",
            "logicStates": "4-state", "dimensions": {"packed": [{"left": 7, "right": 0}], "unpacked": []},
            "unit": None, "domain": None}
    node.update(kw)
    return node


class PipelineFormatTest(unittest.TestCase):
    def check(self, node):
        return ir.check_format(node, "S", "P")

    def test_well_formed_type_passes(self):
        self.assertEqual(self.check(pipeline_type()), [])

    def test_known_width_must_be_positive_and_match_dimensions(self):
        self.assertTrue(self.check(pipeline_type(width="0")))
        self.assertTrue(self.check(pipeline_type(width="4")))
        self.assertEqual(self.check(pipeline_type(width="8")), [])

    def test_known_width_without_packed_dimensions_is_rejected_by_both_checkers(self):
        scalar = pipeline_type(dimensions={"packed": [], "unpacked": []})
        self.assertTrue(self.check(scalar))
        self.assertIn("width", paths(scalar))

    def test_format_and_validate_node_agree_on_type_parameters(self):
        for node in (pipeline_type(typeKind="Quantity", unit="furlong"),
                     pipeline_type(typeKind="Ref"),
                     pipeline_type(typeKind="Record", fields=[{"name": "a", "typeRef": "t1", "required": True},
                                                              {"name": "a", "typeRef": "t1", "required": True}])):
            self.assertTrue(self.check(node))
            self.assertTrue(ir.validate_node(node))

    def test_signedness_is_an_enum(self):
        self.assertTrue(self.check(pipeline_type(signedness="maybe")))

    def test_origin_must_be_complete(self):
        self.assertTrue(self.check(pipeline_type(origin={})))
        self.assertTrue(self.check(pipeline_type(origin={"adapter": "a", "version": "", "inputDigest": "b" * 64,
                                                        "sourceSpans": []})))


def ir_nodes(**unit_changes):
    unit = node("DesignUnit", "u1", name="m", unitKind="module", declarationRefs=[], parameterRefs=[], portRefs=["p1"])
    unit.update(unit_changes)
    return [bits("t1"), unit,
            node("Port", "p1", ownerRef="u1", name="a", direction="input", typeRef="t1", domainRefs=[]),
            node("Signal", "s1x", ownerRef="u1", name="w", typeRef="t1", storageKind="net")]


def conn(**changes):
    seg = {"sourceEndpointId": "e1", "targetEndpointId": "e2", "sourceLsbOffset": 0, "targetLsbOffset": 0,
           "length": 4, "order": "forward"}
    n = node("Connection", "c1", sourceEndpoints=["e1"], targetEndpoints=["e2"], bitMapping=[seg],
             conversion={"kind": "sign_extend", "sourceWidth": "4", "targetWidth": "8"},
             sourceSpans=[{"artifactId": "A", "start": 0, "end": 4}])
    n.update(changes)
    return n


class ReferenceKindTest(unittest.TestCase):
    def test_graph_refs_must_name_the_kind_their_field_requires(self):
        self.assertEqual(ir.validate_graph(ir_nodes())["isolated"], {})
        isolated = ir.validate_graph(ir_nodes(portRefs=["s1x"]))["isolated"]
        self.assertIn("portRefs refers to a Signal", isolated[("elaborated", "u1")][0][1])
        nodes = ir_nodes()
        nodes[2]["ownerRef"] = "t1"
        self.assertIn("ownerRef refers to a Type", str(ir.validate_graph(nodes)["isolated"][("elaborated", "p1")]))

    def test_pipeline_check_node_reports_wrong_kind(self):
        nodes = {n["id"]: n for n in ir_nodes(portRefs=["s1x"])}
        self.assertIn("IR-REF-KIND", [d.code for d in ir.check_node(nodes["u1"], nodes, {})])
        clean = {n["id"]: n for n in ir_nodes()}
        self.assertNotIn("IR-REF-KIND", [d.code for d in ir.check_node(clean["u1"], clean, {})])


class ConnectionConversionTest(unittest.TestCase):
    def test_well_formed_connection_passes(self):
        self.assertEqual(ir.validate_node(conn()), [])
        self.assertEqual(ir.check_format(conn(), "s1", "p1"), [])

    def test_conversion_kind_must_match_the_widths(self):
        for kind, source, target in (("none", "4", "8"), ("zero_extend", "8", "4"), ("truncate", "4", "8")):
            changed = conn(conversion={"kind": kind, "sourceWidth": source, "targetWidth": target})
            self.assertTrue(ir.validate_node(changed), (kind, source, target))
            self.assertTrue(ir.check_format(changed, "s1", "p1"), (kind, source, target))
        self.assertEqual(ir.validate_node(conn(conversion={"kind": "cast", "sourceWidth": "8", "targetWidth": "4"})), [])

    def test_segment_must_fit_both_widths(self):
        seg = {"sourceEndpointId": "e1", "targetEndpointId": "e2", "sourceLsbOffset": 0, "targetLsbOffset": 6,
               "length": 4, "order": "forward"}
        self.assertIn("bitMapping[0].length", paths(conn(bitMapping=[seg])))
        seg["targetLsbOffset"], seg["sourceLsbOffset"] = 0, 2
        self.assertIn("bitMapping[0].length", paths(conn(bitMapping=[seg])))

    def test_source_spans_are_checked_element_by_element(self):
        self.assertIn("sourceSpans[0]", paths(conn(sourceSpans=[{"artifactId": "", "start": 0, "end": 4}])))
        self.assertIn("sourceSpans", paths(conn(sourceSpans="A:0-4")))


class FormatRulesTest(unittest.TestCase):
    def test_unit_and_port_names_must_be_non_empty(self):
        self.assertEqual(ir.check_format(ir_nodes()[1], "s1", "p1"), [])
        self.assertIn("name must be non-empty", ir.check_format(ir_nodes(name="")[1], "s1", "p1"))

    def test_operation_must_be_intent_and_instance_must_not_be_intent(self):
        op = node("Operation", "o1", phaseRefs=[], resourceRefs=[], guardRefs=[], effectRefs=[], layer="syntax")
        self.assertIn("Operation derives from specification intent", ir.check_format(op, "s1", "p1"))
        inst = node("Instance", "i1", layer="intent", parentRef=None, pathSegments=["top"],
                    parameterBindings={}, unresolvedReason="none")
        self.assertIn("Instance is an elaborated result and cannot be intent", ir.check_format(inst, "s1", "p1"))

    def test_quarantined_origin_does_not_reach_snapshot(self):
        snap = ir.build_snapshot([pipeline_type(), pipeline_type(id="t2", origin={})], "S", "P")
        self.assertIn("t2", snap["quarantined"])
        self.assertNotIn("t2", snap["nodes"])
        self.assertIn("t1", snap["nodes"])


if __name__ == "__main__":
    unittest.main()
