"""#381 / docs/53 9.2: Core-side judgement view, pinned read API, OpenAPI and viewer wiring. Candidate contract."""
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import api_read
import chiplet_view as cv

FIXTURE = ROOT / "examples" / "chiplet_contract"
URL = "/api/v1/chiplet-contract"
U = "unknown"


def make_view():
    view = api_read.View.__new__(api_read.View)
    view.model = type("M", (), dict(profile="P1", diagnostics=[]))()
    view.snapshot = "S1"
    view.key = os.urandom(32)
    return view


def rows(link):
    return {r["field"]: r["result"] for r in cv.compare_endpoints(link)["rows"]}


class Judgement(unittest.TestCase):
    def test_ambiguous_training_and_log_ids_are_unknown(self):
        state = cv.link_state(dict(trainingState="A", active=True),
                              [dict(state="A", acceptAllowed=True), dict(state="A", acceptAllowed=False)])
        self.assertEqual(state["acceptAllowed"], U)
        self.assertEqual(cv.compare_logs([dict(id="x", value=1)], [dict(id="x", value=1), dict(id="x", value=2)])[0]["result"], U)
        self.assertEqual(cv.compare_logs([dict(id="x")], [dict(id="x")])[0]["result"], U)
        self.assertEqual(cv.lane_table(dict(lanes=[dict(width=-1, status="ok")]))["totalWidth"], U)

    def test_endpoint_match_mismatch_unknown_and_zero(self):
        link = dict(id="L", endpoints=[dict(width=16, payloadFormat="f", creditUnit=4), dict(width=16, payloadFormat="f", creditUnit=8)])
        self.assertEqual(rows(link), dict(width="match", payloadFormat="match", creditUnit="mismatch", clockRelation=U))
        self.assertEqual(rows(dict(endpoints=[dict(width=0), dict(width=0)]))["width"], "match")
        self.assertEqual(rows(dict(endpoints=[dict(width=0), dict()]))["width"], U)
        self.assertEqual(rows(dict(endpoints=[dict(width=1), dict(width=True)]))["width"], "mismatch")
        incomplete = cv.compare_endpoints(dict(id="x", endpoints=[{}]))
        self.assertFalse(incomplete["complete"])
        self.assertEqual({r["result"] for r in incomplete["rows"]}, {U})
        three = cv.compare_endpoints(dict(id="x", endpoints=[dict(width=8), dict(width=8), dict(width=8)]))
        self.assertFalse(three["complete"])
        self.assertEqual({r["result"] for r in three["rows"]}, {U})

    def test_accept_comes_only_from_matching_rule_and_is_separate_from_active(self):
        link = dict(id="L", trainingState="RETRAIN", active=True)
        self.assertEqual(cv.link_state(link, [])["acceptAllowed"], U)
        self.assertEqual(cv.link_state(link, [dict(state="RETRAIN")])["acceptAllowed"], U)
        self.assertIs(cv.link_state(link, [dict(state="RETRAIN", acceptAllowed=False)])["acceptAllowed"], False)
        self.assertEqual(cv.link_state(link, [dict(state="X", acceptAllowed=True)])["acceptAllowed"], U)
        self.assertIs(cv.link_state(dict(trainingState="A", active=False), [dict(state="A", acceptAllowed=True)])["active"], False)
        self.assertEqual(cv.link_state(dict(trainingState="A"), [])["active"], U)

    def test_lane_total_and_degraded(self):
        ends = [dict(width=16), dict(width=16)]
        link = dict(id="L", endpoints=ends, lanes=[dict(id="a", width=8, status="ok"), dict(id="b", width=8, status="failed")])
        t = cv.lane_table(link)
        self.assertEqual((t["totalWidth"], t["degraded"]), (16, True))
        full = cv.lane_table(dict(endpoints=ends, lanes=[dict(width=8, status="ok"), dict(width=8, status="ok")]))
        self.assertEqual((full["totalWidth"], full["degraded"]), (16, False))
        short = cv.lane_table(dict(endpoints=ends, lanes=[dict(width=8, status="ok")]))
        self.assertEqual((short["totalWidth"], short["degraded"]), (8, True))
        nowidth = cv.lane_table(dict(endpoints=ends, lanes=[dict(id="a", status="ok")]))
        self.assertEqual((nowidth["totalWidth"], nowidth["degraded"]), (U, U))
        self.assertEqual(cv.lane_table(dict(endpoints=ends, lanes=[]))["totalWidth"], U)
        nostatus = cv.lane_table(dict(endpoints=ends, lanes=[dict(width=16)]))
        self.assertEqual((nostatus["totalWidth"], nostatus["degraded"]), (16, U))
        nodecl = cv.lane_table(dict(endpoints=[{}, {}], lanes=[dict(width=16, status="ok")]))
        self.assertEqual(nodecl["degraded"], U)

    def test_disagreeing_or_invalid_endpoint_widths_leave_degraded_unknown(self):
        lanes = [dict(width=8, status="ok"), dict(width=8, status="ok")]
        self.assertEqual(cv.lane_table(dict(endpoints=[dict(width=16), dict(width=8)], lanes=lanes))["degraded"], U)
        self.assertEqual(cv.lane_table(dict(endpoints=[dict(width=0), dict(width=0)], lanes=lanes))["degraded"], U)
        self.assertEqual(cv.lane_table(dict(endpoints=[dict(width="16"), dict(width="16")], lanes=lanes))["degraded"], U)

    def test_log_pairing(self):
        out = cv.compare_logs([dict(id=1, value="a"), dict(id=2, value="b"), dict(id=4, value="x")],
                              [dict(id=1, value="a"), dict(id=3, value="c"), dict(id=4, value="y")])
        self.assertEqual([r["result"] for r in out], ["match", "missing-right", "mismatch", "missing-left"])

    def test_log_evidence_from_another_version_is_stale_not_match(self):
        same = cv.compare_logs([dict(id=1, value="a", snapshot="S1", profile="P1")],
                               [dict(id=1, value="a", snapshot="S1", profile="P1")], "S1", "P1")
        self.assertEqual(same[0]["result"], "match")
        old = cv.compare_logs([dict(id=1, value="a", snapshot="S0", profile="P1")],
                              [dict(id=1, value="a", snapshot="S1", profile="P1")], "S1", "P1")
        self.assertEqual(old[0]["result"], "stale")
        other_profile = cv.compare_logs([dict(id=2, value="b")], [dict(id=2, value="b", profile="P0")], "S1", "P1")
        self.assertEqual(other_profile[0]["result"], "stale")
        self.assertEqual(cv.compare_logs([dict(id=3, value="c")], [])[0]["result"], "missing-right")
        unversioned = cv.compare_logs([dict(id=4, value="d")], [dict(id=4, value="d", snapshot="S1", profile="P1")], "S1", "P1")
        self.assertEqual(unversioned[0]["result"], U)

    def test_build_view_requires_pin(self):
        with self.assertRaises(ValueError):
            cv.build_view({}, "", "p")


class Fixture(unittest.TestCase):
    def test_recorded_fixture(self):
        v = cv.view_for(FIXTURE)
        self.assertEqual(v["status"], "ok")
        by = {l["id"]: l for l in v["links"]}
        self.assertIs(by["L1"]["state"]["acceptAllowed"], False)
        self.assertEqual(by["L2"]["state"]["acceptAllowed"], U)
        self.assertIs(by["L2"]["state"]["active"], False)
        self.assertEqual(by["L1"]["sourceAnchorRefs"], ["ANC-L1"])

    def test_unreadable_fixture_is_none(self):
        self.assertIsNone(cv.view_for(ROOT / "no_such_dir"))

    def test_profile_difference_has_no_rows(self):
        v = cv.view_for(FIXTURE, "OTHER")
        self.assertEqual((v["status"], v["links"], v["logs"]), ("profile_mismatch", [], []))

    def test_version_difference_has_no_rows(self):
        v = cv.view_for(FIXTURE, None, "SNAP-OTHER")
        self.assertEqual((v["status"], v["links"], v["logs"]), ("snapshot_mismatch", [], []))
        self.assertEqual(cv.view_for(FIXTURE, "P-CHIPLET-DEMO", "SNAP-CHIPLET-DEMO")["status"], "ok")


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
        self.assertEqual((code, body["snapshotId"], body["profileId"], body["data"]["status"]), (200, "S1", "P1", "profile_mismatch"))
        self.assertEqual(view.get(URL, dict(snapshot="OLD", profile="P1"))[0], 409)
        self.assertEqual(view.get(URL, dict(snapshot="S1", profile="P2"))[0], 409)
        self.assertEqual(view.get(URL, dict(snapshot="S1"))[0], 400)

    def test_route_loaded_profile_and_snapshot_are_judged(self):
        view = make_view()
        view.model.profile = "P-CHIPLET-DEMO"
        view.snapshot = "SNAP-CHIPLET-DEMO"
        code, body = view.get(URL, dict(snapshot="SNAP-CHIPLET-DEMO", profile="P-CHIPLET-DEMO"))
        self.assertEqual((code, body["data"]["status"]), (200, "ok"))

    def test_route_target_profile_and_snapshot(self):
        view = make_view()
        self.assertEqual(view.get(URL, dict(snapshot="S1", profile="P1", targetProfile="X"))[1]["data"]["status"], "profile_mismatch")
        self.assertEqual(view.get(URL, dict(snapshot="S1", profile="P1", targetProfile="P-CHIPLET-DEMO",
                                            targetSnapshot="X"))[1]["data"]["status"], "snapshot_mismatch")


class CoreJudgementOnLinks(unittest.TestCase):
    def test_contradiction_fails_and_missing_evidence_stays_unknown(self):
        links = {l["id"]: l["judgement"] for l in cv.view_for(FIXTURE)["links"]}
        l1 = {f["code"] for f in links["L1"]["findings"]}
        self.assertEqual((links["L1"]["status"], "CREDIT_UNIT_MISMATCH" in l1), ("fail", True))
        self.assertEqual(links["L3"]["status"], "unknown")
        self.assertIn("RECOVERY_UNKNOWN", {f["code"] for f in links["L3"]["findings"]})

    def test_zero_width_is_an_error_not_unknown(self):
        links = {l["id"]: l["judgement"] for l in cv.view_for(FIXTURE)["links"]}
        self.assertIn("WIDTH_INVALID", {f["code"] for f in links["L2"]["findings"]})
        self.assertEqual(links["L2"]["status"], "fail")


class ViewerWiring(unittest.TestCase):
    def test_app_uses_module_and_viewer_does_not_judge(self):
        app = (ROOT / "viewer" / "app" / "app.js").read_text(encoding="utf-8")
        self.assertIn("features/contracts/chiplet-contract.mjs", app)
        self.assertIn("setupChipletContract", app)
        mjs = (ROOT / "viewer" / "features" / "contracts" / "chiplet-contract.mjs").read_text(encoding="utf-8")
        for name in ("compareEndpoints", "linkState", "laneTable", "compareLogs"):
            self.assertNotIn("function " + name, mjs)


if __name__ == "__main__":
    unittest.main()
