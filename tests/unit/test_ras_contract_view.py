"""#348 docs/46 §9.4 GUI wiring: read view built from records via ras_contract, route/OpenAPI/viewer wiring."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import ras_view_model as rv

S, P = "a" * 64, "rtl"


def rec(rid, kind, **extra):
    return dict(dict(id=rid, kind=kind, snapshotId=S, profileId=P, instancePath=["top"], sourceAnchorRefs=["ANC-1"],
                     approval="draft"), **extra)


def prot(**over):
    return rec("PROT-1", "Protection", **dict(dict(protectedRefs=["SIG"], codeKind="SECDED", dataBits=4, checkBits=4,
               guaranteedDetection=2, guaranteedCorrection=1, layoutRef="unknown"), **over))


def fault(rid="FI-1", bits=(1,), **over):
    return rec(rid, "FaultInjection", **dict(dict(targetRef="PROT-1", bitPositions=list(bits), eventRef="E",
               injectionKind="flip", seed=1), **over))


def statuses(item):
    return {r["aspect"]: r["status"] for r in item["rows"]}


class ReadView(unittest.TestCase):
    def test_comparison_requires_unique_current_scoped_source(self):
        comparison = dict(faultRef="FI-1", snapshotId=S, profileId=P, instancePath=["top"],
                          sourceAnchorRefs=["ANC-1"], expected={"correctedValue": "data"},
                          observed={"snapshot": S, "profile": P, "injectedBits": [1], "correctedValue": "data"})
        def read(entries, anchors=("ANC-1",)):
            return rv.read_view(S, P, [prot(), fault()], comparisons=entries, anchor_ids=anchors)["injections"][0]
        item = read([comparison])
        self.assertEqual(item["comparisonState"], "current")
        self.assertEqual(statuses(item)["correctedValue"], "match")
        self.assertEqual(item["comparisonAnchorRefs"], ["ANC-1"])
        for entries, anchors in (([comparison, comparison], ("ANC-1",)), ([comparison], ())):
            item = read(entries, anchors)
            self.assertEqual(item["comparisonState"], "unknown")
            self.assertEqual(statuses(item)["correctedValue"], "unknown")
        item = read([dict(comparison, snapshotId="old")])
        self.assertEqual((item["comparisonState"], item["stale"]), ("stale", True))
        self.assertEqual(set(statuses(item).values()), {"unknown"})

    def test_duplicate_protection_is_ambiguous_and_stale_class_is_unknown(self):
        item = rv.read_view(S, P, [prot(), prot(guaranteedCorrection=0), fault()])["injections"][0]
        self.assertEqual(item["findings"][0]["code"], "TARGET_PROTECTION_AMBIGUOUS")
        item = rv.read_view(S, P, [prot(snapshotId="old"), fault()])["injections"][0]
        self.assertEqual((item["stale"], item["expectedClass"]), (True, "unknown"))

    def test_injection_row_matches_stated_bits_and_everything_else_is_unknown(self):
        v = rv.read_view(S, P, [prot(), fault()])
        self.assertEqual((v["status"], v["controls"], len(v["injections"])), ("ok", [], 1))
        item = v["injections"][0]
        self.assertEqual((item["id"], item["run"], item["expectedClass"], item["stale"]), ("FI-1", "injection", "corrected", False))
        self.assertEqual(statuses(item), dict(injectedBits="unknown", correctedValue="unknown", syndromeClass="unknown",
                                              notification="unknown", log="unknown"))
        self.assertEqual(item["rows"][0]["expected"], [1])

    def test_unknown_guarantee_is_not_classified(self):
        v = rv.read_view(S, P, [prot(guaranteedCorrection="unknown"), fault()])
        self.assertEqual(v["injections"][0]["expectedClass"], "unknown")

    def test_outside_guarantee_is_flagged_and_never_a_verdict(self):
        v = rv.read_view(S, P, [prot(), fault(bits=(0, 1, 2))])
        item = v["injections"][0]
        self.assertEqual(item["expectedClass"], "out_of_guarantee")
        self.assertIn("OUT_OF_GUARANTEE", [f["code"] for f in item["findings"]])
        self.assertTrue(all(r["status"] == "unknown" for r in item["rows"] if r["aspect"] != "injectedBits"))

    def test_bad_bits_boundary_out_of_range_and_duplicate(self):
        item = rv.read_view(S, P, [prot(), fault(bits=(8,))])["injections"][0]
        self.assertIn("BIT_OUT_OF_RANGE", [f["code"] for f in item["findings"]])
        item = rv.read_view(S, P, [prot(), fault(bits=(1, 1))])["injections"][0]
        self.assertIn("DUPLICATE_BIT", [f["code"] for f in item["findings"]])
        item = rv.read_view(S, P, [prot(), fault(bits="x")])["injections"][0]
        self.assertTrue(all(r["status"] == "unknown" for r in item["rows"]))

    def test_other_snapshot_or_profile_is_stale_with_unknown_rows(self):
        for over in (dict(snapshotId="b" * 64), dict(profileId="gate")):
            v = rv.read_view(S, P, [prot(), fault(**over)])
            item = v["injections"][0]
            self.assertTrue(item["stale"])
            self.assertEqual(set(statuses(item).values()), {"unknown"})
            v = rv.read_view(S, P, [prot(**over), fault()])
            self.assertTrue(v["injections"][0]["stale"])
            self.assertEqual(set(statuses(v["injections"][0]).values()), {"unknown"})

    def test_finding_evidence_names_the_source_anchor_of_the_injection(self):
        located = fault(span={"start": 1, "end": 4})
        self.assertEqual(rv.read_view(S, P, [prot(), located])["injections"][0]["findings"], [])
        item = rv.read_view(S, P, [located])["injections"][0]
        self.assertEqual(item["findings"], [dict(code="TARGET_PROTECTION_MISSING", id="FI-1", anchorRef="ANC-1",
                                                 span={"start": 1, "end": 4})])

    def test_exclusion_with_reason_and_anchor_is_not_applicable(self):
        item = rv.read_view(S, P, [prot(), fault(outOfScope=True, outOfScopeReason="not injected in this IP")])["injections"][0]
        self.assertEqual((item["applicability"], item["execution"], item["exclusionReason"], item["anchorRef"]),
                         ("not_applicable", "notRecorded", "not injected in this IP", "ANC-1"))
        self.assertEqual(item["rows"], [])

    def test_exclusion_without_reason_stays_applicable_by_its_own_judgement(self):
        item = rv.read_view(S, P, [prot(), fault(outOfScope=True, outOfScopeReason=" ")])["injections"][0]
        self.assertEqual(item["applicability"], "applicable")
        self.assertNotIn("exclusionReason", item)

    def test_missing_protection_target_and_empty_records(self):
        v = rv.read_view(S, P, [fault()])
        self.assertEqual([f["code"] for f in v["injections"][0]["findings"]], ["TARGET_PROTECTION_MISSING"])
        self.assertEqual(rv.read_view(S, P, [])["status"], "unknown")
        self.assertEqual(rv.read_view(S, P, [None, {"kind": "Protection"}])["status"], "unknown")


class Wiring(unittest.TestCase):
    def test_openapi_documents_route_served_by_serve(self):
        spec = json.loads((ROOT / "contracts/api/openapi.json").read_text(encoding="utf-8"))
        self.assertIn("/api/ras/{snapshot}", spec["paths"])
        self.assertIn("/api/ras/", (ROOT / "src/sael/server/app.py").read_text(encoding="utf-8"))

    def test_app_imports_viewer_module_which_calls_the_api(self):
        app = (ROOT / "viewer/app/app.js").read_text(encoding="utf-8")
        self.assertIn("features/contracts/ras-contract.mjs", app)
        self.assertIn("setupRasContract", app)
        self.assertIn("/api/ras/", (ROOT / "viewer/features/contracts/ras-contract.mjs").read_text(encoding="utf-8"))

    def test_node_viewer_test(self):
        r = subprocess.run(["node", str(ROOT / "tests/ras_contract.test.mjs")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_browser_script_exists_and_is_unexecuted_here(self):
        self.assertTrue((ROOT / "tests/workbench_ras_contract_browser.cjs").is_file())


if __name__ == "__main__":
    unittest.main()
