"""Real examples/soc_eval oracles and manifest run through soc_evaluation_fixture (docs/99 8.2, #560)."""
import copy, json, sys, unittest
from unittest.mock import patch
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
import soc_evaluation_fixture as fx

FIX = ROOT / "examples" / "soc_eval"
MANIFEST = json.loads((FIX / "manifest.json").read_text(encoding="utf-8"))
ORACLES = fx.load_oracles(FIX / "oracles")
BRIDGE = (FIX / "specs" / "bridge-contract.md").read_text(encoding="utf-8")


class RealManifest(unittest.TestCase):
    def test_oracle_reference_binding_and_independent_sources(self):
        manifest = copy.deepcopy(MANIFEST)
        manifest["oracleRefs"][0]["kind"] = "trace_span"
        manifest["oracleRefs"][0]["targetRefs"] = ["wrong_target"]
        codes = {f["code"] for f in fx.check_manifest(manifest, ORACLES)}
        self.assertTrue({"ORACLE_REF_KIND_MISMATCH", "ORACLE_REF_TARGET_MISMATCH"} <= codes)
        oracles = copy.deepcopy(ORACLES)
        oracles["functional"][0]["sourceAnchors"][0]["file"] = "examples/axi_write_arbiter/rtl/axi_write_arbiter.sv"
        with patch.object(fx, "load_oracles", return_value=oracles):
            codes = {f["code"] for f in fx.audit_fixture(FIX, ROOT)["findings"]}
        self.assertIn("ORACLE_SOURCE_NOT_PINNED_SPEC", codes)

    def test_manifest_resolves_oracle_refs_and_separates_kinds(self):
        self.assertEqual(fx.check_manifest(MANIFEST, ORACLES), [])
        self.assertEqual({o["id"] for o in ORACLES["functional"]},
                         {"ORC-AXI-LEDGER", "ORC-CDC-QUEUE", "ORC-MSHR-TABLE", "ORC-NOC-CREDIT-LEDGER"})
        self.assertEqual([o["id"] for o in ORACLES["trace_span"]], ["ORC-BRIDGE-ASSUMPTIONS"])
        kinds = {r["id"]: r["kind"] for r in MANIFEST["oracleRefs"]}
        for k, items in ORACLES.items():
            for o in items:
                self.assertEqual(kinds[o["id"]], k)

    def test_unresolved_ref_and_mixed_kind_rejected(self):
        m = copy.deepcopy(MANIFEST); m["oracleRefs"].append({"id": "ORC-NONE"})
        self.assertIn({"code": "UNRESOLVED_ORACLE_REF", "ref": "ORC-NONE"}, fx.check_manifest(m, ORACLES))
        mixed = {"functional": ORACLES["functional"], "trace_span": [ORACLES["functional"][0]]}
        self.assertIn("ORACLE_KIND_MIXED", {f["code"] for f in fx.check_manifest(MANIFEST, mixed)})

    def test_unspecified_profile_is_unknown_not_compatible(self):
        self.assertEqual(fx.check_compatible(MANIFEST, MANIFEST)["status"], "unknown")
        self.assertEqual(fx.check_compatible({"profileRefs": ["P1"]}, {"profileRefs": ["P1"]})["status"], "compatible")
        self.assertEqual(fx.check_compatible({"profileRefs": ["P1"]}, {"profileRefs": ["P2"]})["status"], "rejected")

    def test_open_items_are_unknown(self):
        self.assertTrue(fx.open_items_as_unknown(MANIFEST))
        self.assertEqual({x["status"] for x in fx.open_items_as_unknown(MANIFEST)}, {"unknown"})
        st = fx.bridge_statuses(BRIDGE)
        self.assertEqual(fx.judge_span("BR-L2-WRITE", st)["reason"], "spec_contradiction")
        self.assertEqual(fx.judge_span("BR-NOC-L2", st)["status"], "unknown")
        self.assertEqual(fx.judge_span("BR-AXI-NOC", st)["status"], "assumed")
        self.assertEqual(fx.judge_span("BR-NOPE", st)["reason"], "not_in_spec")


class RealOracles(unittest.TestCase):
    def test_all_have_full_structure_and_are_unreviewed(self):
        for items in ORACLES.values():
            for o in items:
                self.assertEqual(fx.check_oracle(o), {"findings": [], "readiness": "unreviewed"}, o["id"])

    def test_functional_oracles_match_spec_expectations(self):
        for o in ORACLES["functional"]:
            r = fx.run_oracle(o)
            self.assertEqual(r["status"], "match", (o["id"], r["observations"]))

    def test_wrong_expectation_is_mismatch(self):
        o = copy.deepcopy(ORACLES["functional"][0]); o["expectedObservations"][0] = "order_violation"
        self.assertEqual(fx.run_oracle(o)["status"], "mismatch")

    def test_undefined_outcome_and_unknown_op_are_unknown(self):
        o = copy.deepcopy(ORACLES["functional"][0]); o["allowedOutcomes"] = ["ok"]
        self.assertEqual(fx.run_oracle(o)["reason"], "outcome_not_allowed")
        o = copy.deepcopy(ORACLES["functional"][0]); o["stimuli"][0] = {"op": "teleport"}
        self.assertEqual(fx.run_oracle(o)["reason"], "unknown_stimulus")
        o = copy.deepcopy(ORACLES["functional"][0]); o["initialState"] = {"model": "x"}
        self.assertEqual(fx.run_oracle(o)["reason"], "unknown_model")

    def test_trace_span_oracle_is_not_functionally_runnable(self):
        span = ORACLES["trace_span"][0]
        self.assertEqual(fx.run_oracle(span, "trace_span")["status"], "unknown")
        self.assertEqual(fx.run_span_oracle(span, BRIDGE)["status"], "match")
        self.assertEqual(fx.run_span_oracle(span, BRIDGE.replace("|OPEN|NoCは64bit", "|ASSUME|NoCは64bit"))["status"], "mismatch")
        self.assertEqual(fx.run_span_oracle({"id": "x"}, BRIDGE)["status"], "unknown")

    def test_models_boundaries(self):
        self.assertEqual(fx.MshrWaiterTable(1, 1).miss("A", "w"), "allocated")
        t = fx.MshrWaiterTable(1, 1); t.miss("A", "w")
        self.assertEqual(t.miss("A", "v"), "stall")
        with self.assertRaises(ValueError):
            fx.AbstractQueue(0)

    def test_reset_order_checker(self):
        doms = [{"resetRef": "r_dma", "after": []}, {"resetRef": "r_arb", "after": ["r_dma"]}]
        self.assertEqual(fx.missing_reset_order({"r_arb": ["r_dma"]}, doms), [])
        doms[1]["after"] = []
        self.assertEqual(fx.missing_reset_order({"r_arb": ["r_dma"]}, doms), [("r_arb", "r_dma")])


if __name__ == "__main__":
    unittest.main()
