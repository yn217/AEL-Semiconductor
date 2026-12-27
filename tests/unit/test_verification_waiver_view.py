import json
import subprocess
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import model_loader as loader
import reviews
import verification_waiver_view as vwv

ROOT = Path(__file__).resolve().parents[2]
S, P, D = "a" * 64, "prof", "d" * 64
TD = {"OB1": "1" * 64, "WVR-1": "2" * 64}


def waiver(wid="WVR-1", target="OB1", **extra):
    base = dict(schemaVersion=1, id=wid, title="w", kind="Waiver", revision=1, lifecycle="draft", owner="o",
                ruleId="COV-1", targetId=target, targetDigest=D, profileId=P, reason="r", reviewer="alice",
                reviewedAt="2026-12-01T00:00:00Z", expiresAt="2026-12-31T00:00:00Z")
    base.update(extra)
    return base


def fake_model(waivers, targets=("OB1",)):
    records = {w["id"]: w for w in waivers}
    records.update({t: dict(id=t, kind="VerificationObligation", lifecycle="approved") for t in targets})
    return SimpleNamespace(
        snapshot_id=S, profile=P, records=records, by_kind={"Waiver": list(waivers)}, resolved=set(),
        reviews={}, profiles={P: {}}, target_digest=lambda key: TD[key],
        review_sources_resolved=lambda key: True, review_dependencies=lambda key: [])


NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)


class ReadView(unittest.TestCase):
    def test_payload_is_snapshot_pinned_and_json(self):
        v = vwv.read_view(fake_model([waiver()]), NOW)
        json.dumps(v)
        self.assertEqual((v["snapshotId"], v["profileId"]), (S, P))
        self.assertEqual(v["now"], "2026-12-22T00:00:00+00:00")
        self.assertEqual(v["shortfalls"], [dict(id="OB1")])
        self.assertEqual(v["digests"], {"OB1": TD["OB1"]})
        self.assertEqual(v["shortfallScope"], "waiver_targets_only")

    def test_review_info_allows_approval_of_waiver(self):
        info = vwv.read_view(fake_model([waiver()]), NOW)["reviews"]["WVR-1"]
        self.assertEqual((info["reviewState"], info["canApprove"], info["targetDigest"]), ("proposed", True, TD["WVR-1"]))

    def test_missing_target_has_no_digest_so_viewer_shows_unknown(self):
        v = vwv.read_view(fake_model([waiver(target="GONE")], targets=()), NOW)
        self.assertEqual(v["digests"], {})

    def test_no_waivers(self):
        v = vwv.read_view(fake_model([]), NOW)
        self.assertEqual((v["waivers"], v["shortfalls"], v["reviews"]), ([], [], {}))


class ReviewDelegation(unittest.TestCase):
    def body(self, model, **kw):
        return dict(targetId="WVR-1", targetDigest=model.target_digest("WVR-1"), decision="approved", reason="ok", **kw)

    def test_existing_review_accepts_waiver_target(self):
        model = fake_model([waiver()])
        record = reviews._review(model, self.body(model))
        self.assertEqual((record["kind"], record["targetId"], record["decision"]), ("Review", "WVR-1", "approved"))
        self.assertEqual(record["extensions"], {"snapshotId": S, "profileId": P})

    def test_stale_digest_conflicts(self):
        model = fake_model([waiver()])
        with self.assertRaises(reviews.Conflict):
            reviews._review(model, dict(self.body(model), targetDigest="0" * 64))

    def test_other_profile_waiver_conflicts(self):
        model = fake_model([waiver(profileId="other")])
        with self.assertRaises(reviews.Conflict):
            reviews._review(model, self.body(model))

    def test_unknown_decision_and_kind_rejected(self):
        model = fake_model([waiver()])
        with self.assertRaises(ValueError):
            reviews._review(model, dict(self.body(model), decision="proposed"))
        with self.assertRaises(ValueError):
            reviews._review(model, dict(self.body(model), targetId="OB1"))


class Wiring(unittest.TestCase):
    def test_openapi_get_only_and_served(self):
        spec = json.loads((ROOT / "contracts/api/openapi.json").read_text(encoding="utf-8"))
        path = spec["paths"]["/api/verification-waivers/{snapshot}"]
        self.assertEqual(list(path), ["get"])
        self.assertTrue({"200", "400", "409"} <= set(path["get"]["responses"]))
        self.assertIn("/api/verification-waivers/", (ROOT / "src/sael/server/app.py").read_text(encoding="utf-8"))

    def test_app_wires_viewer_module_which_calls_api_and_reviews(self):
        self.assertIn("setupVerificationWaivers", (ROOT / "viewer/app/app.js").read_text(encoding="utf-8"))
        mod = (ROOT / "viewer/features/verification-plan/verification-waiver.mjs").read_text(encoding="utf-8")
        self.assertIn("/api/verification-waivers/", mod)
        self.assertIn("/api/v1/reviews", mod)

    def test_node_tests(self):
        r = subprocess.run(["node", "--test", str(ROOT / "tests/verification-waiver.test.mjs")],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
