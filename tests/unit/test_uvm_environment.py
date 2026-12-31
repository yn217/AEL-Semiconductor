from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import uvm_adapter as uvm
import uvm_environment as env
import uvm_environment_view as view
from source_index import open_source

PATH = ROOT / "tests/fixtures/uvm_env_example.sv"
TEXT = PATH.read_text(encoding="utf8")


def run(**kw):
    return env.analyze(uvm.inspect(open_source(PATH)), TEXT, **kw)


def kinds(result, kind):
    return [d for d in result["diagnostics"] if d["kind"] == kind]


class UvmEnvironmentTests(unittest.TestCase):
    def test_pattern_trace_requires_explicit_checkpoint_binding(self):
        pattern = dict(id="VP-1", profiles=["A"], expected=[dict(id="CP-1", stimulusRef="ST-1",
                                                                  timing="next cycle", observables=["data"])])
        binding = dict(patternId="VP-1", checkpointId="CP-1", path="p.mon", role="observe")
        self.assertEqual(env.pattern_trace(pattern, [binding], "A")["status"], "linked")
        self.assertEqual(env.pattern_trace(pattern, [dict(binding, patternId="VP-2")], "A")["status"], "unknown")
        self.assertEqual(env.pattern_trace(pattern, [binding, binding], "A")["status"], "unknown")
        self.assertEqual(env.pattern_trace(pattern, [binding], "B")["status"], "not_applicable")

    def test_comment_markers_in_config_strings_preserve_source_spans(self):
        source = 'string url = "http://host/*path*/"; // comment\nint x; /* block\ncomment */ int y;'
        cleaned = env._strip_comments(source)
        self.assertIn('"http://host/*path*/"', cleaned)
        self.assertNotIn('comment', cleaned)
        self.assertEqual(len(cleaned), len(source))
        self.assertEqual(cleaned.count('\n'), source.count('\n'))

    def test_index_and_individual_spans(self):
        r = run()
        names = {c["name"] for c in r["index"]["classes"]}
        self.assertTrue({"mon", "chk", "env", "ovr_test"} <= names)
        self.assertIn("build_phase", {p["name"] for p in r["index"]["phases"]})
        self.assertEqual([s["name"] for s in r["spans"]["analysis_port"]], ["ap"])
        self.assertEqual([s["name"] for s in r["spans"]["analysis_imp"]], ["imp"])
        self.assertEqual(len(r["spans"]["build_create"]), 3)
        self.assertEqual(len(r["spans"]["connect"]), 1)
        self.assertEqual(len(r["spans"]["config_set"]), 2)
        self.assertEqual(len(r["spans"]["config_get"]), 2)
        self.assertEqual(len(r["spans"]["factory_override"]), 2)
        self.assertGreaterEqual(len(r["spans"]["factory_registration"]), 4)
        line = TEXT.splitlines()[r["spans"]["connect"][0]["span"]["startLine"] - 1]
        self.assertIn("m0.ap.connect(c.imp)", line)

    def test_non_unique_factory_and_config_return_candidates(self):
        r = run()
        mon_creates = [c for c in r["candidates"]["factory"] if c["requestedType"] == "mon"]
        self.assertEqual(len(mon_creates), 2)
        self.assertTrue(all(c["status"] == "candidates" and c["candidates"] == ["mon", "mon2"] for c in mon_creates))
        chk = next(c for c in r["candidates"]["factory"] if c["requestedType"] == "chk")
        self.assertEqual((chk["status"], chk["candidates"]), ("unique", ["chk"]))
        cfg = r["candidates"]["config"]
        literal = next(c for c in cfg if c["fieldName"] == "depth")
        self.assertEqual((literal["status"], len(literal["setSpans"]), literal["resolved"]), ("candidates", 2, False))
        self.assertEqual(next(c for c in cfg if c["fieldName"] is None)["status"], "unknown")

    def test_type_mismatch_is_separate_and_static(self):
        mm = kinds(run(), "connection_type_mismatch")
        self.assertEqual(len(mm), 1)
        self.assertEqual((mm[0]["fromType"], mm[0]["toType"]), ("txn_a", "txn_b"))

    def test_missing_information_is_not_disconnected(self):
        r = run(required_monitors=["m9"], checkers=["c"])
        self.assertEqual(kinds(r, "monitor_connection_unknown")[0]["status"], "unknown")
        self.assertEqual(kinds(r, "required_monitor_unobserved")[0]["status"], "unknown")
        self.assertEqual(kinds(r, "checker_not_reached")[0]["status"], "unknown")
        self.assertEqual(kinds(r, "monitor_unconnected"), [])
        self.assertFalse(r["runtime"]["used"])

    def test_manifest_same_run(self):
        manifest = dict(runId="r1", components=[dict(path="top.env.m0", declaredClass="mon", actualClass="mon2"),
                                                dict(path="top.env.m1", declaredClass="mon", actualClass="mon"),
                                                dict(path="top.env.x", declaredClass="mon")],
                        observedMonitors=["m0"], reachedCheckers=[], connectionsComplete=True)
        r = run(manifest=manifest, run_id="r1", required_monitors=["m0", "m1"], checkers=["c"])
        comps = {c["path"]: c for c in r["runtime"]["components"]}
        self.assertTrue(comps["top.env.m0"]["overridden"])
        self.assertFalse(comps["top.env.m1"]["overridden"])
        self.assertEqual(comps["top.env.x"]["status"], "unknown")
        self.assertEqual([d["monitor"] for d in kinds(r, "required_monitor_unobserved")], ["m1"])
        self.assertEqual([d["checker"] for d in kinds(r, "checker_not_reached")], ["c"])
        self.assertEqual(kinds(r, "checker_not_reached")[0]["status"], "error")

    def test_manifest_from_other_run_is_not_mixed(self):
        manifest = dict(runId="r2", components=[dict(path="a", declaredClass="mon", actualClass="mon2")])
        r = run(manifest=manifest, run_id="r1")
        self.assertFalse(r["runtime"]["used"])
        self.assertEqual(r["runtime"]["components"], [])
        self.assertEqual(kinds(r, "manifest_run_mismatch")[0]["status"], "error")

    def test_manifest_without_run_id_and_empty_input(self):
        r = run(manifest=dict(components=[]))
        self.assertFalse(r["runtime"]["used"])
        self.assertEqual(kinds(r, "manifest_run_mismatch")[0]["status"], "unknown")
        empty = env.analyze(dict(items=[]), "")
        self.assertEqual((empty["diagnostics"], empty["index"]["classes"]), ([], []))

    def test_manifest_connection_type_mismatch(self):
        manifest = dict(runId="r1", connections=[{"from": "m0.ap", "to": "c.imp", "fromType": "a", "toType": "b"}])
        r = run(manifest=manifest, run_id="r1")
        self.assertTrue(any(d.get("source") == "manifest" for d in kinds(r, "connection_type_mismatch")))

    def test_virtual_interface_index_separates_declaration_and_config(self):
        vif_path = ROOT / "tests/fixtures/uvm_virtual_if_example.sv"
        r = env.analyze(uvm.inspect(open_source(vif_path)), vif_path.read_text(encoding="utf8"))
        found = {(v["name"], v["type"], v["basis"]) for v in r["index"]["virtualInterfaces"]}
        self.assertEqual(found, {("vif", "my_if", "declaration"), ("oif", "other_if", "declaration"),
                                 ("vif", "my_if", "config_db_set")})
        self.assertNotIn("helper", {v["name"] for v in r["index"]["virtualInterfaces"]})
        self.assertEqual(run()["index"]["virtualInterfaces"], [])

    def test_artifact_digest_with_unknown_source_and_approval(self):
        import hashlib
        r = run()
        self.assertEqual(r["artifact"], dict(digest="sha256:" + hashlib.sha256(TEXT.encode("utf8")).hexdigest(),
                                             source="unknown", approval="unknown"))
        self.assertEqual(run(source="uvm_env_example.sv", approval="approved")["artifact"]["source"], "uvm_env_example.sv")
        self.assertEqual(env.analyze(dict(items=[]), "")["artifact"]["approval"], "unknown")


S = lambda n: dict(startLine=n, startColumn=1, endLine=n, endColumn=2)
ITEMS = [
    dict(kind="class", name="drv", scope="p", role="uvm_driver", span=S(1)),
    dict(kind="call", name="seq_item_port.get_next_item", scope="p.drv.run_phase", category="sequence", span=S(2)),
    dict(kind="call", name="seq_item_port.item_done", scope="p.drv.run_phase", category="sequence", span=S(3)),
    dict(kind="class", name="mon", scope="p", role="uvm_monitor", span=S(4)),
    dict(kind="call", name="ap.write", scope="p.mon.run_phase", category="analysis", span=S(5)),
    dict(kind="class", name="sb", scope="p", role="uvm_scoreboard", span=S(6)),
    dict(kind="function", name="compare_data", scope="p.sb", span=S(7)),
    dict(kind="function", name="run_x", scope="p.sb", span=S(8)),
    dict(kind="class", name="seq", scope="p", role="uvm_sequence", span=S(9)),
    dict(kind="call", name="start_item", scope="p.seq.body", category="sequence", span=S(10)),
    dict(kind="call", name="uvm_config_db#(int)::set", scope="p.drv.build_phase", category="config", span=S(11)),
    dict(kind="covergroup", name="cg", scope="p", span=S(12)),
]
RUN = dict(runId="r1", profile="A", handshakes=[dict(driver="p.drv", cycles=[3, 4])],
           samples=[dict(monitor="p.mon", sampleEvent="posedge clk")], activeModes={"env.a0": "active"},
           factoryOverrides=[dict(requested="drv", replacement="drv2")],
           scoreboards={"p.sb": dict(compareFunction="compare_data", expectedGeneration="model.predict")})


class UvmRoleTraceTests(unittest.TestCase):
    def test_role_traces(self):
        t = env.build_traces(ITEMS, "A")["traces"]
        self.assertEqual(set(t), set(env.ROLES))
        for r in env.ROLES:
            self.assertTrue(t[r], r)
        self.assertEqual(t["observe"][0]["scope"], "p.mon.run_phase")

    def test_static_checkpoints_not_confirmed(self):
        cps = {c["checkpoint"] + c["component"]: c for c in env.build_checkpoints(ITEMS, "A")["checkpoints"]}
        self.assertEqual(cps["driver_handshakep.drv"]["status"], "unverified")
        self.assertEqual(cps["monitor_samplep.mon"]["status"], "unknown")
        self.assertEqual(cps["scoreboard_comparep.sb"]["status"], "candidate")
        self.assertEqual(cps["scoreboard_expectedp.sb"]["status"], "unknown")

    def test_run_evidence(self):
        cps = {c["checkpoint"]: c for c in env.build_checkpoints(ITEMS, "A", RUN)["checkpoints"]}
        self.assertTrue(all(c["status"] == "observed" for c in cps.values()))
        self.assertEqual(cps["monitor_sample"]["sampleTime"], "posedge clk")

    def test_profile_mismatch_ignored(self):
        res = env.build_checkpoints(ITEMS, "B", RUN)
        self.assertEqual(res["diagnostics"][0]["code"], "profile_mismatch")
        self.assertTrue(all(c["status"] != "observed" for c in res["checkpoints"]))
        self.assertEqual(env.configuration("B", RUN)["activeMode"]["status"], "unknown")
        self.assertEqual(env.configuration(None, RUN)["diagnostics"][0]["code"], "profile_mismatch")

    def test_configuration(self):
        self.assertEqual(env.configuration("A")["factoryOverrides"]["status"], "unknown")
        c = env.configuration("A", RUN)
        self.assertEqual(c["factoryOverrides"][0]["replacement"], "drv2")
        c = env.configuration("A", dict(runId="r2", profile="A"))
        self.assertEqual(c["activeMode"]["status"], "unknown")
        self.assertEqual(env.configuration("A", dict(profile="A"))["diagnostics"][0]["code"], "run_without_id")

    def test_sequence_name_insufficient(self):
        cps = env.build_checkpoints(ITEMS, "A")["checkpoints"]
        self.assertEqual(env.link_pattern(dict(sequenceName="seq"), cps)["status"], "unknown")
        p = dict(sequenceName="seq", requiredCheckpoints=["driver_handshake"])
        self.assertEqual(env.link_pattern(p, cps)["status"], "unverified")
        self.assertEqual(env.link_pattern(p, env.build_checkpoints(ITEMS, "A", RUN)["checkpoints"])["status"], "observed")
        self.assertEqual(env.link_pattern(dict(requiredCheckpoints=["nope"]), cps)["status"], "unknown")

    def test_empty(self):
        self.assertEqual(env.build_checkpoints([], "A")["checkpoints"], [])

    def test_real_adapter_output_roles(self):
        items = uvm.inspect(open_source(ROOT / "tests/fixtures/uvm_role_example.sv"))["items"]
        t = env.build_traces(items, "A")["traces"]
        self.assertEqual({r["scope"] for r in t["setup"]}, {"role_env", "role_env.build_phase"})
        self.assertIn("role_seq.body", {r["scope"] for r in t["stimulus"]})
        self.assertEqual([r["scope"] for r in t["observe"]], ["role_mon.run_phase"])
        self.assertEqual([r["scope"] for r in t["check"]], ["role_sb"])

    def test_handshake_without_cycles_and_sample_without_time_are_not_observed(self):
        run = dict(RUN, handshakes=[dict(driver="p.drv")], samples=[dict(monitor="p.mon")])
        cps = {c["checkpoint"]: c for c in env.build_checkpoints(ITEMS, "A", run)["checkpoints"]}
        self.assertEqual(cps["driver_handshake"]["status"], "unverified")
        self.assertEqual(cps["monitor_sample"]["status"], "unknown")
        self.assertIsNone(cps["monitor_sample"]["sampleTime"])

    def test_conflicting_sample_times_are_unknown_and_checkpoint_keeps_source(self):
        run = dict(RUN, samples=[dict(monitor="p.mon", sampleEvent="posedge clk"),
                                 dict(monitor="p.mon", sampleEvent="negedge clk")])
        cp = next(c for c in env.build_checkpoints(ITEMS, "A", run)["checkpoints"] if c["checkpoint"] == "monitor_sample")
        self.assertEqual((cp["status"], cp["sampleTime"]), ("unknown", None))
        self.assertEqual(cp["candidates"], ["negedge clk", "posedge clk"])
        ok = next(c for c in env.build_checkpoints(ITEMS, "A", RUN)["checkpoints"] if c["checkpoint"] == "monitor_sample")
        self.assertEqual(ok["source"], S(4))

    def test_same_role_components_are_linked_per_component(self):
        items = ITEMS + [dict(kind="class", name="drv2", scope="p", role="uvm_driver", span=S(20))]
        cps = env.build_checkpoints(items, "A", RUN)["checkpoints"]
        pattern = dict(requiredCheckpoints=["driver_handshake"])
        self.assertEqual(env.link_pattern(pattern, cps)["status"], "unknown")
        self.assertEqual(env.link_pattern(dict(pattern, component="p.drv"), cps)["status"], "observed")
        self.assertEqual(env.link_pattern(dict(pattern, component="p.drv2"), cps)["status"], "unverified")

    def test_run_of_other_snapshot_not_run_or_demo_is_excluded(self):
        self.assertEqual(env.configuration("A", dict(RUN, snapshotId="SNAP"), "SNAP")["runId"], "r1")
        for run, code in ((dict(RUN, snapshotId="OTHER"), "snapshot_mismatch"),
                          (dict(RUN, status="not_run"), "run_not_executed"),
                          (dict(RUN, demo=True), "run_not_executed")):
            res = env.build_checkpoints(ITEMS, "A", run, snapshot="SNAP")
            self.assertEqual(res["diagnostics"][0]["code"], code)
            self.assertTrue(all(c["status"] != "observed" for c in res["checkpoints"]))
            self.assertEqual(env.configuration("A", run, "SNAP")["activeMode"]["status"], "unknown")


import uvm_adapter
import uvm_environment as env
from source_index import open_source

SNAP, PROF, VRUN = "s" * 64, "p1", "run1"


def manifest(**over):
    base = dict(runId=VRUN, snapshotId=SNAP, profileId=PROF, connectionsObserved=True, connectionsComplete=True,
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


class UvmEnvironmentViewTests(unittest.TestCase):
    def test_demo_and_incomplete_connection_evidence_are_not_runtime_facts(self):
        for flag in (dict(demo=True), dict(status="not_run")):
            with self.assertRaisesRegex(ValueError, "not execution evidence"):
                self.runtime(**flag)
        rt = self.runtime(connectionsComplete=False)
        self.assertEqual(env.component_detail(self.static, rt, "uvm_test_top.env.lone")["connectionState"], env.UNKNOWN)

    @classmethod
    def setUpClass(cls):
        result = uvm.inspect(open_source(ROOT / "tests/fixtures/uvm_env_view_example.sv"))
        cls.static = env.build_static(result["items"])

    def runtime(self, **over):
        return env.build_runtime(self.static, manifest(**over), VRUN, SNAP, PROF)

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
            env.build_runtime(self.static, None, VRUN, SNAP, PROF)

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

    def test_view_exposes_static_role_evidence(self):
        items = uvm.inspect(open_source(ROOT / "tests/fixtures/uvm_role_example.sv"))["items"]
        v = view.read_view(SNAP, PROF, "src", items)
        self.assertEqual(set(v["roleTraces"]), set(env.ROLES))
        self.assertTrue(v["roleTraces"]["stimulus"])
        self.assertTrue(all(c["status"] != "observed" for c in v["staticCheckpoints"]))
        empty = view.read_view(SNAP, PROF, "src", [])
        self.assertTrue(all(t == [] for t in empty["roleTraces"].values()))

    def test_checkpoints_are_links_only(self):
        rt = self.runtime(checkpoints=[dict(path="uvm_test_top.env.sb", checkpointId="CP-1"),
                                       dict(path="not.a.component", checkpointId="CP-9")])
        self.assertEqual([c["checkpointId"] for c in rt["checkpoints"]], ["CP-1"])
        with self.assertRaises(KeyError):
            env.component_detail(self.static, rt, "missing.path")


if __name__ == "__main__":
    unittest.main()
