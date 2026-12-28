from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import elaboration
import variant_diff

LEAF = ("module leaf #(parameter int WIDTH=8)(input logic [WIDTH-1:0] a, output logic [WIDTH-1:0] y);"
        " assign y=a; endmodule\nmodule top; leaf u(.a('0)); endmodule\n")


def compile_with(width, text=LEAF):
    data = dict(sources=[dict(id="A1", path="rtl/v.sv", text=text)], includes=[], includeDirs=[], hasIncludes=False,
                tops=["top"], defines={}, parameters={})
    if width is not None:
        data["parameters"] = {}
        data["sources"][0]["text"] = text.replace("leaf u(", "leaf #(.WIDTH(%s)) u(" % width)
    result = elaboration.compile_profile(data)
    result["configDigest"] = elaboration.config_digest(data)
    return result


def fake(status="elaborated", paths=("top",), params=None, digest="d"):
    items = [dict(path=p, module="m", parameters=dict(params or {}), ports=[]) for p in paths]
    return dict(status=status, items=items, configDigest=digest)


class VariantDiffTests(unittest.TestCase):
    def test_two_profiles_of_one_module_differ_in_width_and_port_type(self):
        left = dict(profile="w8", result=compile_with(8))
        right = dict(profile="w16", result=compile_with(16))
        self.assertEqual(left["result"]["status"], "elaborated")
        diff = variant_diff.diff_profiles(left, right)
        kinds = {(c["kind"], c["path"]) for c in diff["changes"]}
        self.assertIn(("parameter", "top.u"), kinds)
        self.assertIn(("port_type", "top.u"), kinds)
        param = next(c for c in diff["changes"] if c["kind"] == "parameter")
        self.assertEqual((param["left"], param["right"]), ("8", "16"))
        self.assertEqual(diff["unresolvedRefs"], [])

    def test_identical_profiles_have_no_changes(self):
        a = dict(profile="a", result=compile_with(8))
        b = dict(profile="b", result=compile_with(8))
        self.assertEqual(variant_diff.diff_profiles(a, b)["changes"], [])

    def test_applicability_differs_and_unknown_is_not_not_applicable(self):
        l = dict(profile="a", result=fake(), applicability={"R1": "applies", "R2": "unknown"})
        r = dict(profile="b", result=fake(), applicability={"R1": "not_applicable", "R2": "unknown"})
        changes = variant_diff.diff_profiles(l, r)["changes"]
        self.assertEqual(changes, [dict(kind="applicability", requirement="R1", left="applies", right="not_applicable")])
        missing = variant_diff.diff_profiles(dict(l, applicability={"R3": "unknown"}), dict(r, applicability={"R3": "not_applicable"}))
        self.assertEqual(missing["changes"][0]["left"], "unknown")

    def test_partial_elaboration_never_reports_deletion(self):
        l = dict(profile="a", result=fake(paths=("top", "top.u")))
        r = dict(profile="b", result=fake(status="partial", paths=("top",)))
        diff = variant_diff.diff_profiles(l, r)
        self.assertFalse([c for c in diff["changes"] if c["kind"].startswith("instance_")])
        self.assertTrue(any(u["path"] == "top.u" for u in diff["unresolvedRefs"]))
        complete = variant_diff.diff_profiles(l, dict(r, result=fake(paths=("top",))))
        self.assertEqual([c["kind"] for c in complete["changes"]], ["instance_removed"])

    def test_error_profile_is_unresolved_not_a_diff(self):
        bad = dict(profile="b", result=dict(status="error", items=[]))
        diff = variant_diff.diff_profiles(dict(profile="a", result=fake()), bad)
        self.assertEqual([c["kind"] for c in diff["changes"]], [])
        self.assertTrue(diff["unresolvedRefs"])

    def test_different_definition_at_same_path_is_a_candidate(self):
        l = dict(profile="a", result=fake())
        r = dict(profile="b", result=fake())
        r["result"]["items"][0]["module"] = "other"
        diff = variant_diff.diff_profiles(l, r)
        self.assertEqual(diff["changes"], [])
        self.assertEqual(diff["unresolvedRefs"][0]["path"], "top")

    def test_evidence_of_changed_input_is_stale_and_other_profile_is_separate(self):
        ev = [dict(id="E1", profile="w8", configDigest="d1"), dict(id="E2", profile="w16", configDigest="d2"),
              dict(id="E3", profile="w8", configDigest="old")]
        split = variant_diff.split_evidence("w8", dict(configDigest="d1"), ev)
        self.assertEqual([e["id"] for e in split["current"]], ["E1"])
        self.assertEqual([e["id"] for e in split["stale"]], ["E2", "E3"])
        none = variant_diff.split_evidence("w8", dict(), ev)
        self.assertEqual(none["current"], [])

    def test_reuse_is_unverified_across_profiles_by_default(self):
        ev = [dict(id="E1", profile="w8", configDigest="d1")]
        target = dict(configDigest="d2")
        p = variant_diff.reuse_proposals(ev, "w16", target, ["O1"])
        self.assertEqual(p[0]["status"], "unverified")
        self.assertEqual(variant_diff.reuse_proposals(ev, "w8", dict(configDigest="d1"), ["O1"])[0]["status"],
                         "same_input_redisplay")
        self.assertEqual(variant_diff.reuse_proposals(ev, "w8", dict(configDigest="d9"), ["O1"])[0]["status"], "unverified")
        ev[0]["reuse"] = {"O1": dict(reviewRef="REV1")}
        self.assertEqual(variant_diff.reuse_proposals(ev, "w16", target, ["O1"])[0]["status"], "unverified")
        ev[0]["reuse"] = {"O1": dict(reviewRef="REV1", assumptionMappingRefs=["M1"])}
        got = variant_diff.reuse_proposals(ev, "w16", target, ["O1", "O2"])
        self.assertEqual([x["status"] for x in got], ["derived_reviewed", "unverified"])
        self.assertEqual(ev[0]["profile"], "w8")

    def test_reuse_without_dependency_identity_is_not_reusable(self):
        no_source_digest = [dict(id="E1", profile="w8")]
        self.assertEqual(variant_diff.reuse_proposals(no_source_digest, "w16", dict(configDigest="d2"), ["O1"])[0]["status"],
                         "dependency_unknown")
        ev = [dict(id="E1", profile="w8", configDigest="d1")]
        self.assertEqual(variant_diff.reuse_proposals(ev, "w16", dict(), ["O1"])[0]["status"], "dependency_unknown")

    def test_reuse_proposal_carries_dependency_closure_digest(self):
        ev = [dict(id="E1", profile="w8", configDigest="d1",
                   reuse={"O1": dict(reviewRef="REV1", assumptionMappingRefs=["M1"], dependencyClosureDigest="c1")})]
        got = variant_diff.reuse_proposals(ev, "w16", dict(configDigest="d2"), ["O1"])[0]
        self.assertEqual((got["status"], got["dependencyClosureDigest"]), ("derived_reviewed", "c1"))

    def test_parameter_diagnostics(self):
        codes = lambda b: [d["code"] for d in variant_diff.parameter_diagnostics([b])]
        self.assertEqual(codes(dict(instance="top", parameter="W", value="0", widthOf="a")), ["zero_width"])
        self.assertEqual(codes(dict(instance="top", parameter="W", value="8", widthOf="a")), [])
        self.assertEqual(codes(dict(instance="top", parameter="L", value="4", local=True, override=True)), ["localparam_override"])
        self.assertEqual(codes(dict(instance="top", parameter="W", value="abc", type="int")), ["type_mismatch"])
        self.assertEqual(codes(dict(instance="top", parameter="W", value=None)), ["unresolved"])

    def test_real_profiles_separate_width_applicability_and_current_evidence(self):
        left_result, right_result = compile_with(8), compile_with(16)
        left = dict(profile="w8", result=left_result, applicability={"R1": "applies"})
        right = dict(profile="w16", result=right_result, applicability={"R1": "not_applicable"})
        diff = variant_diff.diff_profiles(left, right)
        kinds = {(c["kind"], c.get("requirement") or c.get("path")) for c in diff["changes"]}
        self.assertIn(("parameter", "top.u"), kinds)
        self.assertIn(("applicability", "R1"), kinds)
        self.assertEqual(diff["unresolvedRefs"], [])
        evidence = [dict(id="E1", profile="w8", configDigest=left_result["configDigest"])]
        self.assertEqual([e["id"] for e in variant_diff.split_evidence("w8", left_result, evidence)["current"]], ["E1"])
        right_split = variant_diff.split_evidence("w16", right_result, evidence)
        self.assertEqual(right_split["current"], [])
        self.assertEqual([e["id"] for e in right_split["stale"]], ["E1"])
        proposal = variant_diff.reuse_proposals(evidence, "w16", right_result, ["O1"])[0]
        self.assertEqual(proposal["status"], "unverified")
        self.assertNotEqual(proposal["status"], "same_input_redisplay")


if __name__ == "__main__":
    unittest.main()

class AmbiguousVariantPathTest(unittest.TestCase):
    def test_duplicate_instance_paths_do_not_become_changes(self):
        a = dict(profile="a", result=fake(paths=("top", "top")))
        b = dict(profile="b", result=fake(paths=("top",)))
        result = variant_diff.diff_profiles(a, b)
        self.assertEqual(result["changes"], [])
        self.assertEqual(result["unresolvedRefs"][0]["path"], "top")
