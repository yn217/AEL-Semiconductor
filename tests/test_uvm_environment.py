from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import uvm_adapter
import uvm_environment as env
from source_index import open_source

SNAP, PROF, RUN = "s" * 64, "p1", "run1"


def manifest(**over):
    base = dict(runId=RUN, snapshotId=SNAP, profileId=PROF, connectionsObserved=True,
                components=[
                    dict(path="uvm_test_top.env", declaredClass="env_pkg.env_env", actualClass="env_pkg.env_env"),
                    dict(path="uvm_test_top.env.agt_a", declaredClass="env_pkg.env_agent", actualClass="env_pkg.env_agent", activeMode="active"),
                    dict(path="uvm_test_top.env.agt_b", declaredClass="env_pkg.env_agent", activeMode="passive"),
                    dict(path="uvm_test_top.env.sb", declaredClass="env_pkg.env_scoreboard", actualClass="x_pkg.fast_sb"),
                    dict(path="uvm_test_top.env.lone", declaredClass="env_pkg.env_monitor")],
                connections=[dict(**{"from": "uvm_test_top.env.agt_a.mon.ap", "to": "uvm_test_top.env.sb.imp_a"}),
                             dict(**{"from": "uvm_test_top.env.agt_b.mon.ap"})],
                checkpoints=[dict(path="uvm_test_top.env.sb", checkpointId="CP-1")])
    base.update(over)
    return base


class UvmEnvironmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result = uvm_adapter.inspect(open_source(ROOT / "tests/fixtures/uvm_env_example.sv"))
        cls.static = env.build_static(result["items"])

    def runtime(self, **over):
        return env.build_runtime(self.static, manifest(**over), RUN, SNAP, PROF)

    def test_static_candidates(self):
        s = self.static
        self.assertEqual([c["instanceName"] for c in s["constructions"] if c["parent"] == "env_pkg.env_env"],
                         ["agt_a", "agt_b", "sb"])
        self.assertTrue(all(c["quality"] == "static_candidate" for c in s["constructions"]))
        self.assertEqual(len(s["connections"]), 3)
        self.assertEqual([p["name"] for p in s["classes"]["env_pkg.env_agent"]["phases"]], ["build_phase", "connect_phase"])
        tree = env.static_tree(s)
        self.assertEqual([t["classId"] for t in tree], ["env_pkg.env_env"])
        agents = [c for c in tree[0]["children"] if c["classId"] == "env_pkg.env_agent"]
        self.assertEqual([a["instanceName"] for a in agents], ["agt_a", "agt_b"])  # same class, two instances
        self.assertEqual(agents[0]["children"][0]["instanceName"], "mon")
        self.assertEqual(agents[0]["children"][0]["quality"], "static_candidate")

    def test_runtime_requires_matching_run_snapshot_profile(self):
        with self.assertRaises(ValueError):
            env.build_runtime(self.static, manifest(), "", SNAP, PROF)
        for key in ("runId", "snapshotId", "profileId"):
            with self.assertRaises(ValueError, msg=key):
                self.runtime(**{key: "other"})
        with self.assertRaises(ValueError):
            env.build_runtime(self.static, None, RUN, SNAP, PROF)

    def test_duplicate_or_missing_path_rejected(self):
        comp = dict(path="a", declaredClass="x")
        with self.assertRaises(ValueError):
            self.runtime(components=[comp, comp])
        with self.assertRaises(ValueError):
            self.runtime(components=[dict(declaredClass="x")])

    def test_declared_actual_types_not_confused(self):
        rt = self.runtime()
        sb = env.component_detail(self.static, rt, "uvm_test_top.env.sb")
        self.assertEqual((sb["declaredClass"], sb["actualClass"], sb["overridden"]),
                         ("env_pkg.env_scoreboard", "x_pkg.fast_sb", True))
        b = env.component_detail(self.static, rt, "uvm_test_top.env.agt_b")
        self.assertEqual(b["actualClass"], env.UNKNOWN)  # not copied from the declared type
        self.assertFalse(b["overridden"])
        a = env.component_detail(self.static, rt, "uvm_test_top.env.agt_a")
        self.assertEqual(a["activeMode"], "active")
        self.assertEqual(b["activeMode"], "passive")
        self.assertEqual([p["name"] for p in a["phases"]], ["build_phase", "connect_phase"])
        self.assertTrue(a["source"]["startLine"] > 0)

    def test_unresolved_connection_lists_candidates_and_unknown_vs_missing(self):
        rt = self.runtime()
        b = env.component_detail(self.static, rt, "uvm_test_top.env.agt_b")
        self.assertEqual(b["connectionState"], "unresolved")
        unresolved = [c for c in rt["connections"] if c["status"] == "unresolved"][0]
        self.assertEqual(unresolved["toPort"], env.UNKNOWN)
        self.assertTrue(unresolved["candidates"])
        self.assertTrue(all(c["quality"] == "static_candidate" for c in unresolved["candidates"]))
        env_c = env.component_detail(self.static, rt, "uvm_test_top.env.lone")
        self.assertEqual(env_c["connectionState"], "missing")
        sb = env.component_detail(self.static, rt, "uvm_test_top.env.sb")
        self.assertEqual(sb["connectionState"], "observed")
        not_observed = self.runtime(connectionsObserved=False)
        self.assertEqual(env.component_detail(self.static, not_observed, "uvm_test_top.env.lone")["connectionState"], env.UNKNOWN)

    def test_checkpoints_are_links_only(self):
        rt = self.runtime(checkpoints=[dict(path="uvm_test_top.env.sb", checkpointId="CP-1"),
                                       dict(path="not.a.component", checkpointId="CP-9")])
        self.assertEqual([c["checkpointId"] for c in rt["checkpoints"]], ["CP-1"])
        with self.assertRaises(KeyError):
            env.component_detail(self.static, rt, "missing.path")


if __name__ == "__main__":
    unittest.main()
