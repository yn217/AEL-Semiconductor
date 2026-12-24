import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from model_loader import check_soc_evaluation_fixture as check


def good():
    return {
        "schemaVersion": "0.1-candidate", "kind": "SocEvaluationFixtureCandidate", "top": "sael_eval_soc",
        "fixtures": [{"id": i, "stage": s, "path": "examples/" + i, "acceptance": "not_reviewed"} for i, s in
                     [("sync_fifo", "MVP"), ("async_fifo", "M3"), ("axi_write_arbiter", "M3"),
                      ("l2_mshr", "M5"), ("noc_credit", "M5")]],
        "instances": [
            {"name": "u_host", "role": "host traffic", "fixtureRef": None},
            {"name": "u_dma", "role": "traffic source", "fixtureRef": None},
            {"name": "u_arb", "role": "AW/W/B arbiter", "fixtureRef": "axi_write_arbiter", "shape": {"requesters": 2}},
            {"name": "u_noc", "role": "noc", "fixtureRef": "noc_credit", "shape": {"inputs": 2, "vcs": 2}},
            {"name": "u_l2", "role": "l2", "fixtureRef": "l2_mshr", "shape": {"mshr": 4, "banks": 2}},
            {"name": "u_cdc_req", "role": "cdc", "fixtureRef": "async_fifo"},
            {"name": "u_cdc_resp", "role": "cdc", "fixtureRef": "async_fifo"}],
        "connections": [{"from": "u_arb", "to": "u_noc", "viaBridge": "br_arb_noc"}],
        "bridges": [{"id": "br_arb_noc", "from": "u_arb", "to": "u_noc", "status": "unresolved"}],
        "conventions": {k: {"value": "unknown"} for k in
                        ["signalWidth", "idTranslation", "clockReset", "creditUnit", "addressRange"]},
        "executionStatus": "not_run"}


class Soc(unittest.TestCase):
    def test_valid_and_real_paths(self):
        self.assertEqual(check(good(), ROOT), [])

    def bad(self, mutate, text):
        o = good()
        mutate(o)
        errs = check(o, ROOT)
        self.assertTrue(any(text in e for e in errs), errs)

    def test_direct_bridge_rejected(self):
        self.bad(lambda o: o["connections"][0].pop("viaBridge"), "requires an explicit bridge")

    def test_wrong_top(self):
        self.bad(lambda o: o.update(top="x"), "top")

    def test_wrong_shape(self):
        self.bad(lambda o: o["instances"][3]["shape"].update(vcs=3), "vcs")

    def test_missing_instance(self):
        self.bad(lambda o: o["instances"].pop(), "missing instance u_cdc_resp")

    def test_wrong_stage(self):
        self.bad(lambda o: o["fixtures"][1].update(stage="M5"), "stage")

    def test_known_value_needs_accepted_source(self):
        def m(o):
            o["conventions"]["creditUnit"] = {"value": 4, "sourceFixtureRef": "noc_credit"}
        self.bad(m, "not an accepted fixture")
        o = good()
        o["conventions"]["creditUnit"] = {"value": 4}
        self.assertTrue(check(o, ROOT))

    def test_unknown_with_source_rejected(self):
        self.bad(lambda o: o["conventions"]["creditUnit"].update(sourceFixtureRef="noc_credit"), "conventions")

    def test_accepted_source_passes(self):
        o = good()
        o["fixtures"][4]["acceptance"] = "accepted"
        o["conventions"]["creditUnit"] = {"value": 1, "sourceFixtureRef": "noc_credit"}
        self.assertEqual(check(o, ROOT), [])

    def test_execution_claim_rejected(self):
        self.bad(lambda o: o.update(executionStatus="pass"), "executionStatus")

    def test_missing_shape_key_rejected(self):
        self.bad(lambda o: o["instances"][3]["shape"].pop("vcs"), "shape vcs is not stated")

    def test_missing_shape_object_rejected(self):
        self.bad(lambda o: o["instances"][2].pop("shape"), "shape requesters is not stated")

    def test_null_shape_value_rejected(self):
        self.bad(lambda o: o["instances"][4]["shape"].update(banks=None), "banks")

    def test_schema_version_difference_rejected(self):
        self.bad(lambda o: o.update(schemaVersion="0.2-candidate"), "schemaVersion")

    def test_kind_difference_rejected(self):
        self.bad(lambda o: o.update(kind="SocEvaluationFixture"), "kind")

    def test_existing_ip_norms_pinned_for_every_candidate_fixture(self):
        import soc_eval_manifest as sm
        manifest = json.loads(sm.MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(sm.check(manifest), [])
        pinned = manifest["artifactDigests"]
        for f in good()["fixtures"]:
            mine = [k for k in pinned if k.startswith(f["path"] + "/")]
            self.assertTrue(any("/specs/" in k for k in mine), f["id"])
            self.assertTrue(any("/rtl/" in k for k in mine), f["id"])

    def test_pinned_ip_norm_change_detected(self):
        import soc_eval_manifest as sm
        manifest = json.loads(sm.MANIFEST.read_text(encoding="utf-8"))
        key = "examples/noc_credit/rtl/noc_credit.sv"
        manifest["artifactDigests"][key] = "sha256:0"
        self.assertIn(("artifact.digest_mismatch", key), sm.check(manifest))

    def test_bridge_mismatch(self):
        self.bad(lambda o: o["connections"][0].update(to="u_l2"), "does not match")


if __name__ == "__main__":
    unittest.main()
