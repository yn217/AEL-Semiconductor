"""#339: docs/44 acceptance (44-AT-01..05, CFG-D01..D05) on isolated in-memory fixtures.

Expected values come from the docs/44 text through the small reference rules in this file, not from
configuration_contract's output. AT-04 checks explicit anchor resolution in the viewer.
Passing here is not acceptance: independent review is still required (docs/11 section 5, docs/35).
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import configuration_contract as cc
import configuration_exploration as ce
import model_loader

CONTRACT = ROOT / "tests" / "contracts" / "hardware-domain-detail-part1.json"
DEPTH_CAND = dict(id="DEPTH", legalDomain=dict(min=1, max=16), defaultValue=8)


def ref_ptr_width(depth):
    """Reference: bits to address `depth` entries, at least 1 bit (CFG-D01 DEPTH=1 -> 1, CFG-D02 DEPTH=3 -> 2)."""
    bits = 0
    while (1 << bits) < depth:
        bits += 1
    return max(1, bits)


def params(expr="max(1, clog2(DEPTH))"):
    return {"DEPTH": {"type": "UInt", "minimum": 1, "default": 8},
            "PTR_W": {"type": "UInt", "derivedExpr": expr}}


def status(result, name):
    return result["parameters"][name]["legalStatus"]


def candidate(result, kind):
    return next(c for c in result["candidates"] if c["kind"] == kind)


class ContractIds(unittest.TestCase):
    def test_contract_lists_cfg_ids_unrun(self):
        cases = {c["id"]: c for c in json.loads(CONTRACT.read_text(encoding="utf-8"))["cases"]}
        for n in range(1, 6):
            self.assertEqual(cases["CFG-D0%d" % n]["status"], "not_run")


class Cfg01to05(unittest.TestCase):
    def test_d01_depth_one_pointer_width_one(self):
        r = cc.resolve(params(), {"DEPTH": 1})
        self.assertEqual(r["parameters"]["PTR_W"]["value"], ref_ptr_width(1))
        self.assertEqual(ref_ptr_width(1), 1)

    def test_d01_fault_zero_width_is_not_reported_as_a_legal_width(self):
        r = cc.resolve(params(expr="clog2(DEPTH)"), {"DEPTH": 1})
        self.assertNotEqual(status(r, "PTR_W"), "legal")
        self.assertNotEqual(r["status"], "legal")

    def test_d02_depth_three_pointer_width_two_and_non_power_of_two_is_legal(self):
        r = cc.resolve(params(), {"DEPTH": 3})
        self.assertEqual(r["status"], "legal")
        self.assertEqual(r["parameters"]["PTR_W"]["value"], ref_ptr_width(3))
        self.assertEqual(ref_ptr_width(3), 2)

    def test_d02_fault_wrong_width_expression_is_detected_against_reference(self):
        r = cc.resolve(params(expr="clog2(DEPTH) - 1"), {"DEPTH": 3})
        value = r["parameters"]["PTR_W"].get("value")
        self.assertEqual(value, 1)
        self.assertNotEqual(value, ref_ptr_width(3))

    def test_d03_zero_is_illegal_for_domain_ge_one_and_one_is_legal(self):
        self.assertEqual(status(cc.resolve(params(), {"DEPTH": 0}), "DEPTH"), "illegal")
        self.assertEqual(status(cc.resolve(params(), {"DEPTH": 1}), "DEPTH"), "legal")

    def test_d03_illegal_input_does_not_make_the_result_legal(self):
        r = cc.resolve(params(), {"DEPTH": 0})
        self.assertNotEqual(r["status"], "legal")

    def test_d04_legal_unverified_profile_is_not_run_not_passed(self):
        cand = candidate(ce.explore([DEPTH_CAND]), "min")
        self.assertEqual((cand["legalStatus"], cand["explorationStatus"]), ("legal", "unexplored"))
        done = candidate(ce.explore([DEPTH_CAND], evaluated={cand["id"]}), "min")
        self.assertEqual(done["explorationStatus"], "explored")

    def test_d04_fault_illegal_candidate_is_not_legal(self):
        self.assertEqual(candidate(ce.explore([DEPTH_CAND]), "below_min")["legalStatus"], "illegal")

    def test_d05_cycle_is_diagnosed_with_path_and_no_values(self):
        cyc = {"A": {"type": "UInt", "derivedExpr": "B+1"}, "B": {"type": "UInt", "derivedExpr": "A+1"}}
        r = cc.resolve(cyc)
        self.assertEqual(r["order"]["status"], "cycle")
        self.assertEqual(set(r["order"]["cycle"]), {"A", "B"})
        self.assertNotIn("value", r["parameters"]["A"])
        self.assertEqual(r["status"], "unknown")

    def test_d05_normal_chain_has_no_cycle(self):
        self.assertEqual(cc.dependency_order(params())["order"], ["DEPTH", "PTR_W"])


class At01Boundaries(unittest.TestCase):
    def test_min_nonpow2_max_widths_match_reference(self):
        for depth in (1, 3, 5, 16):
            r = cc.resolve(params(), {"DEPTH": depth}, [{"predicateText": "DEPTH <= 16"}])
            self.assertEqual(r["status"], "legal", depth)
            self.assertEqual(r["parameters"]["PTR_W"]["value"], ref_ptr_width(depth), depth)

    def test_fault_above_max_and_below_min_are_illegal(self):
        c = [{"predicateText": "DEPTH <= 16"}]
        self.assertEqual(cc.resolve(params(), {"DEPTH": 17}, c)["status"], "illegal")
        self.assertEqual(cc.resolve(params(), {"DEPTH": 0}, c)["status"], "illegal")


class At02FaultInjection(unittest.TestCase):
    def test_conflicting_constraints_are_reported_with_reason(self):
        c = [{"predicateText": "DEPTH <= 4", "reason": "small"}, {"predicateText": "DEPTH >= 8", "reason": "big"}]
        r = cc.resolve(params(), {"DEPTH": 6}, c)
        self.assertEqual(r["status"], "illegal")
        self.assertEqual([x["reason"] for x in r["constraints"] if x["legalStatus"] == "illegal"], ["small", "big"])

    def test_missing_obligation_is_shown_as_unmapped(self):
        obligations = [dict(id="OB-1", parameterRefs=["DEPTH"], candidateKinds=["min"])]
        r = ce.explore([DEPTH_CAND], obligations=obligations)
        self.assertEqual((candidate(r, "min")["obligationStatus"], candidate(r, "max")["obligationStatus"]),
                         ("mapped", "unmapped"))

    def test_dangling_reference_is_detected_by_loader(self):
        base = dict(schemaVersion=1, revision=1, lifecycle="draft", profileId="default",
                    baseSnapshotId="S1", instancePath=["top"], sourceAnchorRefs=["A-1"])
        p = dict(base, id="P", kind="Parameter", name="D", typeRef="T",
                 legalDomain=dict(type="integerRange", minimum="1", maximum=None),
                 defaultValue=dict(type="integer", value="1"), dependencyRefs=["P-NONE"],
                 derivedExprRef=None, sourceAnchors=["A-1"])
        self.assertEqual(model_loader.check_configuration_records([p])[0]["rule"], "unresolved-ref")
        p["dependencyRefs"] = []
        self.assertEqual(model_loader.check_configuration_records([p]), [])

    def test_legal_result_has_no_findings(self):
        r = cc.resolve(params(), {"DEPTH": 4}, [{"predicateText": "DEPTH <= 16", "reason": "max"}])
        self.assertEqual(cc.findings(r), [])

    def test_missing_default_and_undecidable_constraint_are_listed_with_reason(self):
        r = cc.resolve({"N": {"type": "UInt"}}, constraints=[{"predicateText": "N > 1", "reason": "min"}])
        found = cc.findings(r)
        self.assertIn(dict(kind="parameter", name="N", legalStatus="unknown", reason="no default and no override"),
                      found)
        self.assertEqual([(f["kind"], f["legalStatus"], f["reason"]) for f in found if f["kind"] == "constraint"],
                         [("constraint", "unknown", "min")])

    def test_report_gives_reason_for_unknown_parameter_and_constraint(self):
        param = dict(id="P-DEPTH", profileId="P1", name="DEPTH", typeRef="T-UINT", legalDomain=dict(type="unknown"),
                     defaultValue=dict(type="unknown"), dependencyRefs=[], derivedExprRef=None)
        con = dict(id="C-MIN", profileId="P1", predicateRef="PR-1", reason="min depth")
        r = cc.profile_report("P1", [param], [con], [])
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(r["findings"], [
            dict(kind="parameter", name="P-DEPTH", legalStatus="unknown", reason="type is missing or not supported"),
            dict(kind="constraint", index=0, ref="C-MIN", legalStatus="unknown", reason="min depth",
                 detail="no predicate text")])

    def test_profile_without_parameter_records_is_unknown_not_legal(self):
        r = cc.profile_report("P1", [], [], [])
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(r["findings"][0]["reason"], "no parameter records for this profile")

    def test_illegal_parameter_is_listed_and_its_constraint_stays_undecided(self):
        r = cc.resolve(params(), {"DEPTH": 0}, [{"predicateText": "DEPTH >= 1", "reason": "min depth"}])
        found = cc.findings(r)
        self.assertIn("DEPTH", [f["name"] for f in found if f["kind"] == "parameter" and f["legalStatus"] == "illegal"])
        self.assertEqual([(f["legalStatus"], f["reason"]) for f in found if f["kind"] == "constraint"],
                         [("unknown", "min depth")])


class At03UnknownVsZeroVsNotApplicable(unittest.TestCase):
    def test_undefined_is_unknown_and_not_zero(self):
        r = cc.resolve({"N": {"type": "UInt"}})
        self.assertEqual(status(r, "N"), "unknown")
        self.assertNotIn("value", r["parameters"]["N"])
        z = cc.resolve({"N": {"type": "UInt", "default": 0}})
        self.assertEqual((status(z, "N"), z["parameters"]["N"]["value"]), ("legal", 0))

    def test_unevaluable_constraint_is_unknown_not_illegal(self):
        r = cc.resolve(params(), {"DEPTH": 4}, [{"predicateText": "OTHER > 1"}])
        self.assertEqual(r["constraints"][0]["legalStatus"], "unknown")

    def test_not_applicable_is_distinct_from_unexplored(self):
        c = candidate(ce.explore([dict(id="X", legalDomain={})]), "min")
        self.assertEqual((c["explorationStatus"], c["legalStatus"]), ("undetermined", "unknown"))
        self.assertTrue(c["undeterminedReason"])
        self.assertEqual(candidate(ce.explore([DEPTH_CAND]), "min")["explorationStatus"], "unexplored")

    def test_unknown_space_gives_no_coverage_rate(self):
        self.assertIsNone(cc.coverage(None, ["a"])["rate"])
        self.assertEqual(cc.coverage(4, ["a"])["rate"], 0.25)


class At04GuiNavigation(unittest.TestCase):
    def test_viewer_has_a_configuration_view(self):
        app = (ROOT / "viewer/app/app.js").read_text(encoding="utf-8")
        view = (ROOT / "viewer/features/contracts/configuration-contract.mjs").read_text(encoding="utf-8")
        self.assertIn("configuration-contract.mjs", app)
        self.assertIn("setupConfigurationContract(configurationButton", app)
        self.assertIn("/api/configuration-diff/", view)
        self.assertIn("configurationRows(result)", view)

    def test_serve_exposes_a_configuration_endpoint(self):
        text = (ROOT / "src/sael/server/app.py").read_text(encoding="utf-8")
        self.assertIn(r'/api/configuration-diff/([a-f0-9]{64})/([a-f0-9]{64})', text)

    def test_findings_route_is_served_and_called_by_viewer(self):
        text = (ROOT / "src/sael/server/app.py").read_text(encoding="utf-8")
        view = (ROOT / "viewer/features/contracts/configuration-contract.mjs").read_text(encoding="utf-8")
        self.assertIn(r'/api/configuration-findings/([a-f0-9]{64})', text)
        self.assertIn("'/api/configuration-findings/'", view)

    def test_findings_route_rejects_a_path_that_is_not_a_snapshot_id(self):
        import re
        pattern = r"/api/configuration-findings/([a-f0-9]{64})"
        self.assertIsNone(re.fullmatch(pattern, "/api/configuration-findings/../../etc"))
        self.assertIsNotNone(re.fullmatch(pattern, "/api/configuration-findings/" + "a" * 64))

    def test_view_navigates_to_source_and_rtl_both_ways(self):
        import subprocess
        result = subprocess.run(["node", str(ROOT / "tests/configuration_navigation_339.test.mjs")],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class At05Staleness(unittest.TestCase):
    def test_core_decides_whether_evidence_is_current_for_profile_and_snapshot(self):
        check = getattr(cc, "is_current", None)
        self.assertIsNotNone(check, "NOT IMPLEMENTED: no profile/snapshot currency check in configuration_contract")
        ev = dict(profile="P1", snapshot="S1")
        self.assertTrue(check(ev, "P1", "S1"))
        self.assertFalse(check(ev, "P2", "S1"))
        self.assertFalse(check(ev, "P1", "S2"))

    def test_currency_is_not_claimed_when_an_id_is_missing(self):
        self.assertFalse(cc.is_current({}, None, None))
        self.assertFalse(cc.is_current(dict(profile="P1", snapshot="S1"), "P1", None))
        self.assertFalse(cc.is_current(dict(profile=None, snapshot=None), "P1", "S1"))

    def test_resolve_result_records_profile_and_snapshot(self):
        r = cc.resolve(params(), {"DEPTH": 4}, profile="P1", snapshot="S1")
        self.assertEqual((r["profile"], r["snapshot"]), ("P1", "S1"))

    def test_resolve_without_ids_keeps_them_unknown(self):
        r = cc.resolve(params(), {"DEPTH": 4})
        self.assertIn("profile", r)
        self.assertIsNone(r["profile"])
        self.assertIsNone(r["snapshot"])

    def test_resolve_output_is_current_only_for_its_own_ids(self):
        r = cc.resolve(params(), {"DEPTH": 4}, profile="P1", snapshot="S1")
        self.assertTrue(cc.is_current(r, "P1", "S1"))
        self.assertFalse(cc.is_current(r, "P2", "S1"))


class IdFormatMatchesCanonicalSchema(unittest.TestCase):
    def test_candidate_id_profile_and_anchor_patterns_equal_record_schema(self):
        cand = json.loads((ROOT / "contracts" / "schemas" / "configuration-contract-candidate.schema.json").read_text(encoding="utf-8"))
        canon = json.loads((ROOT / "contracts" / "schemas" / "record.schema.json").read_text(encoding="utf-8"))
        cd, kd = cand["$defs"], canon["$defs"]
        self.assertEqual(cd["id"]["pattern"], kd["id"]["pattern"])
        self.assertEqual(cd["profileName"]["pattern"], kd["profile"]["pattern"])
        self.assertEqual(cd["common"]["properties"]["sourceAnchorRefs"], {"$ref": "#/$defs/idList"})
        self.assertEqual(cd["idList"]["items"], {"$ref": "#/$defs/id"})
        self.assertTrue(cd["idList"]["uniqueItems"])
        self.assertEqual(cd["common"]["properties"]["instancePath"], dict(
            type="array", items=dict(type="string", minLength=1), minItems=1))

    def test_fault_lowercase_id_is_rejected_by_both_patterns(self):
        import re
        for schema in ("configuration-contract-candidate", "record"):
            doc = json.loads((ROOT / "contracts" / "schemas" / (schema + ".schema.json")).read_text(encoding="utf-8"))
            pattern = doc["$defs"]["id"]["pattern"]
            self.assertTrue(re.match(pattern, "P-1"))
            self.assertFalse(re.match(pattern, "p-1"))
            self.assertFalse(re.match(pattern, "1P"))


if __name__ == "__main__":
    unittest.main()
