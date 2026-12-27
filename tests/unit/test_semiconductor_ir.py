"""Tests for docs/89 8.4 connection/dependency helpers and the 8.5 IR check/index/update pipeline (IR-D01..D08)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import semiconductor_ir as ir

S, P = "snap1", "prof1"
ART = {"a.sv": {"length": 1000}}


def base(nid, kind, **fields):
    node = {"id": nid, "kind": kind, "layer": "elaborated", "snapshotId": S, "profileId": P,
            "origin": {"adapter": "t", "version": "1", "inputDigest": "a" * 64,
                       "sourceSpans": [{"artifactId": "a.sv", "start": 0, "end": 10}]},
            "quality": "complete", "diagnosticRefs": []}
    node.update(fields)
    return node


def vtype(nid, left, right, **kw):
    fields = {"typeKind": "Bits", "widthState": "known", "signedness": "unsigned", "logicStates": "4-state",
              "dimensions": {"packed": [{"left": left, "right": right}], "unpacked": []}, "width": str(abs(left - right) + 1),
              "unit": None, "domain": None}
    fields.update(kw)
    return base(nid, "Type", **fields)


def unit(nid="U", ports=(), params=()):
    return base(nid, "DesignUnit", name="m", unitKind="module", declarationRefs=[], parameterRefs=list(params),
                portRefs=list(ports))


def inst(nid, parent=None, definition="U", **kw):
    f = dict(parentRef=parent, pathSegments=[nid], parameterBindings={})
    if definition:
        f["definitionRef"] = definition
    f.update(kw)
    return base(nid, "Instance", **f)


def port(nid, owner, type_ref, direction="input"):
    return base(nid, "Port", ownerRef=owner, name=nid, direction=direction, typeRef=type_ref, domainRefs=[])


def signal(nid, owner, type_ref):
    return base(nid, "Signal", ownerRef=owner, name=nid, typeRef=type_ref, storageKind="net")


def endpoint(nid, target, sel=None, instance=None):
    return base(nid, "Endpoint", instanceRef=instance, portOrSignalRef=target, selection=sel or {"kind": "whole"})


def conn(nid, src, dst):
    return base(nid, "Connection", sourceEndpoints=src, targetEndpoints=dst, bitMapping=[],
                conversion={"kind": "none", "sourceWidth": None, "targetWidth": None},
                sourceSpans=[{"artifactId": "a.sv", "start": 1, "end": 2}])


def assign(nid, target, expr, guards=()):
    return base(nid, "Assignment", targetRef=target, exprRef=expr, guardRefs=list(guards),
                updatePhase="continuous", processRef=None)


def build(nodes):
    return ir.build_snapshot(nodes, S, P, ART)


class GraphIsolationTest(unittest.TestCase):
    def test_declaration_ref_stays_inside_snapshot(self):
        other = dict(unit("s0"), snapshotId="snap2")
        result = ir.validate_graph([dict(unit("U"), declarationRefs=["s0"]), other])
        self.assertIn(("elaborated", "U"), result["isolated"])
        self.assertTrue(any("crosses snapshot" in m for _, m in result["isolated"][("elaborated", "U")]))
        same = ir.validate_graph([dict(unit("U"), declarationRefs=["s0"]), unit("s0")])
        self.assertEqual(sorted(same["valid"]), [("elaborated", "U"), ("elaborated", "s0")])

    def test_duplicate_definition_isolates_instances_transitively(self):
        result = ir.validate_graph([unit("U"), unit("U"), inst("I"), inst("J", parent="I")])
        self.assertNotIn(("elaborated", "U"), result["valid"])
        self.assertNotIn(("elaborated", "I"), result["valid"])
        self.assertNotIn(("elaborated", "J"), result["valid"])
        self.assertIn(("elaborated", "J"), result["isolated"])


def codes(snap, nid=None):
    return {d["code"] for d in snap["diagnostics"] if nid is None or d["nodeId"] == nid}


class FormatTest(unittest.TestCase):
    def test_parser_output_with_approval_flag_is_quarantined(self):
        s = build([dict(unit("U"), approved=True)])
        self.assertIn("U", s["quarantined"])
        self.assertNotIn("U", s["nodes"])

    def test_origin_without_version_or_digest_is_quarantined(self):
        for field in ("version", "inputDigest"):
            node = unit("U")
            del node["origin"][field]
            self.assertIn("U", build([node])["quarantined"])

    def test_reduced_quality_gets_diagnostic_reference(self):
        s = build([dict(unit("U"), quality="partial")])
        self.assertEqual(s["nodes"]["U"]["quality"], "partial")
        self.assertTrue(s["nodes"]["U"]["diagnosticRefs"])
        self.assertTrue(set(s["nodes"]["U"]["diagnosticRefs"]) <= {d["id"] for d in s["diagnostics"]})

    def test_unknown_input_diagnostic_ref_is_unresolved(self):
        s = build([dict(unit("U"), diagnosticRefs=["nope"])])
        self.assertEqual(s["nodes"]["U"]["quality"], "unresolved")
        self.assertIn("IR-DIAGREF", {d["code"] for d in s["diagnostics"]})

    def test_complete_node_has_no_diagnostic_reference(self):
        s = build([unit("U")])
        self.assertEqual(s["nodes"]["U"]["quality"], "complete")
        self.assertFalse(s["nodes"]["U"]["diagnosticRefs"])

    def test_invalid_node_is_quarantined_and_others_kept(self):
        bad = base("X", "Port", ownerRef="U", name="x", direction="sideways", typeRef="T", domainRefs=[])
        missing = base("Y", "Signal", ownerRef="U", name="y", typeRef="T")
        s = build([vtype("T", 7, 0), bad, missing, {"id": "Z", "kind": "Nope"}, "junk"])
        self.assertEqual(set(s["quarantined"]), {"X", "Y", "Z", "None"})
        self.assertIn("T", s["nodes"])
        self.assertEqual(s["quality"], "partial")

    def test_other_snapshot_or_profile_is_rejected(self):
        node = vtype("T", 7, 0)
        node["snapshotId"] = "other"
        self.assertIn("T", build([node])["quarantined"])
        node = vtype("T", 7, 0)
        node["profileId"] = "other"
        self.assertIn("T", build([node])["quarantined"])

    def test_duplicate_ids_are_quarantined(self):
        s = build([vtype("T", 7, 0), vtype("T", 3, 0)])
        self.assertIn("T", s["quarantined"])
        self.assertNotIn("T", s["nodes"])

    def test_dangling_reference_is_unresolved_not_dropped(self):
        s = build([unit("U"), port("P1", "U", "NOPE")])
        self.assertEqual(s["nodes"]["P1"]["quality"], "unresolved")
        self.assertIn("IR-REF", codes(s, "P1"))

    def test_clean_input_is_complete(self):
        s = build([unit("U", ports=["P1"]), vtype("T", 7, 0), port("P1", "U", "T")])
        self.assertEqual((s["quality"], s["affectedScope"], len(s["diagnostics"])), ("complete", (), 0))

    def test_dependency_kind_must_be_valid(self):
        d = base("D", "Dependency", fromRef="A", toRef="B", dependencyKind="bogus", certainty=None, guardRefs=[])
        self.assertIn("D", build([d])["quarantined"])


class HierarchyTest(unittest.TestCase):
    def test_parent_cycle_rejected_and_descendants_too(self):
        s = build([unit("U"), inst("A", "B"), inst("B", "A"), inst("C", "A"), inst("R")])
        self.assertEqual(set(s["quarantined"]), {"A", "B", "C"})
        self.assertIn("R", s["nodes"])
        self.assertIn("IR-HIER-CYCLE", codes(s))

    def test_self_parent_is_cycle(self):
        self.assertIn("A", build([unit("U"), inst("A", "A")])["quarantined"])

    def test_unresolved_definition_needs_reason_and_is_unresolved(self):
        s = build([inst("I", definition=None, unresolvedReason="blackbox")])
        self.assertEqual(s["nodes"]["I"]["quality"], "unresolved")
        self.assertIn("I", build([inst("I", definition=None)])["quarantined"])

    def test_definition_must_be_design_unit_and_bindings_declared(self):
        p = base("PA", "Signal", ownerRef="U", name="W", typeRef="T", storageKind="parameter")
        ok = inst("I1", parameterBindings={"W": 8})
        bad = inst("I2", parameterBindings={"Q": 1})
        wrong = inst("I3", definition="T")
        s = build([unit("U", params=["PA"]), p, vtype("T", 7, 0), ok, bad, wrong])
        self.assertEqual(codes(s, "I1"), set())
        self.assertIn("IR-PARAM", codes(s, "I2"))
        self.assertIn("IR-DEF", codes(s, "I3"))

    def test_shared_definition_instances_keep_their_own_widths(self):  # IR-D01
        nodes = [unit("U", ports=["P1"]), vtype("T8", 7, 0), vtype("T16", 15, 0), port("P1", "U", "T8"),
                 inst("I1"), inst("I2"), signal("S1", "I1", "T8"), signal("S2", "I2", "T16")]
        s = build(nodes)
        self.assertEqual(s["indexes"]["definitionToInstances"]["U"], ("I1", "I2"))
        self.assertEqual(s["indexes"]["instanceToPorts"]["I1"], ("P1",))
        self.assertEqual(s["indexes"]["instanceToPorts"]["I2"], ("P1",))
        self.assertEqual(s["nodes"]["S1"]["typeRef"], "T8")
        self.assertEqual(s["nodes"]["S2"]["typeRef"], "T16")


class TypeTest(unittest.TestCase):
    def test_known_width_must_match_dimensions(self):
        self.assertEqual(build([vtype("T", 7, 0, width="8")])["quarantined"], {})
        self.assertEqual(build([vtype("T", 0, 7, width="8")])["quarantined"], {})
        self.assertIn("T", build([vtype("T", 7, 0, width="0")])["quarantined"])
        self.assertIn("T", build([vtype("T", 7, 0, width="9")])["quarantined"])

    def test_multi_packed_dimension_product(self):
        self.assertEqual(ir.packed_width([{"left": 3, "right": 0}, {"left": 0, "right": 1}]), 8)

    def test_blackbox_unknown_width_is_never_zero(self):  # IR-D06
        t = base("T", "Type", typeKind="Bits", widthState="unknown", signedness="unsigned", logicStates="4-state",
                 dimensions={"packed": [], "unpacked": []}, width=None, widthReason="blackbox")
        zero = dict(t, id="Z", width="0")
        noreason = dict(t, id="N")
        del noreason["widthReason"]
        s = build([t, zero, noreason, unit("U"), port("P1", "U", "T")])
        self.assertEqual(set(s["quarantined"]), {"Z", "N"})
        self.assertIsNone(s["nodes"]["T"]["width"])
        self.assertEqual(s["nodes"]["P1"]["quality"], "partial")
        self.assertIn("IR-TYPE-WIDTH", codes(s, "P1"))

    def test_unsupported_width_keeps_unsupported_quality(self):
        t = base("T", "Type", typeKind="Unknown", widthState="unsupported", signedness="unsigned", logicStates="4-state",
                 dimensions={"packed": [], "unpacked": []}, width=None, widthReason="unpacked union",
                 quality="unsupported", diagnosticRefs=[])
        self.assertEqual(build([t])["nodes"]["T"]["quality"], "unsupported")

    def test_unpacked_dimension_needs_count_and_direction(self):
        t = vtype("T", 7, 0)
        t["dimensions"]["unpacked"] = [{"count": 0, "direction": "ascending"}]
        self.assertIn("T", build([t])["quarantined"])


class EndpointTest(unittest.TestCase):
    def setUp(self):
        self.pre = [unit("U"), vtype("T", 7, 0), signal("S", "U", "T")]

    def ep(self, sel):
        return build(self.pre + [endpoint("E", "S", sel)])

    def test_slice_in_and_out_of_range(self):
        self.assertEqual(codes(self.ep({"kind": "packed_slice", "left": 3, "right": 0}), "E"), set())
        s = self.ep({"kind": "packed_slice", "left": 8, "right": 0})
        self.assertIn("IR-SLICE", codes(s, "E"))
        self.assertEqual(s["nodes"]["E"]["quality"], "unresolved")

    def test_malformed_selection_quarantined(self):
        self.assertIn("E", self.ep({"kind": "packed_slice", "left": 1})["quarantined"])
        self.assertIn("E", self.ep({"kind": "dynamic"})["quarantined"])
        self.assertIn("E", self.ep({"kind": "weird"})["quarantined"])

    def test_dynamic_select_range_checked_when_decidable(self):
        self.assertEqual(codes(self.ep({"kind": "dynamic", "certainty": "conservative", "low": 0, "high": 7}), "E"), set())
        self.assertIn("IR-SLICE", codes(self.ep({"kind": "dynamic", "certainty": "unknown", "low": 0, "high": 9}), "E"))

    def test_unpacked_index(self):
        t = vtype("T", 7, 0)
        t["dimensions"]["unpacked"] = [{"count": 4, "direction": "ascending"}]
        mk = lambda i: build([unit("U"), t, signal("S", "U", "T"), endpoint("E", "S", {"kind": "unpacked_index", "index": i})])
        self.assertEqual(codes(mk(3), "E"), set())
        self.assertIn("IR-SLICE", codes(mk(4), "E"))

    def test_undecidable_bounds_are_not_rejected(self):
        t = base("T", "Type", typeKind="Bits", widthState="unknown", signedness="unsigned", logicStates="4-state",
                 dimensions={"packed": [], "unpacked": []}, widthReason="param")
        s = build([unit("U"), t, signal("S", "U", "T"),
                   endpoint("E", "S", {"kind": "packed_slice", "left": 99, "right": 0})])
        self.assertNotIn("IR-SLICE", codes(s))

    def test_endpoint_target_kind(self):
        s = build(self.pre + [endpoint("E", "U")])
        self.assertIn("IR-ENDPOINT", codes(s, "E"))

    def test_index_normalisation_for_descending_and_ascending(self):  # IR-D02
        self.assertEqual(ir.normalize_slice(7, 0, 3, 0), {"lsbOffset": 0, "length": 4, "order": "forward",
                                                          "declaredLeft": 3, "declaredRight": 0})
        asc = ir.normalize_slice(0, 7, 0, 3)
        self.assertEqual((asc["lsbOffset"], asc["length"], asc["order"]), (4, 4, "forward"))
        self.assertEqual(ir.normalize_slice(7, 0, 0, 3)["order"], "reverse")


class DependencyTest(unittest.TestCase):
    def pre(self):
        return [unit("U"), vtype("T", 7, 0), signal("A", "U", "T"), signal("B", "U", "T"), signal("C", "U", "T"),
                endpoint("EA", "A"), endpoint("EB", "B"), endpoint("EC", "C")]

    def test_connection_and_assignment_edges_and_indexes(self):
        s = build(self.pre() + [conn("K", ["EA"], ["EB"]), assign("AS", "EC", "EB", guards=["EA"])])
        deps = {tuple(d[:3]) for d in s["dependencies"]}
        self.assertEqual(deps, {("A", "B", "connect"), ("B", "C", "data"), ("A", "C", "control")})
        self.assertEqual(s["indexes"]["signalToDrivers"]["C"], ("AS",))
        self.assertEqual(s["indexes"]["signalToLoads"]["A"], ("AS", "K"))

    def test_opaque_expression_is_unknown_not_invented(self):
        s = build(self.pre() + [assign("AS", "EC", "U")])
        self.assertEqual(s["dependencies"], ())
        self.assertIn("IR-DEP-OPAQUE", codes(s, "AS"))
        self.assertEqual(s["nodes"]["AS"]["quality"], "partial")

    def test_dynamic_index_is_conservative(self):  # IR-D04
        dyn = endpoint("ED", "A", {"kind": "dynamic", "certainty": "conservative", "low": 0, "high": 7})
        s = build(self.pre() + [dyn, conn("K", ["ED"], ["EB"])])
        self.assertEqual(s["dependencies"][0][3], "conservative")
        dyn = endpoint("ED", "A", {"kind": "dynamic", "certainty": "unknown"})
        s = build(self.pre() + [dyn, conn("K", ["ED"], ["EB"])])
        self.assertEqual(s["dependencies"][0][3], "unknown")

    def test_instance_scoped_endpoints_stay_distinct(self):
        s = build([unit("U"), vtype("T", 7, 0), port("P", "U", "T"), inst("I1"), inst("I2"),
                   endpoint("E1", "P", instance="I1"), endpoint("E2", "P", instance="I2"),
                   conn("K", ["E1"], ["E2"])])
        self.assertEqual([d[:2] for d in s["dependencies"]], [("I1/P", "I2/P")])

    def test_signal_cycle_is_kept_as_scc_and_traversal_terminates(self):  # IR-D05
        s = build(self.pre() + [conn("K1", ["EA"], ["EB"]), conn("K2", ["EB"], ["EC"]), conn("K3", ["EC"], ["EA"]),
                                conn("K4", ["EA"], ["EA"])])
        self.assertEqual(s["dependencyCycles"], (("A", "B", "C"),))
        self.assertEqual(ir.reachable(s, "A"), ["A", "B", "C"])
        self.assertIn("IR-DEP-CYCLE", codes(s))
        self.assertEqual(s["quality"], "partial" if s["affectedScope"] else "complete")

    def test_self_loop_alone_is_cycle(self):
        self.assertEqual(ir.find_sccs([("x", "x", "data", None, "n")]), [["x"]])

    def test_long_chain_does_not_recurse(self):
        edges = [("n%d" % i, "n%d" % (i + 1), "data", None, "v") for i in range(5000)]
        self.assertEqual(ir.find_sccs(edges), [])
        self.assertEqual(ir.find_sccs(edges + [("n5000", "n0", "data", None, "v")])[0][0], "n0")


class SpanTest(unittest.TestCase):
    def test_missing_span_is_flagged_and_generated_node_is_explicit(self):  # IR-D07
        plain = base("N1", "Signal", ownerRef="U", name="n", typeRef="T", storageKind="net")
        plain["origin"] = {"adapter": "t", "version": "1", "inputDigest": "b" * 64}
        gen = base("N2", "Signal", ownerRef="U", name="g", typeRef="T", storageKind="net")
        gen["origin"] = {"adapter": "t", "version": "1", "inputDigest": "b" * 64, "sourceSpans": [],
                         "generated": True, "generatedReason": "genvar expansion"}
        s = build([unit("U"), vtype("T", 7, 0), plain, gen])
        self.assertIn("IR-SPAN", codes(s, "N1"))
        self.assertEqual(s["nodes"]["N1"]["quality"], "partial")
        self.assertEqual(codes(s, "N2"), set())
        self.assertEqual(s["generatedNodes"], ("N2",))

    def test_span_checked_against_artifact(self):
        def with_span(span):
            n = vtype("T", 7, 0)
            n["origin"]["sourceSpans"] = [span]
            return build([n])
        self.assertEqual(codes(with_span({"artifactId": "a.sv", "start": 0, "end": 1000})), set())
        for span in ({"artifactId": "a.sv", "start": 0, "end": 1001}, {"artifactId": "zz", "start": 0, "end": 1},
                     {"artifactId": "a.sv", "start": 5, "end": 2}, {"artifactId": "a.sv"}):
            self.assertIn("IR-SPAN", codes(with_span(span)), span)

    def test_artifact_and_span_reverse_index(self):
        s = build([unit("U"), vtype("T", 7, 0)])
        self.assertEqual(s["indexes"]["artifactToNodes"]["a.sv"], ("T", "U"))
        self.assertEqual(s["indexes"]["spanToNodes"]["a.sv:0-10"], ("T", "U"))

    def test_intent_layer_needs_no_span(self):
        n = base("T", "Type", layer="intent", typeKind="Bits", widthState="known", signedness="unsigned",
                 logicStates="4-state", width="2", dimensions={"packed": [{"left": 1, "right": 0}], "unpacked": []})
        n["origin"] = {"adapter": "manual"}
        self.assertEqual(build([n])["quality"], "complete")


class PartialScopeTest(unittest.TestCase):
    def test_affected_scope_includes_referrers(self):
        s = build([unit("U"), port("P1", "U", "MISSING"), signal("S1", "P1", "MISSING"), vtype("T", 1, 0)])
        scope = [d for d in s["diagnostics"] if d["nodeId"] == "P1"][0]["affectedScope"]
        self.assertEqual(scope, ("P1", "S1"))
        self.assertEqual(s["quality"], "partial")
        self.assertNotIn("T", s["affectedScope"])


class SnapshotTest(unittest.TestCase):
    def test_snapshot_is_read_only_and_input_is_copied(self):
        raw = [unit("U")]
        s = build(raw)
        raw[0]["name"] = "changed"
        self.assertEqual(s["nodes"]["U"]["name"], "m")
        with self.assertRaises(TypeError):
            s["nodes"]["U"]["name"] = "x"
        with self.assertRaises(TypeError):
            s["nodes"]["V"] = {}

    def test_atomic_publish_keeps_old_on_failure(self):
        store = ir.SnapshotStore()
        first = store.publish(lambda: build([unit("U")]))
        with self.assertRaises(RuntimeError):
            store.publish(lambda: (_ for _ in ()).throw(RuntimeError("boom")))
        self.assertIs(store.current(), first)
        second = store.publish(lambda: ir.update_snapshot(first, [vtype("T", 1, 0)]))
        self.assertIs(store.current(), second)
        self.assertNotIn("T", first["nodes"])  # old snapshot unchanged

    def test_incremental_matches_full(self):  # IR-D08
        pre = [unit("U", ports=["P1"]), vtype("T", 7, 0), port("P1", "U", "T"), inst("I1"), inst("I2"),
               signal("A", "U", "T"), endpoint("EA", "A"), endpoint("EB", "P1"), conn("K", ["EA"], ["EB"])]
        old = build(pre)
        steps = [
            dict(upsert=[vtype("T", 15, 8)]),
            dict(upsert=[inst("I1", "I2"), inst("I2", "I1")]),
            dict(remove=["T"]),
            dict(upsert=[vtype("T", 3, 0), port("P2", "U", "T")], remove=["K"]),
            dict(upsert=[signal("A", "U", "T")]),
            dict(upsert=[dict(vtype("T", 3, 0), id="T")] * 2),
            dict(upsert=[inst("I1", "I1")]),
        ]
        for step in steps:
            new = ir.update_snapshot(old, verify=True, **step)
            full = build(new._raw)
            self.assertEqual(new.digest, full.digest, step)
            self.assertEqual(new["diagnostics"], full["diagnostics"])
            old = new

    def test_incremental_reuses_unaffected_node_checks(self):
        old = build([unit("U"), vtype("T", 7, 0), vtype("T2", 3, 0), port("P1", "U", "T"), port("P2", "U", "T2")])
        new = ir.update_snapshot(old, [vtype("T", 15, 0)])
        self.assertIs(new._cache["checks"]["P2"], old._cache["checks"]["P2"])
        self.assertIsNot(new._cache["checks"]["P1"], old._cache["checks"]["P1"])

    def test_verification_detects_divergence(self):
        old = build([unit("U")])
        original = ir._analyse

        def skewed(*a, **k):
            body, cache = original(*a, **k)
            if len(a) > 5:
                body["quality"] = "bogus"
            return body, cache
        ir._analyse = skewed
        try:
            with self.assertRaises(AssertionError):
                ir.update_snapshot(old, [vtype("T", 1, 0)])
        finally:
            ir._analyse = original


class ConnectionTest(unittest.TestCase):
    def test_range_round_trip_both_directions(self):
        for l, r in ((7, 0), (0, 7), (11, 4), (-2, 5)):
            rng = ir.declared_range(l, r)
            self.assertEqual(rng["width"], abs(l - r) + 1)
            for off in range(rng["width"]):
                self.assertEqual(ir.index_to_offset(rng, ir.offset_to_index(rng, off)), off)
        asc = ir.declared_range(0, 7)
        self.assertEqual(ir.index_to_offset(asc, 7), 0)
        self.assertEqual(ir.offset_to_index(asc, 7), 0)
        with self.assertRaises(ir.IRError):
            ir.index_to_offset(asc, 8)
        with self.assertRaises(ir.IRError):
            ir.index_to_offset(ir.declared_range(7, 0), -1)

    def test_segment_keeps_declared_range(self):
        seg = ir.bit_segment("a", "b", 2, 0, 3, source_range=ir.declared_range(0, 7), target_range=ir.declared_range(7, 0))
        self.assertEqual(seg["sourceDeclaredRange"], {"left": 3, "right": 5})
        self.assertEqual(seg["targetDeclaredRange"], {"left": 2, "right": 0})
        self.assertEqual(ir.validate_bit_mapping([seg]), [])

    def test_segment_errors(self):
        with self.assertRaises(ir.IRError):
            ir.bit_segment("a", "b", 0, 0, 0)
        with self.assertRaises(ir.IRError):
            ir.bit_segment("a", "b", 0, 0, 1, order="sideways")
        with self.assertRaises(ir.IRError):
            ir.bit_segment("a", "b", 6, 0, 3, source_range=ir.declared_range(7, 0))

    def test_overlap_and_missing_keys(self):
        a = ir.bit_segment("a", "t", 0, 0, 4)
        b = ir.bit_segment("b", "t", 0, 3, 2)
        self.assertEqual(ir.validate_bit_mapping([a, b])[0]["rule"], "overlap")
        self.assertEqual(ir.validate_bit_mapping([{"length": 1}])[0]["rule"], "segment")

    def test_reverse_order_pairs(self):
        seg = ir.bit_segment("a", "b", 0, 4, 3, order="reverse")
        self.assertEqual(ir.segment_bit_pairs(seg), [(2, 4), (1, 5), (0, 6)])
        self.assertEqual(ir.segment_bit_pairs(ir.bit_segment("a", "b", 1, 0, 2)), [(1, 0), (2, 1)])

    def test_conversion_keeps_widths(self):
        node = ir.conversion_node("sign_extend", "a", "b", 4, 8)
        self.assertEqual((node["sourceWidth"], node["targetWidth"], node["widthState"]), (4, 8, "known"))
        self.assertEqual(ir.conversion_node("truncate", "a", "b", 8, 4)["targetWidth"], 4)
        self.assertEqual(ir.conversion_node("cast", "a", "b", 8, 3)["widthState"], "known")

    def test_conversion_unknown_and_errors(self):
        node = ir.conversion_node("zero_extend", "a", "b", "unknown", 8)
        self.assertEqual((node["sourceWidth"], node["widthState"]), ("unknown", "unknown"))
        for args in (("zero_extend", "a", "b", 8, 4), ("truncate", "a", "b", 4, 8),
                     ("cast", "a", "b", 0, 4), ("rotate", "a", "b", 4, 4)):
            with self.assertRaises(ir.IRError):
                ir.conversion_node(*args)

    def test_dynamic_select(self):
        sel = ir.dynamic_select("x", 0, 7)
        self.assertEqual((sel["certainty"], sel["candidateRange"]["msbOffset"]), ("conservative", 7))
        self.assertIsNone(ir.dynamic_select("x", certainty="unknown")["candidateRange"])
        for kwargs in ({"candidate_lo": None}, {"candidate_lo": 5, "candidate_hi": 2}, {"certainty": "exact"}):
            with self.assertRaises(ir.IRError):
                ir.dynamic_select("x", **{"candidate_lo": 0, "candidate_hi": 1, **kwargs})

    def test_connect_without_conversion_maps_whole_width(self):
        out = ir.connect("a", "b", 8, 8, snapshot_id="S1", profile_id="P1", reason="test")
        conn = out["connection"]
        self.assertIsNone(out["conversionNode"])
        self.assertEqual(conn["conversion"], {"kind": "none", "sourceWidth": "8", "targetWidth": "8"})
        self.assertEqual(conn["bitMapping"][0]["length"], 8)
        self.assertEqual(ir.validate_node(conn), [])

    def test_connect_with_conversion_makes_separate_node_and_keeps_widths(self):
        out = ir.connect("a", "b", 4, 8, conversion="sign_extend", snapshot_id="S1", profile_id="P1", reason="test")
        conv = out["conversionNode"]
        self.assertEqual((conv["sourceWidth"], conv["targetWidth"], conv["connectionRef"]), (4, 8, out["connection"]["id"]))
        self.assertEqual(out["connection"]["conversion"], {"kind": "sign_extend", "sourceWidth": "4", "targetWidth": "8"})
        self.assertEqual(out["connection"]["bitMapping"][0]["length"], 4)
        self.assertEqual(ir.validate_node(out["connection"]), [])
        trunc = ir.connect("a", "b", 8, 3, conversion="truncate", snapshot_id="S1", profile_id="P1", reason="t")
        self.assertEqual(trunc["connection"]["bitMapping"][0]["length"], 3)

    def test_connect_does_not_guess_conversion_or_width(self):
        with self.assertRaises(ir.IRError):
            ir.connect("a", "b", 4, 8, snapshot_id="S1", profile_id="P1", reason="t")
        with self.assertRaises(ir.IRError):
            ir.connect("a", "b", 8, 4, conversion="zero_extend", snapshot_id="S1", profile_id="P1", reason="t")
        with self.assertRaises(ir.IRError):
            ir.connect("a", "b", None, 8, conversion="cast", snapshot_id="S1", profile_id="P1", reason="t")
        with self.assertRaises(ir.IRError):
            ir.connect("a", "b", 4, 4, snapshot_id="S1", profile_id="P1")
        out = ir.connect("a", "b", None, 8, conversion="cast", snapshot_id="S1", profile_id="P1", reason="t",
                         diagnostic_refs=["D1"])
        self.assertEqual((out["connection"]["bitMapping"], out["connection"]["quality"]), ([], "unresolved"))
        self.assertEqual(out["conversionNode"]["sourceWidth"], "unknown")
        self.assertEqual(ir.validate_node(out["connection"]), [])

    def test_cast_maps_no_bits_and_needs_a_diagnostic(self):
        with self.assertRaises(ir.IRError):
            ir.connect("a", "b", 8, 3, conversion="cast", snapshot_id="S1", profile_id="P1", reason="t")
        out = ir.connect("a", "b", 8, 3, conversion="cast", snapshot_id="S1", profile_id="P1", reason="t",
                         diagnostic_refs=["D1"])
        self.assertEqual((out["connection"]["bitMapping"], out["connection"]["quality"]), ([], "unresolved"))
        self.assertEqual(ir.validate_node(out["connection"]), [])
        self.assertEqual(ir.validate_node(out["conversionNode"]), [])

    def test_format_stage_rejects_non_list_bit_mapping(self):
        conn = ir.connect("a", "b", 8, 8, snapshot_id="S1", profile_id="P1", reason="t")["connection"]
        self.assertEqual(ir.check_format(conn, "S1", "P1"), [])
        self.assertTrue(ir.check_format({**conn, "bitMapping": "junk"}, "S1", "P1"))

    def test_conversion_node_round_trips_through_validation(self):
        out = ir.connect("a", "b", 4, 8, conversion="sign_extend", snapshot_id="S1", profile_id="P1", reason="t")
        conv = out["conversionNode"]
        self.assertEqual((conv["kind"], conv["layer"], conv["quality"]), ("Conversion", "elaborated", "complete"))
        self.assertEqual(ir.validate_node(conv), [])
        self.assertEqual(ir.validate_node({**conv, "sourceWidth": 8, "targetWidth": 4})[0][0], "conversion")
        self.assertTrue(ir.validate_node({**conv, "widthState": "unknown"}))
        self.assertTrue(ir.validate_node({**conv, "sourceWidth": 0}))
        self.assertTrue(ir.validate_node({**conv, "conversion": ["sign_extend"]}))

    def test_declared_range_segment_is_accepted_and_checked(self):
        seg = ir.bit_segment("a", "b", 2, 0, 3, source_range=ir.declared_range(0, 7))
        conn = ir.connect("a", "b", 8, 8, snapshot_id="S1", profile_id="P1", reason="t")["connection"]
        conn["bitMapping"] = [seg]
        conn["sourceEndpoints"], conn["targetEndpoints"] = ["a"], ["b"]
        self.assertEqual(ir.validate_node(conn), [])
        conn["bitMapping"] = [{**seg, "sourceDeclaredRange": {"left": 3, "right": 4}}]
        self.assertTrue(any(path.endswith("sourceDeclaredRange") for path, _ in ir.validate_node(conn)))
        conn["bitMapping"] = [{**seg, "sourceDeclaredRange": "3:5"}]
        self.assertTrue(ir.validate_node(conn))

    def test_bit_mapping_bad_input_gives_diagnostics_not_exceptions(self):
        base = ir.bit_segment("a", "t", 0, 0, 2)
        bad = [5, {**base, "targetLsbOffset": "0"}, {**base, "sourceLsbOffset": -1},
               {**base, "order": ["forward"]}, {**base, "targetEndpointId": ["t"]}]
        for seg in bad:
            self.assertEqual(ir.validate_bit_mapping([seg])[0]["rule"], "segment", seg)

    def test_dynamic_select_range_must_fit_width(self):
        self.assertEqual(ir.dynamic_select("x", 0, 7, width=8)["candidateRange"]["msbOffset"], 7)
        with self.assertRaises(ir.IRError):
            ir.dynamic_select("x", 0, 15, width=8)

    def test_connect_keeps_declared_range_and_round_trips_to_index(self):
        rng = ir.declared_range(0, 7)
        out = ir.connect("a", "b", 8, 8, snapshot_id="S1", profile_id="P1", reason="t",
                         source_range=rng, target_range=ir.declared_range(7, 0))
        seg = out["connection"]["bitMapping"][0]
        self.assertEqual((seg["sourceDeclaredRange"], seg["targetDeclaredRange"]),
                         ({"left": 0, "right": 7}, {"left": 7, "right": 0}))
        self.assertEqual(ir.validate_node(out["connection"]), [])
        self.assertEqual((ir.lsb_offset(0, 7, 0), ir.declared_index(0, 7, 7)), (7, 0))

    def test_declared_range_narrower_than_segment_is_rejected(self):
        with self.assertRaises(ir.IRError):
            ir.connect("a", "b", 8, 8, snapshot_id="S1", profile_id="P1", reason="t",
                       source_range=ir.declared_range(0, 3))

    def test_overlapping_target_bits_are_rejected_on_validation_and_format(self):
        conn = ir.connect("a", "b", 8, 8, snapshot_id="S1", profile_id="P1", reason="t")["connection"]
        conn["bitMapping"] = [ir.bit_segment("a", "b", 0, 0, 4), ir.bit_segment("a", "b", 4, 2, 4)]
        self.assertTrue(any("already mapped" in msg for _, msg in ir.validate_node(conn)))
        self.assertTrue(ir.check_format(conn, "S1", "P1"))
        conn["bitMapping"] = [ir.bit_segment("a", "b", 0, 0, 4), ir.bit_segment("a", "b", 4, 4, 4)]
        self.assertEqual(ir.validate_node(conn), [])

    def test_conservative_dynamic_endpoint_needs_candidate_range(self):
        def endpoint(selection):
            return base("E1", "Endpoint", instanceRef="I1", portOrSignalRef="P1", selection=selection)
        self.assertTrue(ir.check_format(endpoint({"kind": "dynamic", "certainty": "conservative"}), S, P))
        self.assertTrue(ir.check_format(endpoint({"kind": "dynamic", "certainty": "conservative",
                                                  "low": 5, "high": 2}), S, P))
        self.assertEqual(ir.check_format(endpoint({"kind": "dynamic", "certainty": "conservative",
                                                   "low": 0, "high": 7}), S, P), [])
        self.assertEqual(ir.check_format(endpoint({"kind": "dynamic", "certainty": "unknown"}), S, P), [])

    def test_connection_differs_by_snapshot_and_profile(self):
        a = ir.connect("a", "b", 8, 8, snapshot_id="S1", profile_id="P1", reason="t")["connection"]
        b = ir.connect("a", "b", 8, 8, snapshot_id="S1", profile_id="P2", reason="t")["connection"]
        c = ir.connect("a", "b", 8, 8, snapshot_id="S2", profile_id="P1", reason="t")["connection"]
        self.assertEqual(len({a["id"], b["id"], c["id"]}), 3)
        with self.assertRaises(ir.IRError):
            ir.link([a, b])
        with self.assertRaises(ir.IRError):
            ir.link([a, c])
        self.assertEqual(len(ir.link([a, a.copy()])), 2)

    def test_value_helpers_and_select_dependency_boundaries(self):
        self.assertEqual(ir.zero_extend(0b1000, 4, 8), 0b1000)
        self.assertEqual(ir.truncate(0b10110, 5, 3), 0b110)
        self.assertEqual(ir.sign_extend(0b1, 1, 1), 1)
        self.assertEqual(ir.concat([("a", 3), ("b", 5)])["parts"][1], {"name": "b", "lsbOffset": 0, "length": 5})
        for call in (lambda: ir.sign_extend(16, 4, 8), lambda: ir.truncate(1, 4, 8), lambda: ir.zero_extend(1, 0, 8),
                     lambda: ir.concat([]), lambda: ir.slice_bits(8, 2, 5), lambda: ir.select_dependency(8, 8),
                     lambda: ir.select_dependency(8, -1), lambda: ir.select_dependency(0, "i")):
            with self.assertRaises(ir.IRError):
                call()
        self.assertEqual(ir.select_dependency(8, 7), {"lsbOffset": 7, "length": 1, "certainty": "definite"})
        self.assertEqual(ir.select_dependency(8, None)["certainty"], "conservative")

    def test_unspecified_rules_return_unknown(self):
        multi = ir.analyze_drivers("n", "wire", [{"id": "a", "condition": "x"}, {"id": "b", "condition": "!x"}])
        self.assertEqual(multi["diagnosticCandidate"]["mutuallyExclusive"], "unknown")
        self.assertEqual(multi["resolution"], "unknown")
        self.assertEqual(ir.analyze_drivers("n", "bogus", [{"id": "a"}])["resolution"], "unknown")
        self.assertIsNone(ir.dynamic_select("x", certainty="unknown")["candidateRange"])

    def test_drivers(self):
        single = ir.analyze_drivers("n", "wire", [{"id": "d1"}])
        self.assertNotIn("diagnosticCandidate", single)
        self.assertFalse(single["singleDriverAssumed"])
        multi = ir.analyze_drivers("n", "tri", [{"id": "d1", "condition": "en1", "direction": "inout"}, {"id": "d2"}])
        cand = multi["diagnosticCandidate"]
        self.assertEqual((cand["netKind"], cand["conditions"], cand["mutuallyExclusive"]), ("tri", ["en1", None], "unknown"))
        self.assertTrue(multi["inout"])
        self.assertEqual(multi["resolution"], "type-defined")
        self.assertEqual(ir.analyze_drivers("n", None, [{"id": "a"}, {"id": "b"}])["resolution"], "unknown")
        with self.assertRaises(ir.IRError):
            ir.analyze_drivers("n", "wire", [{"id": "a"}, {"id": "a"}])


class EnumAndExclusiveFieldTest(unittest.TestCase):
    def test_invalid_enum_values_are_quarantined_on_format_path(self):
        cases = {
            "U": dict(unit("U"), unitKind="class"),
            "PR": base("PR", "Process", ownerRef="U", processKind="zz", eventRefs=[], assignmentRefs=[]),
            "AS": base("AS", "Assignment", targetRef="E", exprRef="E", guardRefs=[], updatePhase="zz", processRef=None),
            "DM": base("DM", "Domain", domainKind="clock", signalRef="S", edge="zz", relationRefs=[]),
            "RS": base("RS", "Resource", ownerRef="U", resourceKind="zz", identityKeys=["k"]),
            "DP": base("DP", "Dependency", fromRef="A", toRef="B", dependencyKind="data", certainty="bogus",
                       guardRefs=[]),
        }
        for nid, node in cases.items():
            self.assertIn(nid, build([node])["quarantined"], nid)

    def test_dependency_certainty_definite_is_accepted_everywhere(self):
        node = base("DP", "Dependency", fromRef="A", toRef="B", dependencyKind="data", certainty="definite",
                    guardRefs=[])
        self.assertEqual(ir.check_format(node, S, P), [])
        self.assertEqual(ir.validate_node(node), [])

    def test_instance_needs_exactly_one_definition_or_reason(self):
        both = inst("I", unresolvedReason="blackbox")
        self.assertIn("I", build([unit("U"), both])["quarantined"])
        self.assertIn("I", build([unit("U"), inst("I", pathSegments=[])])["quarantined"])
        self.assertIn("I", build([unit("U"), inst("I", pathSegments=[""])])["quarantined"])

    def test_unsupported_port_needs_reason_on_both_paths(self):
        bad = base("P", "Port", ownerRef="U", name="p", direction="unsupported", typeRef="T", domainRefs=[])
        self.assertIn("P", build([vtype("T", 7, 0), bad])["quarantined"])
        self.assertTrue(ir.validate_node(bad))
        ok = dict(bad, unsupportedReason="inout bus")
        self.assertEqual(ir.validate_node(ok), [])

    def test_connection_segment_must_belong_to_connection(self):
        k = conn("K", ["EA"], ["EB"])
        k["bitMapping"] = [ir.bit_segment("EX", "EB", 0, 0, 4)]
        self.assertIn("K", build([k])["quarantined"])
        self.assertTrue(ir.validate_node(k))
        k["bitMapping"] = [ir.bit_segment("EA", "EB", 0, 0, 4)]
        self.assertEqual(ir.validate_node(k), [])


class TypeParameterFormatTest(unittest.TestCase):
    def test_width_must_be_decimal_without_leading_zero(self):
        self.assertIn("T", build([vtype("T", 7, 0, width="08")])["quarantined"])
        self.assertIn("T", build([vtype("T", 7, 0, width=None)])["quarantined"])
        self.assertEqual(build([vtype("T", 7, 0, width="8")])["quarantined"], {})

    def test_unknown_type_kind_and_logic_states_are_quarantined(self):
        self.assertIn("T", build([vtype("T", 7, 0, typeKind="zzz")])["quarantined"])
        self.assertIn("T", build([vtype("T", 7, 0, logicStates="zz")])["quarantined"])

    def test_quantity_unit_and_ref_kind_are_checked(self):
        q = vtype("T", 7, 0, typeKind="Quantity", unit="Hz")
        self.assertEqual(build([q])["quarantined"], {})
        self.assertIn("T", build([vtype("T", 7, 0, typeKind="Quantity", unit="furlong")])["quarantined"])
        self.assertIn("T", build([vtype("T", 7, 0, typeKind="Ref", refKind="Nope")])["quarantined"])


class DeclarationRefTest(unittest.TestCase):
    def test_declaration_refs_elements_must_be_ids(self):
        for refs in ([123, None], [""], "s0"):
            node = dict(unit("U"), declarationRefs=refs)
            self.assertTrue(ir.validate_node(node), refs)
            self.assertIn("U", build([node])["quarantined"], refs)
        self.assertEqual(ir.validate_node(dict(unit("U"), declarationRefs=["s0"])), [])


class ReferenceKindTest(unittest.TestCase):
    def test_graph_rejects_reference_of_wrong_kind(self):
        result = ir.validate_graph([unit("U"), vtype("T", 7, 0), port("P", "U", "U")])
        self.assertIn(("elaborated", "P"), result["isolated"])
        result = ir.validate_graph([unit("U"), vtype("T", 7, 0), port("P", "U", "T")])
        self.assertIn(("elaborated", "P"), result["valid"])
        result = ir.validate_graph([unit("U"), vtype("T", 7, 0), inst("I", definition="T")])
        self.assertIn(("elaborated", "I"), result["isolated"])
        result = ir.validate_graph([unit("U"), vtype("T", 7, 0), inst("I"), inst("J", parent="T")])
        self.assertIn(("elaborated", "J"), result["isolated"])


class NullReferenceTest(unittest.TestCase):
    def test_null_required_reference_is_quarantined_without_raising(self):
        cases = (
            ("A", [unit("U"), port("A", "U", None), vtype("T", 7, 0)]),
            ("S", [unit("U"), signal("S", "U", None)]),
            ("E", [unit("U"), inst("I"), port("A", "U", "T"), vtype("T", 7, 0),
                   dict(endpoint("E", None, instance="I"))]),
            ("K", [unit("U"), port("A", "U", "T"), vtype("T", 7, 0),
                   dict(assign("K", None, "A"), layer="elaborated")]),
        )
        for node_id, nodes in cases:
            with self.subTest(node=node_id):
                snap = build(nodes)
                self.assertIn(node_id, snap["quarantined"])
                self.assertNotIn(node_id, snap["nodes"])
                self.assertNotEqual(snap["quality"], "complete")

    def test_optional_null_reference_is_still_accepted(self):
        snap = build([unit("U"), inst("I", parent=None), port("A", "U", "T"), vtype("T", 7, 0)])
        self.assertNotIn("I", snap["quarantined"])

    def test_non_list_source_spans_is_quarantined_without_raising(self):
        node = port("A", "U", "T")
        node["origin"]["sourceSpans"] = 5
        snap = build([unit("U"), node, vtype("T", 7, 0)])
        self.assertIn("A", snap["quarantined"])
        self.assertNotIn("A", snap["nodes"])


class PipelineRobustnessTest(unittest.TestCase):
    def test_list_or_non_string_ids_are_isolated_without_raising(self):
        snap = build([unit("U"), port("A", "U", ["T"]), vtype("T", 7, 0)])
        self.assertIn("A", snap["quarantined"])
        snap = build([dict(unit("U"), id=["x"]), vtype("T", 7, 0)])
        self.assertEqual(snap["quality"], "partial")

    def test_invalid_enum_and_empty_name_are_quarantined(self):
        cases = (
            ("U", [dict(unit("U"), unitKind="zzz")]),
            ("U", [dict(unit("U"), name="")]),
            ("T", [unit("U"), vtype("T", 7, 0, typeKind="zzz"), port("A", "U", "T")]),
            ("T", [unit("U"), vtype("T", 7, 0, signedness="zzz"), port("A", "U", "T")]),
            ("T", [unit("U"), vtype("T", 7, 0, logicStates="zzz"), port("A", "U", "T")]),
        )
        for node_id, nodes in cases:
            with self.subTest(node=node_id, nodes=nodes[0]["kind"]):
                snap = build(nodes)
                self.assertIn(node_id, snap["quarantined"])
                self.assertNotEqual(snap["quality"], "complete")

    def test_connection_with_type_endpoint_is_not_complete(self):
        snap = build([unit("U"), port("A", "U", "T"), port("B", "U", "T"), vtype("T", 7, 0),
                      conn("C", ["T"], ["T"])])
        self.assertIn("IR-REF-KIND", codes(snap))
        self.assertNotEqual(snap["nodes"]["C"]["quality"], "complete")

    def test_undecidable_multidim_slice_is_reported_not_complete(self):
        multi = vtype("T", 3, 0, width="16",
                      dimensions={"packed": [{"left": 3, "right": 0}, {"left": 3, "right": 0}], "unpacked": []})
        snap = build([unit("U"), port("A", "U", "T"), multi, endpoint("E", "A", {"kind": "packed_slice", "left": 99, "right": 0})])
        self.assertIn("IR-SLICE-UNDECIDED", codes(snap))
        self.assertEqual(snap["nodes"]["E"]["quality"], "partial")

    def test_reversed_selection_is_reported(self):
        snap = build([unit("U"), port("A", "U", "T"), vtype("T", 7, 0),
                      endpoint("E", "A", {"kind": "packed_slice", "left": 0, "right": 7})])
        self.assertIn("IR-SLICE-DIRECTION", codes(snap))
        self.assertEqual(snap["nodes"]["E"]["quality"], "partial")

    def test_in_range_selection_stays_complete(self):
        snap = build([unit("U"), port("A", "U", "T"), vtype("T", 7, 0),
                      endpoint("E", "A", {"kind": "packed_slice", "left": 7, "right": 4})])
        self.assertEqual(snap["nodes"]["E"]["quality"], "complete")

    def test_dynamic_selection_without_range_is_undecided(self):
        snap = build([unit("U"), port("A", "U", "T"), vtype("T", 7, 0),
                      endpoint("E", "A", {"kind": "dynamic", "certainty": "unknown"})])
        self.assertIn("IR-SLICE-UNDECIDED", codes(snap))
        self.assertNotEqual(snap["nodes"]["E"]["quality"], "complete")

    def test_bit_mapping_beyond_endpoint_width_is_reported(self):
        seg = {"sourceEndpointId": "E1", "targetEndpointId": "E2", "sourceLsbOffset": 0, "targetLsbOffset": 0,
               "length": 9, "order": "forward"}
        snap = build([unit("U"), port("A", "U", "T"), port("B", "U", "T"), vtype("T", 7, 0),
                      endpoint("E1", "A"), endpoint("E2", "B"),
                      dict(conn("C", ["E1"], ["E2"]), bitMapping=[seg])])
        self.assertIn("IR-CONN-RANGE", codes(snap))
        self.assertNotEqual(snap["nodes"]["C"]["quality"], "complete")

    def test_span_digest_mismatch_is_reported(self):
        node = vtype("T", 7, 0)
        same = ir.build_snapshot([node], S, P, {"a.sv": {"length": 1000, "digest": "a" * 64}})
        self.assertNotIn("IR-DIGEST", codes(same))
        self.assertEqual(same["nodes"]["T"]["quality"], "complete")
        other = ir.build_snapshot([node], S, P, {"a.sv": {"length": 1000, "digest": "b" * 64}})
        self.assertIn("IR-DIGEST", codes(other))
        self.assertNotEqual(other["nodes"]["T"]["quality"], "complete")

    def test_guard_on_type_is_opaque_not_a_control_edge(self):
        snap = build([unit("U"), port("A", "U", "T"), port("B", "U", "T"), vtype("T", 7, 0),
                      assign("AS", "A", "B", guards=["T"])])
        self.assertIn("IR-DEP-OPAQUE", codes(snap))
        self.assertFalse(any(e[2] == "control" for e in snap["dependencies"]))
        self.assertNotEqual(snap["nodes"]["AS"]["quality"], "complete")

    def test_quarantined_assignment_scope_includes_target_signal(self):
        snap = build([unit("U"), port("A", "U", "T"), vtype("T", 7, 0), endpoint("E", "A"),
                      dict(assign("AS", "E", "E"), origin={})])
        self.assertIn("AS", snap["quarantined"])
        scope = [d["affectedScope"] for d in snap["diagnostics"] if d["nodeId"] == "AS"]
        self.assertTrue(scope and "A" in scope[0])


def conn_w(nid, src, dst, source_width, target_width, spans=None):
    node = conn(nid, src, dst)
    node["conversion"] = {"kind": "none", "sourceWidth": source_width, "targetWidth": target_width}
    if spans is not None:
        node["sourceSpans"] = spans
    return node


def elab_base():
    return [unit("U", ports=["P", "Q"], params=["K"]), vtype("T", 7, 0), port("P", "U", "T"), port("Q", "U", "T")]


class ContractGapTest(unittest.TestCase):
    def test_list_valued_kind_quality_and_id_are_quarantined_not_raised(self):
        s = build([dict(unit("U"), kind=[]), dict(unit("V"), quality=[]), dict(unit("W"), id=["x"])])
        self.assertEqual(set(s["quarantined"]), {"U", "V", "None"})
        self.assertEqual(s["quality"], "partial")

    def test_unknown_field_is_quarantined(self):
        s = build([dict(unit("U"), extra="x")])
        self.assertIn("U", s["quarantined"])
        self.assertIn("unknown fields: extra", s["quarantined"]["U"][0])

    def test_record_field_with_missing_type_is_unresolved(self):
        rec = base("R", "Type", typeKind="Record", widthState="unknown", width=None, widthReason="record",
                   signedness="unknown", logicStates="unknown", dimensions={"packed": [], "unpacked": []},
                   unit=None, domain=None, fields=[{"name": "f", "typeRef": "NOPE", "required": True}])
        s = build(elab_base() + [rec])
        self.assertEqual(s["nodes"]["R"]["quality"], "unresolved")
        self.assertIn("IR-REF", codes(s, "R"))

    def test_record_field_referring_to_non_type_is_unresolved(self):
        rec = base("R", "Type", typeKind="Record", widthState="unknown", width=None, widthReason="record",
                   signedness="unknown", logicStates="unknown", dimensions={"packed": [], "unpacked": []},
                   unit=None, domain=None, fields=[{"name": "f", "typeRef": "U", "required": True}])
        s = build(elab_base() + [rec])
        self.assertEqual(s["nodes"]["R"]["quality"], "unresolved")
        self.assertIn("IR-REF-KIND", codes(s, "R"))

    def test_record_field_with_valid_type_is_complete(self):
        rec = base("R", "Type", typeKind="Record", widthState="unknown", width=None, widthReason="record",
                   signedness="unknown", logicStates="unknown", dimensions={"packed": [], "unpacked": []},
                   unit=None, domain=None, fields=[{"name": "f", "typeRef": "T", "required": True}])
        s = build(elab_base() + [rec])
        self.assertEqual(s["nodes"]["R"]["quality"], "complete")

    def test_parameter_ref_must_be_a_parameter_signal(self):
        net = base("K", "Signal", ownerRef="U", name="K", typeRef="T", storageKind="net")
        s = build(elab_base() + [net])
        self.assertEqual(s["nodes"]["U"]["quality"], "unresolved")
        self.assertIn("IR-PARAM", codes(s, "U"))

    def test_parameter_bound_to_unresolved_value_is_reported(self):
        par = base("K", "Signal", ownerRef="U", name="K", typeRef="T", storageKind="parameter")
        inst_bad = inst("I", parameterBindings={"K": None})
        s = build(elab_base() + [par, inst_bad])
        self.assertEqual(s["nodes"]["I"]["quality"], "unresolved")
        self.assertIn("IR-PARAM-UNRESOLVED", codes(s, "I"))

    def test_parameter_with_resolved_value_stays_complete(self):
        par = base("K", "Signal", ownerRef="U", name="K", typeRef="T", storageKind="parameter")
        s = build(elab_base() + [par, inst("I", parameterBindings={"K": "8"})])
        self.assertEqual(s["nodes"]["I"]["quality"], "complete")

    def test_endpoint_port_of_another_unit_is_unresolved(self):
        other = unit("V", ports=["X"])
        nodes = elab_base() + [other, port("X", "V", "T"), inst("I", definition="U"),
                               endpoint("E", "X", instance="I")]
        s = build(nodes)
        self.assertEqual(s["nodes"]["E"]["quality"], "unresolved")
        self.assertIn("IR-ENDPOINT", codes(s, "E"))

    def test_endpoint_port_of_the_instance_definition_is_complete(self):
        nodes = elab_base() + [inst("I", definition="U"), endpoint("E", "P", instance="I")]
        self.assertEqual(build(nodes)["nodes"]["E"]["quality"], "complete")

    def test_endpoint_of_unresolved_instance_definition_is_undecided(self):
        nodes = elab_base() + [inst("I", definition=None, unresolvedReason="no module"),
                               endpoint("E", "P", instance="I")]
        s = build(nodes)
        self.assertEqual(s["nodes"]["E"]["quality"], "partial")
        self.assertIn("IR-ENDPOINT-UNDECIDED", codes(s, "E"))

    def test_connection_with_unknown_width_is_partial(self):
        nodes = elab_base() + [conn_w("C", ["E1"], ["E2"], None, None)]
        nodes += [endpoint("E1", "P"), endpoint("E2", "Q")]
        s = build(nodes)
        self.assertEqual(s["nodes"]["C"]["quality"], "partial")
        self.assertIn("IR-CONN-WIDTH-UNKNOWN", codes(s, "C"))

    def test_connection_with_decided_widths_is_complete(self):
        nodes = elab_base() + [conn_w("C", ["E1"], ["E2"], "8", "8")]
        nodes += [endpoint("E1", "P"), endpoint("E2", "Q")]
        s = build(nodes)
        self.assertEqual(s["nodes"]["C"]["quality"], "complete")

    def test_connection_span_is_checked_against_artifacts(self):
        bad = conn_w("C", ["E1"], ["E2"], "8", "8", spans=[{"artifactId": "missing.sv", "start": 0, "end": 4}])
        nodes = elab_base() + [bad, endpoint("E1", "P"), endpoint("E2", "Q")]
        s = build(nodes)
        self.assertEqual(s["nodes"]["C"]["quality"], "partial")
        self.assertIn("IR-SPAN", codes(s, "C"))

    def test_generated_reason_alone_marks_node_as_generated(self):
        node = base("G", "Signal", ownerRef="U", name="g", typeRef="T", storageKind="net")
        node["origin"] = {"adapter": "t", "version": "1", "inputDigest": "a" * 64, "sourceSpans": [],
                          "generatedReason": "bus split"}
        s = build(elab_base() + [node])
        self.assertEqual(s["nodes"]["G"]["quality"], "complete")
        self.assertIn("G", s["generatedNodes"])

    def test_clocked_process_adds_control_edge_from_event(self):
        ff = base("PR", "Process", ownerRef="U", processKind="ff", eventRefs=["P"], assignmentRefs=["A"])
        s = build(elab_base() + [ff, assign("A", "Q", "P")])
        self.assertIn(("P", "Q", "control", None, "PR"), [tuple(e) for e in s["dependencies"]])

    def test_unresolved_event_makes_the_assignment_partial(self):
        ff = base("PR", "Process", ownerRef="U", processKind="ff", eventRefs=["NOPE"], assignmentRefs=["A"])
        s = build(elab_base() + [ff, assign("A", "Q", "P")])
        self.assertEqual(s["nodes"]["A"]["quality"], "partial")
        self.assertIn("IR-DEP-OPAQUE", codes(s, "A"))

    def test_dependency_endpoints_are_normalized_to_signal_keys(self):
        dep = base("D1", "Dependency", fromRef="E1", toRef="E2", dependencyKind="data", certainty="definite",
                   guardRefs=[])
        nodes = elab_base() + [endpoint("E1", "P"), endpoint("E2", "Q"), dep]
        s = build(nodes)
        self.assertIn(("P", "Q", "data", "definite", "D1"), [tuple(e) for e in s["dependencies"]])
        self.assertEqual(tuple(s["indexes"]["signalToDrivers"]["Q"]), ("D1",))

    def test_quarantined_assignment_scope_includes_target_and_downstream(self):
        bad = assign("A", "Q", "P")
        bad["updatePhase"] = "zzz"
        downstream = assign("D", "P", "Q")
        s = build(elab_base() + [bad, downstream])
        self.assertIn("A", s["quarantined"])
        scope = next(d["affectedScope"] for d in s["diagnostics"] if d["nodeId"] == "A")
        self.assertIn("Q", scope)
        self.assertIn("P", scope)

    def test_partial_assignment_scope_includes_its_target(self):
        ff = base("PR", "Process", ownerRef="U", processKind="ff", eventRefs=["NOPE"], assignmentRefs=["A"])
        nxt = assign("D", "P", "Q")
        s = build(elab_base() + [ff, assign("A", "Q", "P"), nxt])
        scope = next(d["affectedScope"] for d in s["diagnostics"] if d["nodeId"] == "A")
        self.assertIn("Q", scope)
        self.assertIn("P", scope)

    def test_input_digest_must_match_the_artifact_version(self):
        artifacts = {"a.sv": {"length": 1000, "digest": "c" * 64}}
        stale = unit("U")
        stale["origin"]["inputDigest"] = "b" * 64
        self.assertEqual(ir.build_snapshot([stale], S, P, artifacts)["nodes"]["U"]["quality"], "partial")
        current = unit("U")
        current["origin"]["inputDigest"] = "c" * 64
        s = ir.build_snapshot([current], S, P, artifacts)
        self.assertEqual(s["nodes"]["U"]["quality"], "complete")


if __name__ == "__main__":
    unittest.main()
