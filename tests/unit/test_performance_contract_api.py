"""#358 / docs/48 9.4: pinned read API route, OpenAPI entry and viewer wiring for the performance contract view."""
import json, os, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
import api_read
import performance_view as pv

FIXTURE = ROOT / "examples" / "performance_contract"
URL = "/api/v1/performance-contract"


def make_view():
    view = api_read.View.__new__(api_read.View)
    view.model = type("M", (), dict(profile="P1", diagnostics=[]))()
    view.snapshot = "S1"
    view.key = os.urandom(32)
    return view


class Fixture(unittest.TestCase):
    def test_view_for_recorded_fixture(self):
        v = pv.view_for(FIXTURE)
        self.assertEqual(v["status"], "ok")
        states = {r["budgetId"]: (r["status"], r.get("reason")) for r in v["budgets"]}
        self.assertEqual(states, {"B-BW": ("fail", None), "B-LAT": ("unknown", "aggregation_mismatch"),
                                  "B-NOLIMIT": ("unknown", "budget_undefined"), "B-NOMEAS": ("unknown", "measurement_missing")})
        self.assertEqual([t["id"] for t in v["timeline"]["items"]], ["T1", "T2", "T3"])
        self.assertEqual({g["resource"]: g["causality"] for g in v["stallCandidates"]}, {"fifo": "evidenced", "arbiter": "unknown"})

    def test_unreadable_fixture_is_none(self):
        self.assertIsNone(pv.view_for(ROOT / "no_such_dir"))

    def test_profile_mismatch_has_no_rows(self):
        v = pv.view_for(FIXTURE, "OTHER")
        self.assertEqual((v["status"], v["budgets"], v["timeline"]["items"], v["stallCandidates"]), ("profile_mismatch", [], [], []))

    def test_other_snapshot_makes_measurements_unknown_not_pass_or_fail(self):
        v = pv.view_for(FIXTURE, None, "SNAP-OTHER")
        by = {r["budgetId"]: r for r in v["budgets"]}
        self.assertEqual((by["B-BW"]["status"], by["B-BW"]["reason"]), ("unknown", "stale_snapshot_or_profile"))
        self.assertNotIn("value", by["B-BW"])
        self.assertEqual(v["distribution"]["status"], "unknown")
        self.assertEqual(v["timeline"]["items"], [])
        self.assertEqual(v["stallCandidates"], [])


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
        self.assertEqual((code, body["snapshotId"], body["profileId"], body["data"]["status"]), (200, "S1", "P1", "ok"))
        self.assertEqual(view.get(URL, dict(snapshot="OLD", profile="P1"))[0], 409)
        self.assertEqual(view.get(URL, dict(snapshot="S1", profile="P2"))[0], 409)
        self.assertEqual(view.get(URL, dict(snapshot="S1"))[0], 400)

    def test_target_profile_and_snapshot(self):
        view = make_view()
        body = view.get(URL, dict(snapshot="S1", profile="P1", targetProfile="P2"))[1]
        self.assertEqual((body["data"]["status"], body["data"]["budgets"]), ("profile_mismatch", []))
        same = view.get(URL, dict(snapshot="S1", profile="P1", targetProfile="P-PERF-DEMO"))[1]
        self.assertEqual(same["data"]["status"], "ok")
        stale = view.get(URL, dict(snapshot="S1", profile="P1", targetSnapshot="X"))[1]
        self.assertEqual(stale["data"]["budgets"][0]["status"], "unknown")


class ViewerWiring(unittest.TestCase):
    def test_app_uses_common_viewer_module_and_it_is_served(self):
        app = (ROOT / "viewer" / "app" / "app.js").read_text(encoding="utf-8")
        self.assertIn("features/contracts/performance-contract.mjs", app)
        self.assertIn("setupPerformanceContract", app)
        self.assertTrue((ROOT / "viewer" / "features" / "contracts" / "performance-contract.mjs").exists())
        self.assertIn("performance-contract.mjs", (ROOT / "src" / "sael" / "server" / "viewer_paths.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
