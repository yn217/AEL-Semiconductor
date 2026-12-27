"""#303 / docs/37 8.4: pinned read API route, OpenAPI entry and viewer wiring for the register map view."""
import json, os, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import api_read
import register_map_view as rmv

FIXTURE = ROOT / "examples" / "register_map"
URL = "/api/v1/register-map"


def make_view(snapshot="fixture"):
    view = api_read.View.__new__(api_read.View)
    view.model = type("M", (), dict(profile="P1", diagnostics=[]))()
    view.snapshot = snapshot
    view.key = os.urandom(32)
    return view


class Fixture(unittest.TestCase):
    def test_view_for_recorded_block(self):
        v = rmv.view_for(FIXTURE)
        self.assertEqual((v["status"], v["provenance"], v["fixtureId"]), ("ok", "demo", "register_map_demo"))
        self.assertEqual([r["addressText"] for r in v["rows"]], ["0x1000", "0x1010", "0x1014"])

    def test_unreadable_fixture_is_none_not_empty_ok(self):
        self.assertIsNone(rmv.view_for(ROOT / "no_such_dir"))

    def test_unknown_stays_unknown(self):
        regs = rmv.view_for(FIXTURE)["registers"]
        ctrl = regs["R-CTRL"]
        self.assertEqual(ctrl["values"]["actual"]["known"], False)
        self.assertEqual(ctrl["links"]["ral"]["status"], "unknown")
        self.assertEqual(ctrl["links"]["fw"]["status"], "unknown")
        mode = [f for f in ctrl["fields"] if f["name"] == "MODE"][0]
        self.assertEqual((mode["reset"]["known"], mode["reset"]["value"]), ("none", None))
        self.assertNotIn("reserved", json.dumps(ctrl["band"]))
        self.assertFalse(regs["R-STATUS"]["values"]["match"])


class ReadApi(unittest.TestCase):
    def test_openapi_documents_route_pinned(self):
        api = json.loads((ROOT / "contracts" / "api" / "openapi.json").read_text(encoding="utf-8"))
        params = {p["name"]: p for p in api["paths"][URL]["get"]["parameters"]}
        self.assertTrue(params["snapshot"]["required"] and params["profile"]["required"])
        self.assertEqual(params["radix"]["schema"]["enum"], ["hex", "dec"])
        self.assertIn("targetProfile", params)

    def test_route_ok_and_pinning(self):
        view = make_view()
        code, body = view.get(URL, dict(snapshot="fixture", profile="P1"))
        self.assertEqual(code, 200)
        self.assertEqual((body["snapshotId"], body["profileId"], body["data"]["status"]), ("fixture", "P1", "ok"))
        self.assertEqual(view.get(URL, dict(snapshot="OLD", profile="P1"))[0], 409)
        self.assertEqual(view.get(URL, dict(snapshot="fixture", profile="P2"))[0], 409)
        self.assertEqual(view.get(URL, dict(snapshot="fixture"))[0], 400)

    def test_recorded_block_of_other_snapshot_is_not_served_as_current(self):
        view = make_view(snapshot="S1")
        code, body = view.get(URL, dict(snapshot="S1", profile="P1"))
        self.assertEqual((code, body["data"]["status"], body["data"]["rows"]), (200, "snapshot_mismatch", []))

    def test_radix_and_bad_radix(self):
        view = make_view()
        body = view.get(URL, dict(snapshot="fixture", profile="P1", radix="dec"))[1]
        self.assertEqual(body["data"]["rows"][0]["addressText"], "4096")
        self.assertEqual(view.get(URL, dict(snapshot="fixture", profile="P1", radix="oct"))[0], 400)

    def test_target_profile_mismatch_is_reported_not_mixed(self):
        view = make_view()
        code, body = view.get(URL, dict(snapshot="fixture", profile="P1", targetProfile="P2"))
        self.assertEqual((code, body["data"]["status"], body["data"]["rows"]), (200, "profile_mismatch", []))
        same = view.get(URL, dict(snapshot="fixture", profile="P1", targetProfile="P-REGMAP-DEMO"))[1]
        self.assertEqual(same["data"]["status"], "ok")


class ViewerWiring(unittest.TestCase):
    def test_app_uses_common_viewer_module_and_it_is_served(self):
        app = (ROOT / "viewer" / "app" / "app.js").read_text(encoding="utf-8")
        self.assertIn("features/contracts/register-map.mjs", app)
        self.assertIn("setupRegisterMap", app)
        import viewer_paths
        self.assertIn("register-map.mjs", viewer_paths.__dict__.get("__doc__", "") + Path(viewer_paths.__file__).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
