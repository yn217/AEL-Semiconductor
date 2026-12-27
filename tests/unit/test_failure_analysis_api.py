"""#426 / docs/62 9.3: display view, pinned read API, OpenAPI and viewer wiring."""
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import api_read
import failure_analysis as fa

FIXTURE = ROOT / "examples" / "failure_analysis"
URL = "/api/v1/failure-analysis"


def make_view():
    view = api_read.View.__new__(api_read.View)
    view.model = type("M", (), dict(profile="P1", diagnostics=[]))()
    view.snapshot = "S1"
    view.key = os.urandom(32)
    return view


class Fixture(unittest.TestCase):
    def test_three_separate_columns(self):
        v = fa.view_for(FIXTURE)
        self.assertEqual(v["status"], "ok")
        self.assertEqual((v["firstObservedMismatch"]["state"], v["firstObservedMismatch"]["eventTime"]), ("observed", 50))
        self.assertEqual([f["checkpointRef"] for f in v["reportedFailures"]], ["CP-SB", "CP-NOTIME"])
        self.assertEqual({c["id"]: c["displayState"] for c in v["causalCandidates"]},
                         {"C1": "unreviewed", "C2": "insufficient_evidence", "C3": "confirmed"})

    def test_original_fail_of_other_run_stays_in_history(self):
        v = fa.view_for(FIXTURE)
        self.assertEqual([(f["runId"], f["checkpointRef"]) for f in v["priorRunFailures"]], [("R1", "CP-SB")])
        self.assertNotIn("R1", [f["runId"] for f in v["reportedFailures"]])

    def test_other_snapshot_profile_records_excluded(self):
        v = fa.view_for(FIXTURE)
        self.assertEqual(len(v["excluded"]), 3)

    def test_missing_time_is_unknown_and_has_no_range(self):
        v = fa.view_for(FIXTURE)
        self.assertEqual([r["start"] for r in v["waveRanges"]], [90])

    def test_unreadable_is_none(self):
        self.assertIsNone(fa.view_for(ROOT / "no_such_dir"))

    def test_pin_difference_has_no_rows(self):
        p = fa.view_for(FIXTURE, "OTHER")
        s = fa.view_for(FIXTURE, None, "OTHER")
        self.assertEqual(p["status"], "profile_mismatch")
        self.assertEqual(s["status"], "snapshot_mismatch")
        for v in (p, s):
            self.assertNotIn("reportedFailures", v)
        self.assertEqual(fa.view_for(FIXTURE, "P-FA-DEMO", "SNAP-FA-DEMO")["status"], "ok")


class ReadApi(unittest.TestCase):
    def test_openapi_documents_route_pinned(self):
        api = json.loads((ROOT / "contracts" / "api" / "openapi.json").read_text(encoding="utf-8"))
        params = {p["name"]: p for p in api["paths"][URL]["get"]["parameters"]}
        self.assertTrue(params["snapshot"]["required"] and params["profile"]["required"])
        self.assertIn("targetProfile", params)
        self.assertIn("targetSnapshot", params)

    def test_route_ok_and_pinning(self):
        view = make_view()
        code, body = view.get(URL, dict(snapshot="S1", profile="P1"))
        self.assertEqual((code, body["snapshotId"], body["data"]["status"]), (200, "S1", "ok"))
        self.assertEqual(view.get(URL, dict(snapshot="OLD", profile="P1"))[0], 409)
        self.assertEqual(view.get(URL, dict(snapshot="S1", profile="P2"))[0], 409)
        self.assertEqual(view.get(URL, dict(snapshot="S1"))[0], 400)

    def test_route_target_mismatch(self):
        view = make_view()
        self.assertEqual(view.get(URL, dict(snapshot="S1", profile="P1", targetProfile="X"))[1]["data"]["status"], "profile_mismatch")
        self.assertEqual(view.get(URL, dict(snapshot="S1", profile="P1", targetSnapshot="X"))[1]["data"]["status"], "snapshot_mismatch")


class ViewerWiring(unittest.TestCase):
    def test_app_uses_module_and_viewer_does_not_judge(self):
        app = (ROOT / "viewer" / "app" / "app.js").read_text(encoding="utf-8")
        self.assertIn("features/contracts/failure-analysis.mjs", app)
        mjs = (ROOT / "viewer" / "features" / "contracts" / "failure-analysis.mjs").read_text(encoding="utf-8")
        for name in ("candidateState", "candidate_state", "reviewState"):
            self.assertNotIn(name, mjs)


if __name__ == "__main__":
    unittest.main()
