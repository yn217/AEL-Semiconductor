import json
import subprocess
import unittest
from pathlib import Path

import formal_verification_view as fvv

ROOT = Path(__file__).resolve().parents[1]
S, P = "a" * 64, "prof"
ENTRY = dict(taskRef="T1", propertyRef="P1", toolStatus="falsified",
             counterexample=dict(steps=[dict(step=0, domain="clk", signals=[dict(symbol="a", value=1)])],
                                 initialState="reset", assumptionRefs=["A1"], violatedProperty="P1"))
REPORT = dict(kind="formal", snapshotId=S, profileId=P, tool="t", results=[ENTRY])


class ReadView(unittest.TestCase):
    def test_no_report_is_unknown(self):
        v = fvv.read_view(S, P)
        self.assertEqual((v["status"], v["reason"], v["report"]), ("unknown", "report_not_registered", None))
        self.assertEqual((v["snapshotId"], v["profileId"]), (S, P))

    def test_matching_report_keeps_counterexample_as_formal(self):
        v = fvv.read_view(S, P, REPORT)
        self.assertEqual((v["status"], v["reason"]), ("ok", None))
        cx = v["report"]["results"][0]["counterexample"]
        self.assertEqual(cx["origin"], "formal")
        self.assertEqual(cx["steps"][0]["signals"][0], dict(symbol="a", value=1))
        self.assertFalse(v["report"]["verified"])

    def test_other_snapshot_or_profile_is_rejected_not_mixed(self):
        for key, reason in (("snapshotId", "snapshot_mismatch"), ("profileId", "profile_mismatch")):
            v = fvv.read_view(S, P, dict(REPORT, **{key: "other"}))
            self.assertEqual((v["status"], v["reason"], v["report"]), ("rejected", reason, None))

    def test_invalid_or_other_kind_report_is_rejected(self):
        for bad in ({}, "x", [], dict(REPORT, kind="coverage"), dict(REPORT, results="x")):
            v = fvv.read_view(S, P, bad)
            self.assertEqual((v["status"], v["report"]), ("rejected", None))

    def test_entry_of_other_profile_is_listed_as_rejected_entry(self):
        v = fvv.read_view(S, P, dict(REPORT, results=[dict(ENTRY, profileId="other")]))
        self.assertEqual(v["report"]["results"], [])
        self.assertEqual(v["report"]["rejected"][0]["reason"], "snapshot_or_profile_mismatch")

    def test_missing_counterexample_parts_stay_unknown(self):
        entry = dict(ENTRY, counterexample=dict(steps=[]))
        cx = fvv.read_view(S, P, dict(REPORT, results=[entry]))["report"]["results"][0]["counterexample"]
        self.assertIn("steps", cx["unknown"])
        self.assertIn("initialState", cx["unknown"])

    def test_json_serializable(self):
        json.dumps(fvv.read_view(S, P, REPORT))


class Wiring(unittest.TestCase):
    def test_openapi_documents_get_only_route_served_by_serve(self):
        spec = json.loads((ROOT / "contracts/api/openapi.json").read_text(encoding="utf-8"))
        path = spec["paths"]["/api/formal-verification/{snapshot}"]
        self.assertEqual(list(path), ["get"])
        self.assertEqual(path["get"]["operationId"], "readFormalVerification")
        self.assertTrue({"200", "400", "409"} <= set(path["get"]["responses"]))
        self.assertIn("/api/formal-verification/", (ROOT / "src/sael/server/app.py").read_text(encoding="utf-8"))

    def test_app_wires_viewer_module_which_calls_the_api(self):
        app = (ROOT / "viewer/app/app.js").read_text(encoding="utf-8")
        self.assertIn("setupFormalVerification", app)
        mod = (ROOT / "viewer/features/verification-plan/formal-verification.mjs").read_text(encoding="utf-8")
        self.assertIn("/api/formal-verification/", mod)

    def test_mvp_scope_has_no_write_route_for_formal(self):
        spec = json.loads((ROOT / "contracts/api/openapi.json").read_text(encoding="utf-8"))
        for path, ops in spec["paths"].items():
            if "formal" in path:
                self.assertEqual(set(ops), {"get"}, path)

    def test_node_tests(self):
        for name in ("formal_verification_view.test.mjs", "formal_verification_dom.test.mjs"):
            r = subprocess.run(["node", str(ROOT / "tests" / name)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
