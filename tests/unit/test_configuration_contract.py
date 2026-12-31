from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import configuration_contract as cc
import elaboration

PARAMS = {
    "DEPTH": {"type": "UInt", "minimum": 1, "default": 8},
    "PTR_W": {"type": "UInt", "derivedExpr": "clog2(DEPTH)"},
}


class ConfigurationContractTests(unittest.TestCase):
    def test_profile_comparison_requires_matching_snapshot_evidence(self):
        left = dict(id="L", snapshotId="s1")
        right = dict(id="R", snapshotId="s2")
        identity = cc.profile_identity("L", cc.resolve(PARAMS))
        ev = [dict(profileRef="L", profileIdentity=identity, snapshotId="old", requirementRef="REQ")]
        self.assertEqual(cc.profile_diff(PARAMS, left, right, evidence=ev)["left"]["evidence"], [])
        left["elaboration"] = dict(profileId="L", snapshotId="s1", status="elaborated",
                                   items=[dict(path="top", module="top", parameters={}, ports=[])])
        right["elaboration"] = dict(profileId="R", snapshotId="s2", status="elaborated",
                                    items=[dict(path="top", module="top", parameters={}, ports=[]),
                                           dict(path="top.u", module="leaf", parameters={}, ports=[])])
        comparison = cc.profile_diff(PARAMS, left, right)["instanceComparison"]
        self.assertEqual(comparison["status"], "compared")
        self.assertEqual(comparison["changes"][0]["kind"], "instance_added")
        right["elaboration"]["snapshotId"] = "old"
        self.assertEqual(cc.profile_diff(PARAMS, left, right)["instanceComparison"]["status"], "unknown")

    def test_deep_dependency_chain_is_ordered_without_recursion(self):
        params = {f"P{i:04}": dict(dependencyRefs=[f"P{i + 1:04}"]) for i in range(3000)}
        params["P3000"] = {}
        graph = cc.dependency_order(params)
        self.assertEqual(graph["status"], "ok")
        self.assertEqual((graph["order"][0], graph["order"][-1]), ("P3000", "P0000"))
        params["P3000"]["dependencyRefs"] = ["P2999"]
        self.assertEqual(cc.dependency_order(params)["cycle"], ["P2999", "P3000", "P2999"])

    def test_topological_order_and_cycle(self):
        self.assertEqual(cc.dependency_order(PARAMS)["order"], ["DEPTH", "PTR_W"])
        cyc = {"A": {"type": "UInt", "derivedExpr": "B+1"}, "B": {"type": "UInt", "derivedExpr": "A+1"}}
        r = cc.dependency_order(cyc)
        self.assertEqual(r["status"], "cycle")
        self.assertEqual(r["cycle"][0], r["cycle"][-1])
        self.assertEqual(cc.resolve(cyc)["status"], "unknown")  # CFG-D05

    def test_provenance(self):
        r = cc.resolve(PARAMS)
        self.assertEqual(r["parameters"]["DEPTH"]["source"], "default")
        self.assertEqual(r["parameters"]["PTR_W"]["source"], "derived")
        r = cc.resolve(PARAMS, {"DEPTH": 3})
        self.assertEqual(r["parameters"]["DEPTH"]["source"], "profile_override")

    def test_pointer_width(self):
        # CFG-D01 / D02 (width via clog2 of 12/90; DEPTH=1 gives 0, which is not a legal width)
        r = cc.resolve(PARAMS, {"DEPTH": 3})
        self.assertEqual(r["parameters"]["PTR_W"]["value"], 2)
        self.assertEqual(cc.width("clog2(DEPTH)", r)["value"], 2)
        r1 = cc.resolve(PARAMS, {"DEPTH": 1})
        self.assertEqual(r1["parameters"]["PTR_W"]["legalStatus"], "unknown")
        self.assertEqual(cc.width("max(1, clog2(DEPTH))", r1)["value"], 1)
        self.assertEqual(cc.width("clog2(DEPTH)", r1)["status"], "error")

    def test_legal_domain_and_unknown(self):
        # CFG-D03
        self.assertEqual(cc.resolve(PARAMS, {"DEPTH": 0})["parameters"]["DEPTH"]["legalStatus"], "illegal")
        self.assertEqual(cc.resolve(PARAMS, {"DEPTH": 0})["status"], "illegal")
        self.assertEqual(cc.resolve(PARAMS, {"NOPE": 1})["status"], "unknown")
        self.assertNotIn("value", cc.resolve(PARAMS, {"NOPE": 1})["parameters"]["NOPE"])
        nodefault = {"N": {"type": "UInt"}}
        r = cc.resolve(nodefault)
        self.assertEqual(r["parameters"]["N"]["legalStatus"], "unknown")
        self.assertNotIn("value", r["parameters"]["N"])
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(cc.width("N", r)["status"], "unknown")

    def test_missing_or_unsupported_type_is_unknown(self):
        self.assertEqual(cc.resolve({"N": {"type": "UInt", "default": 1}})["status"], "legal")
        for spec in ({"default": 1}, {"type": "Real", "default": 1}, {"type": "Enum", "default": "a"}):
            r = cc.resolve({"N": spec})
            self.assertEqual(r["parameters"]["N"]["legalStatus"], "unknown")
            self.assertEqual(r["status"], "unknown")

    def test_unresolved_dependency_ref_is_unknown(self):
        self.assertEqual(cc.resolve({"N": {"type": "UInt", "default": 1, "dependencyRefs": []}})["status"], "legal")
        r = cc.resolve({"N": {"type": "UInt", "default": 1, "dependencyRefs": ["MISSING"]}})
        self.assertEqual(r["parameters"]["N"]["legalStatus"], "unknown")
        self.assertEqual(r["status"], "unknown")

    def test_declared_dependency_with_unknown_value_blocks_resolution(self):
        params = {"A": {"type": "UInt"},
                  "B": {"type": "UInt", "default": 4, "dependencyRefs": ["A"]},
                  "C": {"type": "UInt", "derivedExpr": "B+1"}}
        result = cc.resolve(params)
        self.assertEqual(result["parameters"]["B"]["legalStatus"], "unknown")
        self.assertEqual(result["parameters"]["C"]["legalStatus"], "unknown")
        self.assertNotIn("B", result["values"])
        resolved = cc.resolve(params, overrides={"A": 2})
        self.assertEqual(resolved["values"], {"A": 2, "B": 4, "C": 5})

    def test_derived_value_is_evaluated_apart_from_width_rule(self):
        params = {"D": {"type": "UInt", "default": 4}, "P": {"type": "UInt", "derivedExpr": "D*2"}}
        r = cc.resolve(params)
        self.assertEqual((r["parameters"]["P"]["legalStatus"], r["parameters"]["P"]["value"]), ("legal", 8))
        self.assertEqual(cc.width("P", r)["value"], 8)
        r = cc.resolve(dict(params, P={"type": "UInt", "derivedExpr": "D-4"}))
        self.assertEqual(r["parameters"]["P"]["legalStatus"], "unknown")
        self.assertNotIn("value", r["parameters"]["P"])

    def test_candidate_legal_domain_is_checked(self):
        # docs/44 9.1 candidate fields: legalDomain bounds and defaultValue
        candidate = {"type": "UInt", "typeRef": "T", "legalDomain": {"type": "integerRange", "minimum": "1", "maximum": "16"},
                     "defaultValue": {"type": "integer", "value": "8"}}
        r = cc.resolve({"N": candidate})
        self.assertEqual((r["status"], r["parameters"]["N"]["value"]), ("legal", 8))
        r = cc.resolve({"N": dict(candidate, defaultValue={"type": "integer", "value": "0"})})
        self.assertEqual(r["parameters"]["N"]["legalStatus"], "illegal")
        self.assertEqual(cc.resolve({"N": candidate}, {"N": 17})["parameters"]["N"]["legalStatus"], "illegal")

    def test_candidate_enum_domain_is_checked(self):
        values = {"type": "enum", "values": [{"type": "string", "value": "a"}, {"type": "string", "value": "b"}]}
        candidate = {"type": "Enum", "typeRef": "T", "legalDomain": values, "defaultValue": {"type": "string", "value": "a"}}
        r = cc.resolve({"M": candidate})
        self.assertEqual((r["status"], r["parameters"]["M"]["value"]), ("legal", "a"))
        self.assertEqual(cc.resolve({"M": candidate}, {"M": "b"})["parameters"]["M"]["value"], "b")
        self.assertEqual(cc.resolve({"M": candidate}, {"M": "c"})["parameters"]["M"]["legalStatus"], "illegal")
        bad_default = dict(candidate, defaultValue={"type": "string", "value": "z"})
        self.assertEqual(cc.resolve({"M": bad_default})["parameters"]["M"]["legalStatus"], "illegal")

    def test_derived_expr_ref_is_bound_from_expressions(self):
        params = {"D": {"type": "UInt", "default": 4},
                  "P": {"type": "UInt", "derivedExprRef": "EXPR-1"}}
        r = cc.resolve(params, expressions={"EXPR-1": "D*2"})
        self.assertEqual((r["status"], r["parameters"]["P"]["value"]), ("legal", 8))
        r = cc.resolve(params, expressions={"OTHER": "D*2"})
        self.assertEqual((r["parameters"]["P"]["legalStatus"], r["status"]), ("unknown", "unknown"))

    def test_uninterpretable_candidate_fields_are_unknown(self):
        base = {"type": "UInt", "default": 1}
        for extra in ({"legalDomain": {"type": "unknown"}},
                      {"legalDomain": {"type": "integerRange", "minimum": "x", "maximum": None}},
                      {"legalDomain": {"type": "enum", "values": [{"type": "string", "value": "a"}]}},
                      {"defaultValue": {"type": "unknown"}},
                      {"derivedExprRef": "EXPR-1"}):
            r = cc.resolve({"N": dict(base, **extra)})
            self.assertEqual(r["parameters"]["N"]["legalStatus"], "unknown", extra)
            self.assertEqual(r["status"], "unknown", extra)

    def test_override_of_derived_parameter_is_unknown(self):
        r = cc.resolve(PARAMS, {"DEPTH": 4})
        self.assertEqual(r["parameters"]["PTR_W"]["source"], "derived")
        self.assertEqual(r["parameters"]["PTR_W"]["legalStatus"], "legal")
        r = cc.resolve(PARAMS, {"DEPTH": 4, "PTR_W": 3})
        self.assertEqual(r["parameters"]["PTR_W"]["legalStatus"], "unknown")
        self.assertNotIn("value", r["parameters"]["PTR_W"])
        self.assertEqual(r["status"], "unknown")

    def test_constraints(self):
        c = [{"predicateText": "DEPTH <= 16", "reason": "max"}]
        self.assertEqual(cc.resolve(PARAMS, {"DEPTH": 4}, c)["status"], "legal")
        self.assertEqual(cc.resolve(PARAMS, {"DEPTH": 32}, c)["status"], "illegal")
        u = cc.resolve(PARAMS, {"DEPTH": 4}, [{"predicateText": "OTHER > 1"}, {}])
        self.assertEqual([x["legalStatus"] for x in u["constraints"]], ["unknown", "unknown"])
        self.assertEqual(u["status"], "unknown")

    def test_coverage(self):
        self.assertEqual(cc.coverage(4, ["a", "b"])["rate"], 0.5)
        for size in (None, "unknown", 0, float("inf")):
            self.assertIsNone(cc.coverage(size, ["a"])["rate"])
        self.assertEqual(cc.coverage(1, ["a", "b"])["rateStatus"], "inconsistent")

    def test_active_instance_diff(self):
        def inst(i, active, w=8):
            return {"pathSegments": [{"kind": "instance", "name": "top"},
                                     {"kind": "array_index", "name": "g", "index": i}],
                    "active": active, "module": "m", "definitionRef": "rtl.sv#m", "parameters": {"W": w}}
        left = [inst(0, True), inst(1, True), inst(2, False)]
        right = [inst(0, True, 16), inst(2, True), inst(3, False)]
        d = cc.active_instance_diff(left, right)
        self.assertEqual(len(d["added"]), 1)
        self.assertEqual(len(d["removed"]), 1)
        self.assertEqual(len(d["changed"]), 1)
        self.assertEqual(cc.active_instance_diff(left, left), {"added": [], "removed": [], "changed": []})

    def test_profile_diff(self):
        reqs = [{"id": "REQ-A"}, {"id": "REQ-WIDE", "applicableWhen": "DEPTH > 4"},
                {"id": "REQ-UNK", "applicableWhen": "OTHER > 1"}]
        widths = {"ptr": "max(1, clog2(DEPTH))"}
        l = {"id": "p8", "snapshotId": "s1", "overrides": {"DEPTH": 8}, "elaboration": {"configDigest": "dg8"}}
        r = {"id": "p3", "snapshotId": "s1", "overrides": {"DEPTH": 3}, "elaboration": {"configDigest": "dg3"}}
        lid = cc.profile_identity("p8", cc.resolve(PARAMS, l["overrides"]), "dg8")
        ev = [{"id": "E1", "snapshotId": "s1", "profileRef": "p8", "profileIdentity": lid, "requirementRef": "REQ-A", "result": "pass"},
              {"id": "E2", "snapshotId": "s1", "profileRef": "p8", "profileIdentity": lid, "requirementRef": "REQ-WIDE", "result": "pass"},
              {"id": "E3", "profileRef": "p3", "profileIdentity": "sha256:stale", "requirementRef": "REQ-A", "result": "pass"}]
        d = cc.profile_diff(PARAMS, l, r, widths=widths, requirements=reqs, evidence=ev)
        self.assertFalse(d["sameIdentity"])
        self.assertEqual([c["name"] for c in d["changes"]["parameters"]], ["DEPTH", "PTR_W"])
        self.assertEqual(d["left"]["widths"]["ptr"]["value"], 3)
        self.assertEqual(d["right"]["widths"]["ptr"]["value"], 2)
        self.assertEqual(d["right"]["requirements"]["REQ-WIDE"]["applicability"], "not_applicable")
        self.assertEqual(d["left"]["requirements"]["REQ-WIDE"]["applicability"], "applicable")
        self.assertEqual(d["left"]["requirements"]["REQ-UNK"]["applicability"], "unknown")
        self.assertEqual([c["id"] for c in d["changes"]["requirements"]], ["REQ-WIDE"])
        self.assertEqual(d["right"]["evidence"], [])
        self.assertEqual(len(d["left"]["evidence"]), 2)
        self.assertEqual(d["rightUnverifiedRequirements"], ["REQ-A"])
        self.assertEqual(d["reuse"], "not_reviewed")

    def test_profile_diff_same_and_unsupported(self):
        l = {"id": "a", "overrides": {"DEPTH": 8}, "elaboration": {"configDigest": "dg"}}
        d = cc.profile_diff(PARAMS, l, {"id": "b", "overrides": {"DEPTH": 8}, "elaboration": {"configDigest": "dg"}})
        self.assertTrue(d["sameIdentity"])
        unknown = cc.profile_diff(PARAMS, {"id": "a", "overrides": {"DEPTH": 8}}, {"id": "b", "overrides": {"DEPTH": 8}})
        self.assertFalse(unknown["sameIdentity"])
        self.assertEqual(d["changes"], {"parameters": [], "widths": [], "requirements": []})
        d = cc.profile_diff(PARAMS, l, {"id": "c", "overrides": {"DEPTH": 1}}, widths={"p": "clog2(DEPTH)"})
        self.assertEqual(d["right"]["widths"]["p"]["status"], "error")
        self.assertEqual(d["unresolvedRefs"], ["PTR_W"])
        bad = cc.profile_diff(PARAMS, l, {"id": "d", "overrides": {"DEPTH": 0}})
        self.assertEqual(bad["right"]["legalStatus"], "illegal")


# docs/44 9.4: profile difference of parameters, widths, instances, obligations and evidence (CFG-D01/D02/D04, 44-AT-03/05)
SOURCE = """module ptr #(parameter int DEPTH = 4) (input logic clk, output logic [(DEPTH>1?$clog2(DEPTH):1)-1:0] wp);
  assign wp = '0;
endmodule
module top #(parameter int DEPTH = 4) (input logic clk);
  logic [(DEPTH>1?$clog2(DEPTH):1)-1:0] w;
  ptr #(.DEPTH(DEPTH)) u (.clk(clk), .wp(w));
  if (DEPTH > 2) begin : big
    logic extra;
  end
endmodule
"""


def elaborate(depth):
    data = dict(sources=[dict(id="A", path="rtl/top.sv", text=SOURCE)], includes=[], tops=["top"], defines={},
                parameters={"DEPTH": depth}, includeDirs=[])
    return elaboration.compile_profile(data)


GENERATE_SOURCE = """module a(input logic clk); endmodule
module b(input logic clk); endmodule
module top #(parameter int SEL = 0) (input logic clk);
  if (SEL == 0) begin : g
    a u (.clk(clk));
  end else begin : g
    b u (.clk(clk));
  end
endmodule
"""


def elaborate_source(text, sel):
    data = dict(sources=[dict(id="A", path="rtl/top.sv", text=text)], includes=[], tops=["top"], defines={},
                parameters={"SEL": sel}, includeDirs=[])
    return elaboration.compile_profile(data)


def side(profile, depth, obligations=(), runs=(), elab="run"):
    return dict(snapshotId="s" + profile, profileId=profile, profile=dict(parameterOverrides={"DEPTH": depth}),
                elaboration=elaborate(depth) if elab == "run" else elab, obligations=list(obligations), runs=list(runs))


def ob(oid, profile, applicability="applicable"):
    return dict(id=oid, profileId=profile, applicability=applicability)


class ConfigurationContract(unittest.TestCase):
    def test_declared_requirement_scope_and_parameter_values_are_compared(self):
        requirements = [
            dict(id="REQ-ONE", revision=1, lifecycle="draft", applicability=dict(profiles=["p1"], condition="p1 only")),
            dict(id="REQ-BOTH", revision=1, applicability=dict(profiles=["p1", "p3"], condition="both")),
            dict(id="REQ-UNKNOWN", applicability={}),
        ]
        a, b = side("p1", 1), side("p3", 3)
        a["requirements"] = b["requirements"] = requirements
        result = cc.diff(a, b)
        self.assertEqual(result["requirementsStatus"], "compared")
        rows = {r["id"]: r for r in result["requirements"]}
        self.assertEqual((rows["REQ-ONE"]["base"], rows["REQ-ONE"]["target"]), ("applicable", "notApplicable"))
        self.assertNotIn("REQ-BOTH", rows)
        self.assertEqual(rows["REQ-UNKNOWN"]["change"], "unknown")
        self.assertTrue(any(p["name"] == "DEPTH" and p["base"] == "1" and p["target"] == "3"
                            for p in result["parameters"]))

    def test_requirement_inventory_missing_is_unknown_and_not_a_removal(self):
        a, b = side("p1", 1), side("p3", 3)
        a["requirements"] = [dict(id="REQ-ONE", applicability=dict(profiles=["p1"], condition="p1"))]
        result = cc.diff(a, b)
        self.assertEqual((result["requirements"], result["requirementsStatus"]), ([], "unknown"))
        b["requirements"] = []
        self.assertEqual(cc.diff(a, b)["requirements"][0]["change"], "removed")
        b["elaboration"] = None
        b["requirements"] = [dict(id="REQ-ONE", applicability=dict(profiles=["p1"], condition="p1"))]
        result = cc.diff(a, b)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["requirements"][0]["target"], "notApplicable")

    def test_port_width(self):
        self.assertEqual(cc.port_width("logic"), 1)
        self.assertEqual(cc.port_width("logic[1:0]"), 2)
        self.assertEqual(cc.port_width("logic[3:0][7:0]"), 32)
        self.assertIsNone(cc.port_width("my_pkg::t"))
        self.assertIsNone(cc.port_width(None))

    def test_depth_1_to_3_changes_parameter_and_pointer_width(self):
        result = cc.diff(side("p1", 1), side("p3", 3))
        self.assertEqual(result["status"], "compared")
        changed = {(r["path"], r["name"]): r for r in result["parameters"]}
        self.assertEqual((changed[("top", "DEPTH")]["base"], changed[("top", "DEPTH")]["target"]), ("1", "3"))
        self.assertEqual(changed[("top", "DEPTH")]["baseOrigin"], "override")
        self.assertEqual(changed[("top.u", "DEPTH")]["baseOrigin"], "unknown")
        wp = next(w for w in result["widths"] if w["path"] == "top.u" and w["port"] == "wp")
        self.assertEqual((wp["baseWidth"], wp["targetWidth"]), (1, 2))

    def test_same_profile_has_no_difference(self):
        result = cc.diff(side("a", 3), side("b", 3))
        self.assertEqual((result["parameters"], result["widths"]), ([], []))

    def test_unelaborated_side_is_unknown_not_equal(self):
        for bad in (None, dict(status="error", items=[]), dict(status="limit", items=[], truncated=True)):
            result = cc.diff(side("a", 3), side("b", 3, elab=bad))
            self.assertEqual(result["status"], "unknown")
            self.assertIn("target", result["reason"])

    def test_unparsable_width_is_unknown(self):
        a, b = side("a", 3), side("b", 3)
        b["elaboration"]["items"][0]["ports"][0]["type"] = "pkg::clk_t"
        widths = cc.diff(a, b)["widths"]
        self.assertEqual(widths[0]["change"], "unknown")
        self.assertIsNone(widths[0]["targetWidth"])

    def test_diff_quarantines_duplicate_paths_and_ports(self):
        a, b = side("a", 1), side("b", 3)
        items = b["elaboration"]["items"]
        items.append(dict(items[0]))
        items[1]["ports"].append(dict(items[1]["ports"][0]))
        result = cc.diff(a, b)
        self.assertTrue(result["partial"])
        self.assertEqual({d["reason"] for d in result["identityDiagnostics"]},
                         {"duplicate_instance_path", "duplicate_port"})
        self.assertFalse(any(p["path"] == items[0]["path"] for p in result["parameters"]))

    def test_identical_unresolved_port_types_remain_unknown(self):
        a, b = side("a", 3), side("b", 3)
        for s in (a, b):
            s["elaboration"]["items"][0]["ports"][0]["type"] = "pkg::t"
        result = cc.diff(a, b)
        self.assertTrue(result["partial"])
        self.assertIn("unknown", [w["change"] for w in result["widths"]])

    def test_obligation_and_evidence_never_cross_profiles(self):
        runs = [dict(id="R1", profileId="a", freshness="current", obligationRefs=["O1", "O2", "O4"]),
                dict(id="R2", profileId="b", freshness="stale", obligationRefs=["O1"])]
        base = side("a", 3, [ob("O1", "a"), ob("O2", "a"), ob("O4", "a")], runs)
        target = side("b", 3, [ob("O1", "b"), ob("O3", "b", "undecided"), ob("O4", "b", "NA")], runs)
        got = {o["id"]: (o["base"], o["target"]) for o in cc.diff(base, target)["obligations"]}
        self.assertEqual(got["O1"], ("runPresent", "notExecuted"))
        self.assertEqual(got["O2"], ("runPresent", "unknown"))
        self.assertEqual(got["O3"], ("unknown", "undecided"))
        self.assertEqual(got["O4"], ("runPresent", "notApplicable"))
        evidence = cc.diff(base, target)["evidence"]
        self.assertEqual([(e["side"], e["id"], e["counts"]) for e in evidence],
                         [("base", "R1", True), ("target", "R2", False)])

    def test_legal_but_unverified_profile_is_not_executed(self):
        target = side("b", 3, [ob("O1", "b")], [])
        self.assertEqual(cc.diff(side("a", 3), target)["obligations"][0]["target"], "notExecuted")

    def test_stale_snapshot_and_duplicate_runs_do_not_execute_obligations(self):
        runs = [dict(id="R", profileId="a", snapshotId="old", freshness="current", obligationRefs=["O"])]
        base = side("a", 3, [ob("O", "a")], runs)
        base["snapshotId"] = "new"
        result = cc.diff(base, side("b", 3))
        self.assertEqual(result["evidence"][0]["freshness"], "stale")
        self.assertFalse(result["evidence"][0]["counts"])
        base["runs"] = [dict(runs[0], snapshotId="new"), dict(runs[0], snapshotId="new")]
        self.assertEqual(cc.diff(base, side("b", 3))["evidence"][0]["freshness"], "unknown")

    def test_instances_added_and_unselected(self):
        a, b = side("a", 1), side("b", 3)
        a["elaboration"]["items"].append(dict(path="top.extra", parent="top", module="x", parameters={}, ports=[], portCount=0))
        result = cc.diff(a, b)
        self.assertEqual(result["instances"]["removed"], ["top.extra"])
        self.assertEqual(cc.diff(b, a)["instances"]["added"], ["top.extra"])
        self.assertEqual(cc.diff(b, a)["instances"]["unselected"], ["top.big"])
        self.assertEqual(cc.diff(a, b)["instances"]["unselected"], [])
        c = side("c", 1)
        self.assertEqual([u["path"] for u in c["elaboration"]["unselected"]], ["top.big"])
        self.assertEqual(cc.diff(b, c)["instances"]["unselected"], ["top.big"])

    def test_generate_branch_module_change_is_detected_from_elaboration(self):
        base = dict(snapshotId="s", profileId="a", profile={}, elaboration=elaborate_source(GENERATE_SOURCE, 0),
                    obligations=[], runs=[])
        same = dict(base, profileId="b", elaboration=elaborate_source(GENERATE_SOURCE, 0))
        other = dict(base, profileId="c", elaboration=elaborate_source(GENERATE_SOURCE, 1))
        self.assertEqual(cc.diff(base, same)["instances"]["changed"], [])
        changed = cc.diff(base, other)["instances"]["changed"]
        self.assertEqual([c["path"] for c in changed], ["top.g.u"])
        self.assertEqual((changed[0]["base"][0], changed[0]["target"][0]), ("a", "b"))
        self.assertEqual(cc.diff(base, other)["instances"]["added"], [])

    def test_partial_when_unresolved(self):
        a, b = side("a", 3), side("b", 3)
        b["elaboration"]["unresolved"] = [dict(kind="package", name="p")]
        self.assertTrue(cc.diff(a, b)["partial"])
        self.assertFalse(cc.diff(a, side("c", 3))["partial"])

    def test_partial_absence_and_unrelated_run_do_not_prove_change_or_execution(self):
        a = side("a", 3, [ob("O1", "a"), ob("O2", "a")],
                 [dict(id="R", profileId="a", freshness="current", obligationRefs=["O1"])])
        b = side("b", 3)
        b["elaboration"]["status"] = "partial"
        b["elaboration"]["items"] = [i for i in b["elaboration"]["items"] if i["path"] != "top.u"]
        result = cc.diff(a, b)
        self.assertNotIn("top.u", result["instances"]["removed"])
        self.assertIn("top.u", result["unresolvedInstances"])
        same = cc.diff(a, side("b", 3))
        self.assertNotEqual(next(o for o in same["obligations"] if o["id"] == "O2")["base"], "runPresent")

    def test_run_results_resolve_only_executed_matching_checkpoints(self):
        patterns = {"P": dict(profiles=["a"], expected=[dict(id="C", obligationRefs=["O1"])])}
        run = dict(profileId="a", results=[dict(patternId="P", checkpointId="C", status="pass"),
                                           dict(patternId="P", checkpointId="C", status="not_run")])
        self.assertEqual(cc.run_obligation_refs(run, patterns), ["O1"])
        self.assertEqual(cc.run_obligation_refs(dict(run, profileId="b"), patterns), [])

    def test_run_for_one_obligation_leaves_other_obligation_of_same_profile_not_executed(self):
        a = side("a", 3, [ob("O1", "a"), ob("O2", "a")],
                 [dict(id="R", profileId="a", freshness="current", obligationRefs=["O1"])])
        got = {o["id"]: o["base"] for o in cc.diff(a, side("b", 3))["obligations"]}
        self.assertEqual(got["O1"], "runPresent")
        self.assertEqual(got["O2"], "notExecuted")

    def test_result_checkpoint_run_marks_only_its_obligation_in_product_shape(self):
        patterns = {"P": dict(profiles=["a", "b"], expected=[dict(id="C1", obligationRefs=["O1"]),
                                                        dict(id="C2", obligationRefs=["O2"])])}
        run_a = dict(id="R", profileId="a", results=[dict(patternId="P", checkpointId="C1", status="pass")])
        run_b = dict(id="S", profileId="b", results=[dict(patternId="P", checkpointId="C2", status="pass")])
        base = side("a", 3, [ob("O1", "a"), ob("O2", "a")],
                    [dict(id="R", profileId="a", freshness="current", obligationRefs=cc.run_obligation_refs(run_a, patterns))])
        target = side("b", 3, [ob("O1", "b"), ob("O2", "b")],
                      [dict(id="S", profileId="b", freshness="current", obligationRefs=cc.run_obligation_refs(run_b, patterns))])
        got = {o["id"]: (o["base"], o["target"]) for o in cc.diff(base, target)["obligations"]}
        self.assertEqual(got["O1"], ("runPresent", "notExecuted"))
        self.assertEqual(got["O2"], ("notExecuted", "runPresent"))

    def test_rtl_change_makes_profile_evidence_stale(self):
        text = "module leaf #(parameter int W=8)(input logic [W-1:0] a); endmodule\nmodule top; leaf u(.a('0)); endmodule\n"

        def elaborated(source):
            data = dict(sources=[dict(id="A1", path="rtl/v.sv", text=source)], includes=[], includeDirs=[],
                        hasIncludes=False, tops=["top"], defines={}, parameters={})
            result = elaboration.compile_profile(data)
            result["configDigest"] = elaboration.config_digest(data)
            return result

        before = dict(id="a", snapshotId="s", elaboration=elaborated(text))
        after = dict(id="a", snapshotId="s", elaboration=elaborated(text + "// revised\n"))
        other = dict(id="b", snapshotId="s", elaboration=elaborated(text))
        self.assertNotEqual(before["elaboration"]["configDigest"], after["elaboration"]["configDigest"])
        identity = cc.profile_diff({}, before, other)["left"]["identity"]
        evidence = [dict(id="E1", profileRef="a", snapshotId="s", profileIdentity=identity, result="pass",
                         requirementRef="R1")]
        self.assertEqual(len(cc.profile_diff({}, before, other, evidence=evidence)["left"]["evidence"]), 1)
        stale = cc.profile_diff({}, after, other, evidence=evidence)
        self.assertEqual(stale["left"]["evidence"], [])
        self.assertNotEqual(stale["left"]["identity"], identity)
        self.assertFalse(stale["sameIdentity"])

    def test_unknown_dependency_identity_never_makes_evidence_current(self):
        no_elab_a = dict(id="a", snapshotId="s")
        no_elab_b = dict(id="b", snapshotId="s")
        identity = cc.profile_diff({}, no_elab_a, no_elab_b)["left"]["identity"]
        evidence = [dict(id="E1", profileRef="a", snapshotId="s", profileIdentity=identity, result="pass",
                         requirementRef="R1")]
        diff = cc.profile_diff({}, no_elab_a, no_elab_b, evidence=evidence)
        self.assertEqual(diff["left"]["evidence"], [])
        self.assertFalse(diff["left"]["dependencyKnown"])
        self.assertFalse(diff["sameIdentity"])


if __name__ == "__main__":
    unittest.main()
