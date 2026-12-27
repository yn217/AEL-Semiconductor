"""#393 docs/55 9.4 GUI: snapshot-pinned read view, route/OpenAPI/viewer wiring, unknown never a verdict."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import uvm_adapter
import uvm_environment_view as view
from source_index import open_source

SNAP, PROF, RUN = "s" * 64, "p1", "run1"


def manifest(**over):
    base = dict(runId=RUN, snapshotId=SNAP, profileId=PROF, connectionsObserved=True,
                components=[
                    dict(path="top.env.sb", declaredClass="env_pkg.env_scoreboard", actualClass="x_pkg.fast_sb"),
                    dict(path="top.env.agt_b", declaredClass="env_pkg.env_agent", activeMode="passive")],
                connections=[dict(**{"from": "top.env.agt_b.mon.ap"})],
                checkpoints=[dict(path="top.env.sb", checkpointId="CP-1")])
    base.update(over)
    return base


class ReadView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = uvm_adapter.inspect(open_source(ROOT / "tests/fixtures/uvm_env_view_example.sv"))["items"]

    def read(self, run=None, mf=None, items="fixture"):
        return view.read_view(SNAP, PROF, "ART", self.items if items == "fixture" else items, run, mf)

    def test_static_tab_is_candidate_and_runtime_needs_run(self):
        v = self.read()
        self.assertEqual((v["status"], v["snapshotId"], v["profileId"], v["sourceId"]), ("ok", SNAP, PROF, "ART"))
        self.assertEqual([n["classId"] for n in v["static"]["tree"]], ["env_pkg.env_env"])
        self.assertEqual({v["runtime"]["status"], v["runtime"]["reason"]}, {"unknown", "run_required"})
        self.assertEqual(v["runtime"]["components"], [])

    def test_run_without_registered_manifest_stays_unknown(self):
        rt = self.read(run=RUN)["runtime"]
        self.assertEqual((rt["status"], rt["reason"], rt["components"]), ("unknown", "run_manifest_not_registered", []))

    def test_runtime_detail_declared_actual_connections_checkpoints(self):
        rt = self.read(run=RUN, mf=manifest())["runtime"]
        self.assertEqual(rt["status"], "ok")
        sb = rt["details"]["top.env.sb"]
        self.assertEqual((sb["declaredClass"], sb["actualClass"], sb["overridden"]), ("env_pkg.env_scoreboard", "x_pkg.fast_sb", True))
        self.assertEqual([c["checkpointId"] for c in sb["checkpoints"]], ["CP-1"])
        b = rt["details"]["top.env.agt_b"]
        self.assertEqual((b["actualClass"], b["activeMode"]), ("unknown", "passive"))
        self.assertTrue(b["phases"])
        unresolved = [c for c in b["connections"] if c["status"] == "unresolved"]
        self.assertEqual(len(unresolved), 1)
        self.assertEqual(unresolved[0]["toPort"], "unknown")
        self.assertTrue(unresolved[0]["candidates"])
        self.assertTrue(all(c["quality"] == "static_candidate" for c in unresolved[0]["candidates"]))

    def test_other_run_snapshot_or_profile_manifest_is_rejected_not_mixed(self):
        for key in ("runId", "snapshotId", "profileId"):
            rt = self.read(run=RUN, mf=manifest(**{key: "other"}))["runtime"]
            self.assertEqual(rt["status"], "rejected", key)
            self.assertEqual((rt["components"], rt["connections"], rt["checkpoints"]), ([], [], []))
            self.assertIn(key, rt["reason"])

    def test_invalid_manifest_components_are_rejected(self):
        comp = dict(path="a", declaredClass="x")
        self.assertEqual(self.read(run=RUN, mf=manifest(components=[comp, comp]))["runtime"]["status"], "rejected")
        self.assertEqual(self.read(run=RUN, mf=manifest(components=[dict(declaredClass="x")]))["runtime"]["status"], "rejected")

    def test_checkpoint_of_unknown_component_is_not_attached(self):
        rt = self.read(run=RUN, mf=manifest(checkpoints=[dict(path="nowhere", checkpointId="CP-X")]))["runtime"]
        self.assertEqual(rt["checkpoints"], [])
        self.assertEqual(rt["details"]["top.env.sb"]["checkpoints"], [])

    def test_no_uvm_class_or_empty_items_is_unknown(self):
        for items in ([], None):
            v = self.read(items=items)
            self.assertEqual((v["status"], v["static"]["tree"], v["static"]["classes"]), ("unknown", [], []))
            self.assertTrue(v["reason"])

    def test_static_connections_carry_source_spans_for_navigation(self):
        v = self.read()
        self.assertTrue(v["static"]["connections"])
        self.assertTrue(all(c["span"]["startLine"] > 0 and c["quality"] == "static_candidate" for c in v["static"]["connections"]))

    def test_view_is_json_serializable(self):
        json.dumps(self.read(run=RUN, mf=manifest()))


class Wiring(unittest.TestCase):
    def test_openapi_documents_route_served_by_serve(self):
        spec = json.loads((ROOT / "contracts/api/openapi.json").read_text(encoding="utf-8"))
        op = spec["paths"]["/api/uvm-environment/{snapshot}/{source}"]["get"]
        self.assertEqual(op["operationId"], "readUvmEnvironment")
        self.assertTrue({"200", "400", "404", "409"} <= set(op["responses"]))
        self.assertIn("run", [p["name"] for p in op["parameters"]])
        self.assertIn("/api/uvm-environment/", (ROOT / "src/sael/server/app.py").read_text(encoding="utf-8"))

    def test_app_wires_viewer_module_which_calls_the_api(self):
        app = (ROOT / "viewer/app/app.js").read_text(encoding="utf-8")
        self.assertIn("features/contracts/uvm-environment.mjs", app)
        self.assertIn("setupUvmEnvironment", app)
        self.assertIn("sael:source-jump", app)
        mod = (ROOT / "viewer/features/contracts/uvm-environment.mjs").read_text(encoding="utf-8")
        self.assertIn("/api/uvm-environment/", mod)

    def test_node_viewer_test(self):
        r = subprocess.run(["node", str(ROOT / "tests/uvm_environment.test.mjs")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
