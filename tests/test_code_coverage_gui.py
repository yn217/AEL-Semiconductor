import json
import subprocess
import unittest
from pathlib import Path

import code_coverage_view as ccv

ROOT = Path(__file__).resolve().parents[1]
S, P = "a" * 64, "prof"
REPORT = dict(runId="r1", snapshot=S, profile=P, regions=[], measurements=[])


class ReadView(unittest.TestCase):
    def test_no_report_is_unknown_with_line_counts(self):
        v = ccv.read_view(S, P, {"A": 10})
        self.assertEqual((v["status"], v["reason"], v["report"]), ("unknown", "report_not_registered", None))
        self.assertEqual((v["snapshotId"], v["profileId"], v["lineCounts"]), (S, P, {"A": 10}))

    def test_matching_report_is_passed_through(self):
        v = ccv.read_view(S, P, {}, REPORT)
        self.assertEqual((v["status"], v["reason"], v["report"]), ("ok", None, REPORT))

    def test_other_snapshot_or_profile_is_rejected_not_mixed(self):
        for key, reason in (("snapshot", "snapshot_mismatch"), ("profile", "profile_mismatch")):
            v = ccv.read_view(S, P, {}, dict(REPORT, **{key: "other"}))
            self.assertEqual((v["status"], v["reason"], v["report"]), ("rejected", reason, None))

    def test_invalid_report_is_rejected(self):
        for bad in ({}, {"snapshot": S, "profile": P}, "x", []):
            self.assertEqual(ccv.read_view(S, P, {}, bad)["status"], "rejected")

    def test_json_serializable(self):
        json.dumps(ccv.read_view(S, P, {"A": 1}, REPORT))


class Wiring(unittest.TestCase):
    def test_openapi_documents_route_served_by_serve(self):
        spec = json.loads((ROOT / "contracts/api/openapi.json").read_text(encoding="utf-8"))
        op = spec["paths"]["/api/code-coverage/{snapshot}"]["get"]
        self.assertEqual(op["operationId"], "readCodeCoverage")
        self.assertTrue({"200", "400", "409"} <= set(op["responses"]))
        self.assertIn("/api/code-coverage/", (ROOT / "src/sael/server/app.py").read_text(encoding="utf-8"))

    def test_app_wires_viewer_module_which_calls_the_api(self):
        app = (ROOT / "viewer/app/app.js").read_text(encoding="utf-8")
        self.assertIn("features/coverage/code-coverage.mjs", app)
        self.assertIn("setupCodeCoverage", app)
        self.assertIn("sael:source-jump", app)
        mod = (ROOT / "viewer/features/coverage/code-coverage.mjs").read_text(encoding="utf-8")
        self.assertIn("/api/code-coverage/", mod)

    def test_node_tests(self):
        for name in ("code_coverage_gui.mjs", "code_coverage_dom.test.mjs"):
            r = subprocess.run(["node", str(ROOT / "tests" / name)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
