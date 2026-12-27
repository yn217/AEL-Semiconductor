"""#378 docs/52 9.4 GUI wiring: snapshot-pinned read view, route/OpenAPI/viewer wiring, unknown never a verdict."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import coherency_view as cv

S = dict(snapshotId="s1", profileId="p")


def ls(i, **kw):
    return dict(kind="LineState", id=i, lineRef="L0", agentRef="A0", **{**S, **kw})


class ReadView(unittest.TestCase):
    def test_normal_three_sections(self):
        recs = [ls("a", stateRef="M", dirty=True, sourceAnchorRefs=["ANC-S"]),
                dict(kind="CoherenceOperation", id="o", operationKind="write", requesterRef="A0", lineRef="L0", time=1, **S),
                dict(kind="Litmus", id="LT", allowedOutcomes=[dict(r=1)], forbiddenOutcomes=[dict(r=0)], **S),
                dict(kind="LitmusObservation", id="x1", litmusRef="LT", outcome=dict(r=1), **S),
                dict(kind="LitmusObservation", id="x2", litmusRef="LT", outcome=dict(r=0), **S),
                dict(kind="LitmusObservation", id="x3", litmusRef="OTHER", outcome=dict(r=0), **S)]
        v = cv.read_view("s1", "p", recs)
        self.assertEqual(v["status"], "ok")
        row = v["lines"][0]["rows"][0]
        self.assertEqual((row["state"], row["dirty"], row["sourceAnchorRefs"]), ("M", True, ["ANC-S"]))
        self.assertEqual([r["status"] for r in v["litmus"][0]["results"]], ["pass", "fail"])
        self.assertEqual(v["timeline"][0]["ordered"][0]["kind"], "write")

    def test_unstated_fields_and_expectations_are_unknown(self):
        lit = dict(kind="Litmus", id="LT", **S)
        v = cv.read_view("s1", "p", [ls("a"), lit, dict(kind="LitmusObservation", id="x", litmusRef="LT", outcome=dict(r=1), **S)])
        self.assertEqual(v["lines"][0]["rows"][0]["dirty"], "unknown")
        self.assertEqual(v["litmus"][0]["results"][0]["reason"], "expectation_undefined")

    def test_other_snapshot_or_profile_rows_are_unknown(self):
        v = cv.read_view("s1", "p", [ls("a", snapshotId="s0"), ls("b", profileId="q")])
        self.assertEqual([r["reason"] for r in v["lines"][0]["rows"]], ["stale_snapshot_or_profile"] * 2)
        self.assertTrue(all(r["status"] == "unknown" for r in v["lines"][0]["rows"]))

    def test_empty_and_unusable_records_are_unknown(self):
        for recs in ([], None, [None, "x", {"kind": "Other"}]):
            v = cv.read_view("s1", "p", recs)
            self.assertEqual((v["status"], v["lines"], v["timeline"], v["litmus"]), ("unknown", [], [], []))

    def test_litmus_without_observation_is_not_observed(self):
        v = cv.read_view("s1", "p", [dict(kind="Litmus", id="LT", allowedOutcomes=[dict(r=1)], **S)])
        self.assertEqual(v["litmus"][0]["results"][0]["reason"], "not_observed")

    def test_view_is_json_serializable(self):
        json.dumps(cv.read_view("s1", "p", [ls("a")]))


class Wiring(unittest.TestCase):
    def test_openapi_documents_route_served_by_serve(self):
        spec = json.loads((ROOT / "contracts/api/openapi.json").read_text(encoding="utf-8"))
        op = spec["paths"]["/api/coherency/{snapshot}"]["get"]
        self.assertEqual(op["operationId"], "readCoherency")
        self.assertTrue({"200", "400", "409"} <= set(op["responses"]))
        self.assertIn("/api/coherency/", (ROOT / "src/sael/server/app.py").read_text(encoding="utf-8"))

    def test_app_wires_viewer_module_which_calls_the_api(self):
        app = (ROOT / "viewer/app/app.js").read_text(encoding="utf-8")
        self.assertIn("features/contracts/coherency-contract.mjs", app)
        self.assertIn("setupCoherency", app)
        self.assertIn("sael:source-jump", app)
        mod = (ROOT / "viewer/features/contracts/coherency-contract.mjs").read_text(encoding="utf-8")
        self.assertIn("/api/coherency/", mod)

    def test_node_viewer_test(self):
        r = subprocess.run(["node", str(ROOT / "tests/coherency_contract.test.mjs")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
