import unittest
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

from api_read import View
from wait_cycle_view import model_view, view_for
from wait_cycles import analyze

ROOT = Path(__file__).resolve().parents[2] / "examples" / "wait_cycles"


class WaitCycleViewTests(unittest.TestCase):
    def test_recorded_scenarios_and_version_fence(self):
        data = view_for(ROOT)
        self.assertEqual(data["status"], "ok")
        scenarios = {s["id"]: s["analysis"] for s in data["scenarios"]}
        self.assertEqual(scenarios["cycle"]["classification"], "cycle_candidate")
        self.assertTrue(scenarios["cycle"]["findings"][0]["closed"])
        self.assertFalse(scenarios["escape"]["findings"][0]["closed"])
        self.assertEqual(scenarios["unknown"]["classification"], "insufficient_premise")
        self.assertEqual(scenarios["acyclic"]["classification"], "no_cycle_in_model")
        self.assertEqual(view_for(ROOT, target_profile="other")["scenarios"], [])
        self.assertEqual(view_for(ROOT, target_snapshot="other")["status"], "snapshot_mismatch")

    def test_many_independent_cycles_keep_local_evidence(self):
        nodes = [dict(id=str(i), kind="resource") for i in range(3000)]
        clauses = [dict(id="W" + str(i), waiterRef=str(i), alternatives=[[str(i)]],
                        sourceRefs=["S" + str(i)]) for i in range(3000)]
        result = analyze(dict(nodes=nodes, clauses=clauses))
        self.assertEqual(len(result["findings"]), 3000)
        self.assertTrue(all(len(f["waitClauseRefs"]) == 1 and f["closed"] for f in result["findings"]))

    def test_invalid_model_is_not_a_no_cycle_result(self):
        self.assertEqual(analyze({})["classification"], "insufficient_premise")
        with self.assertRaises(ValueError):
            analyze(dict(nodes=[dict(id="A", kind="resource")] * 2, clauses=[]))
        self.assertEqual(analyze(dict(nodes=[], clauses=[]))["classification"], "insufficient_premise")

    def test_registered_model_is_bound_to_artifact_identity(self):
        model = dict(nodes=[dict(id="A", kind="resource")],
                     clauses=[dict(id="W", waiterRef="A", alternatives=[["A"]], sourceRefs=["S"])])
        view = model_view(model, snapshot="s", profile="p", artifact="ART", digest="abc")
        self.assertEqual(view["scenarios"][0]["id"], "ART")
        self.assertEqual(view["scenarios"][0]["analysis"]["classification"], "cycle_candidate")
        self.assertIn("abc", view["provenance"])
        with self.assertRaises(ValueError):
            model_view(dict(nodes=[], clauses=[dict(alternatives=1)]),
                       snapshot="s", profile="p", artifact="ART", digest="abc")

    def test_registered_artifact_route_and_access_fence(self):
        model = dict(nodes=[dict(id="A", kind="resource")],
                     clauses=[dict(id="W", waiterRef="A", alternatives=[["A"]], sourceRefs=["S"])])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "wait.json"
            path.write_text(json.dumps(model), encoding="utf8")
            source = SimpleNamespace(path=path, stamp=(0, 0, path.stat().st_size), hash="abc",
                                     check=lambda stream: None)
            view = View.__new__(View)
            view.model = SimpleNamespace(profile="P", diagnostics=[], sources={"ART": source})
            view.snapshot, view.key = "S", b"test-key"
            view.records, view.denied = {"ART": {"kind": "Artifact"}}, set()
            query = dict(snapshot="S", profile="P", artifact="ART")
            code, body = view.get("/api/v1/wait-cycles", query)
            self.assertEqual(code, 200)
            self.assertEqual(body["data"]["scenarios"][0]["analysis"]["classification"], "cycle_candidate")
            self.assertEqual(view.get("/api/v1/wait-cycles", dict(query, targetSnapshot="old"))[0], 409)
            view.denied.add("ART")
            self.assertEqual(view.get("/api/v1/wait-cycles", query)[0], 403)


if __name__ == "__main__":
    unittest.main()
