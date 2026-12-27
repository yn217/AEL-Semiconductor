"""docs/55 acceptance (UVM-D01..D06, V55-AT-01..05) against an isolated fixture.

Expected values are hand-derived from FIXTURE (line numbers below), not copied from analyzer output.
Items the product does not implement yet fail with a message; nothing is skipped or xfailed.
"""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import uvm_adapter as uvm
import uvm_environment as env
from source_index import open_source

FIXTURE = """package p;
class tx extends uvm_sequence_item;
endclass
class drv extends uvm_driver;
  `uvm_component_utils(drv)
endclass
class drv2 extends drv;
  `uvm_component_utils(drv2)
endclass
class mon extends uvm_monitor;
  `uvm_component_utils(mon)
  uvm_analysis_port #(tx) ap;
endclass
class sb extends uvm_scoreboard;
  `uvm_component_utils(sb)
  uvm_analysis_imp #(tx, sb) imp;
  function void write(tx t);
  endfunction
endclass
class seq extends uvm_sequence #(tx);
  `uvm_object_utils(seq)
endclass
class env extends uvm_env;
  `uvm_component_utils(env)
  drv d0; drv d1; mon m; sb s;
  function void build_phase(uvm_phase phase);
    d0 = drv::type_id::create("d0", this);
    d1 = drv::type_id::create("d1", this);
    m = mon::type_id::create("m", this);
    s = sb::type_id::create("s", this);
    uvm_config_db#(int)::set(this, "d0", "mode", 1);
    uvm_config_db#(int)::get(this, "", "mode", mode);
  endfunction
  function void connect_phase(uvm_phase phase);
    m.ap.connect(s.imp);
  endfunction
  int mode;
endclass
class t extends uvm_test;
  `uvm_component_utils(t)
  function void build_phase(uvm_phase phase);
    drv::type_id::set_type_override(drv2::get_type());
  endfunction
endclass
endpackage
"""
CREATE_LINES = {"d0": 27, "d1": 28, "m": 29, "s": 30}
CONNECT_LINE = 35
CONFIG_SET_LINE, CONFIG_GET_LINE = 31, 32
OVERRIDE_LINE = 42


def run(text=FIXTURE, **kw):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "env.sv"
        p.write_text(text, encoding="utf8")
        return env.analyze(uvm.inspect(open_source(p)), text, **kw)


def diags(r, kind):
    return [d for d in r["diagnostics"] if d["kind"] == kind]


def manifest(run_id="r1", **kw):
    return dict(runId=run_id, **kw)


class UvmDetailAcceptance(unittest.TestCase):
    def test_d01_two_instances_of_one_class(self):
        creates = [c for c in run()["spans"]["build_create"] if c["requestedType"] == "drv"]
        self.assertEqual({c["instanceName"]: c["span"]["startLine"] for c in creates}, {"d0": 27, "d1": 28})
        single = FIXTURE.replace('    d1 = drv::type_id::create("d1", this);\n', "")
        self.assertEqual([c["instanceName"] for c in run(single)["spans"]["build_create"] if c["requestedType"] == "drv"], ["d0"])
        r = run(manifest=manifest(components=[dict(path="top.env.d0", declaredClass="drv"),
                                              dict(path="top.env.d1", declaredClass="drv")]), run_id="r1")
        self.assertEqual([c["path"] for c in r["runtime"]["components"]], ["top.env.d0", "top.env.d1"])

    def test_d02_declared_vs_actual_type(self):
        m = manifest(components=[dict(path="top.env.d0", declaredClass="drv", actualClass="drv2"),
                                 dict(path="top.env.d1", declaredClass="drv", actualClass="drv")])
        comps = {c["path"]: c for c in run(manifest=m, run_id="r1")["runtime"]["components"]}
        self.assertEqual((comps["top.env.d0"]["declaredClass"], comps["top.env.d0"]["actualClass"]), ("drv", "drv2"))
        self.assertTrue(comps["top.env.d0"]["overridden"])
        self.assertFalse(comps["top.env.d1"]["overridden"])
        static = run()
        self.assertEqual(static["runtime"]["components"], [])
        drv_create = next(c for c in static["candidates"]["factory"] if c["requestedType"] == "drv")
        self.assertEqual((drv_create["status"], drv_create["candidates"]), ("candidates", ["drv", "drv2"]))
        self.assertEqual(static["spans"]["factory_override"][0]["span"]["startLine"], OVERRIDE_LINE)
        no_ovr = run(FIXTURE.replace("drv::type_id::set_type_override(drv2::get_type());", ""))
        self.assertEqual(next(c for c in no_ovr["candidates"]["factory"] if c["requestedType"] == "drv")["status"], "unique")

    def test_d03_static_config_not_runtime_fact(self):
        cfg = next(c for c in run()["candidates"]["config"] if c["fieldName"] == "mode")
        self.assertFalse(cfg["resolved"])
        self.assertEqual((cfg["status"], [s["startLine"] for s in cfg["setSpans"]]), ("unique", [CONFIG_SET_LINE]))
        none = run(FIXTURE.replace('uvm_config_db#(int)::set(this, "d0", "mode", 1);', ""))
        self.assertEqual(next(c for c in none["candidates"]["config"] if c["fieldName"] == "mode")["status"], "unknown")
        self.assertFalse(run()["runtime"]["used"])

    def test_d04_missing_connection_vs_missing_observation(self):
        r = run(required_monitors=["m"])
        self.assertEqual(diags(r, "monitor_unconnected"), [])
        self.assertEqual(diags(r, "monitor_connection_unknown"), [])
        orphan = run(FIXTURE.replace("m.ap.connect(s.imp);", ""), required_monitors=["m"])
        self.assertEqual(diags(orphan, "monitor_connection_unknown")[0]["status"], "unknown")
        complete = run(FIXTURE.replace("m.ap.connect(s.imp);", ""), required_monitors=["m"],
                       manifest=manifest(observedMonitors=["m"], connectionsComplete=True), run_id="r1")
        self.assertEqual(diags(complete, "monitor_unconnected")[0]["status"], "error")
        self.assertEqual(diags(complete, "required_monitor_unobserved"), [])
        unobs = run(required_monitors=["m"], manifest=manifest(observedMonitors=[]), run_id="r1")
        self.assertEqual(diags(unobs, "required_monitor_unobserved")[0]["status"], "error")
        self.assertEqual(diags(unobs, "monitor_unconnected"), [])

    def test_monitor_name_is_a_path_segment_not_a_substring(self):
        text = FIXTURE.replace("m.ap.connect(s.imp);", "m10.ap.connect(s.imp);")
        result = run(text, required_monitors=["m"])
        self.assertEqual(diags(result, "monitor_connection_unknown")[0]["monitor"], "m")

    def test_config_type_mismatch_is_not_a_candidate(self):
        text = FIXTURE.replace('uvm_config_db#(int)::get(this, "", "mode", mode)',
                               'uvm_config_db#(string)::get(this, "", "mode", mode)')
        candidate = next(c for c in run(text)["candidates"]["config"] if c["fieldName"] == "mode")
        self.assertEqual((candidate["status"], candidate["setSpans"]), ("unknown", []))

    def test_d05_checker_comparison_and_sequence_stimulus_linked_separately(self):
        r = run()
        self.assertEqual([s["span"]["startLine"] for s in r["spans"]["connect"]], [CONNECT_LINE])
        self.assertEqual([s["name"] for s in r["index"]["sequences"]], ["seq"])
        self.assertIn("checkerLinks", r, "no checker comparison link is produced")
        self.assertIn("stimulusLinks", r, "no sequence stimulus link is produced")
        self.assertNotEqual(r["checkerLinks"], r["stimulusLinks"])
        self.assertEqual([(l["checker"], l["span"]["startLine"]) for l in r["checkerLinks"]], [("sb", CONNECT_LINE)])
        self.assertEqual([l["sequence"] for l in r["stimulusLinks"]], ["seq"])
        self.assertEqual(r["stimulusLinks"][0]["driver"], "unknown")

    def test_d05_no_links_without_connect_or_sequence(self):
        r = run(FIXTURE.replace("m.ap.connect(s.imp);", "").replace("class seq extends uvm_sequence #(tx);", "class seq extends uvm_object;"))
        self.assertEqual((r["checkerLinks"], r["stimulusLinks"]), ([], []))

    def test_d06_runs_not_mixed(self):
        m = manifest("r2", components=[dict(path="top.env.d0", declaredClass="drv", actualClass="drv2")])
        r = run(manifest=m, run_id="r1")
        self.assertEqual((r["runtime"]["used"], r["runtime"]["components"]), (False, []))
        self.assertEqual(diags(r, "manifest_run_mismatch")[0]["status"], "error")
        ok = run(manifest=m, run_id="r2")
        self.assertEqual(len(ok["runtime"]["components"]), 1)
        self.assertEqual(ok["runtime"]["components"][0]["runId"], "r2")


class UvmAcceptance(unittest.TestCase):
    def test_at01_fixture_expectations_independent_oracle(self):
        r = run()
        self.assertEqual({c["name"] for c in r["index"]["classes"]}, {"tx", "drv", "drv2", "mon", "sb", "seq", "env", "t"})
        self.assertEqual({c["requestedType"]: c["span"]["startLine"] for c in r["spans"]["build_create"] if c["requestedType"] != "drv"},
                         {"mon": CREATE_LINES["m"], "sb": CREATE_LINES["s"]})
        self.assertEqual([s["span"]["startLine"] for s in r["spans"]["config_get"]], [CONFIG_GET_LINE])
        broken = run(FIXTURE.replace("uvm_analysis_imp #(tx, sb) imp;", "uvm_analysis_imp #(other, sb) imp;"))
        self.assertEqual(len(diags(broken, "connection_type_mismatch")), 1)
        self.assertEqual(diags(r, "connection_type_mismatch"), [])

    def test_at02_missing_mismatch_unknown_distinct(self):
        broken = run(FIXTURE.replace("uvm_analysis_imp #(tx, sb) imp;", "uvm_analysis_imp #(other, sb) imp;"),
                     required_monitors=["m"], checkers=["sb"])
        by_kind = {d["kind"]: d["status"] for d in broken["diagnostics"]}
        self.assertEqual(by_kind, {"connection_type_mismatch": "error", "required_monitor_unobserved": "unknown",
                                   "checker_not_reached": "unknown"})
        seen = run(required_monitors=["m"], checkers=["sb"],
                   manifest=manifest(observedMonitors=["m"], reachedCheckers=[]), run_id="r1")
        self.assertEqual({d["kind"]: d["status"] for d in seen["diagnostics"]}, {"checker_not_reached": "error"})

    def test_at03_bidirectional_navigation(self):
        import uvm_environment_view as view
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "env.sv"
            p.write_text(FIXTURE, encoding="utf8")
            items = uvm.inspect(open_source(p))["items"]
        mf = dict(runId="r1", snapshotId="s1", profileId="p1",
                  components=[dict(path="top.env.d0", declaredClass="p.drv", actualClass="p.drv2")],
                  checkpoints=[dict(path="top.env.d0", checkpointId="CP1", specAnchor="REQ1", evidenceRef="EV1",
                                    sourceSpan=dict(startLine=27, endLine=27))])
        nav = view.read_view("s1", "p1", "ART", items, "r1", mf)["runtime"]["navigation"]["byRef"]
        for ref in ("component:top.env.d0", "class:p.drv", "class:p.drv2", "checkpoint:CP1", "REQ1", "EV1", "code:CP1"):
            self.assertIn(ref, nav)
            for edge in nav[ref]:
                self.assertIn(edge, nav[edge["fromRef"]])
                self.assertIn(edge, nav[edge["toRef"]])

    def test_at04_different_snapshot_or_profile_not_mixed(self):
        m = manifest("r1", snapshotId="s2", profile="p2", components=[dict(path="a", declaredClass="drv")])
        r = run(manifest=m, run_id="r1", snapshot_id="s1", profile="p1")
        self.assertFalse(r["runtime"]["used"])
        self.assertEqual(r["runtime"]["components"], [])

    def test_at05_not_run_and_demo_not_counted(self):
        for flag in (dict(status="not_run"), dict(demo=True)):
            m = manifest("r1", components=[dict(path="a", declaredClass="drv", actualClass="drv2")], **flag)
            r = run(manifest=m, run_id="r1")
            self.assertFalse(r["runtime"]["used"], flag)
            self.assertEqual(r["runtime"]["components"], [], flag)


class UvmFieldAndScopeTests(unittest.TestCase):
    def test_general_fields_indexed_with_owner_and_line(self):
        fields = {(f["class_"], f["name"]): f for f in run()["index"]["fields"]}
        want = {("env", "d0"): (25, "drv"), ("env", "d1"): (25, "drv"), ("env", "m"): (25, "mon"),
                ("env", "s"): (25, "sb"), ("env", "mode"): (37, "int")}
        for key, (line, typ) in want.items():
            self.assertEqual((fields[key]["span"]["startLine"], fields[key]["type"]), (line, typ), key)
        self.assertIn(("mon", "ap"), fields)

    def test_locals_and_arguments_are_not_fields(self):
        names = {(f["class_"], f["name"]) for f in run()["index"]["fields"]}
        self.assertNotIn(("sb", "t"), names)
        local = FIXTURE.replace("    d0 = drv::type_id::create", "    int tmp;\n    d0 = drv::type_id::create", 1)
        self.assertNotIn("tmp", {f["name"] for f in run(local)["index"]["fields"]})
        self.assertEqual(run("package p;\nendpackage\n")["index"]["fields"], [])

    def test_multiple_names_in_one_declaration(self):
        text = FIXTURE.replace("  int mode;", "  int a, b = 3;")
        names = {f["name"] for f in run(text)["index"]["fields"] if f["class_"] == "env"}
        self.assertTrue({"a", "b"} <= names)

    def test_manifest_connection_reconciled_with_static_connect(self):
        conn = [dict(**{"from": "top.env.m.ap", "to": "top.env.s.imp"})]
        rec = run(manifest=manifest(connections=conn), run_id="r1")["runtime"]["reconciliation"]
        self.assertEqual([r["status"] for r in rec], ["matched"])
        self.assertEqual(rec[0]["staticSpans"][0]["startLine"], CONNECT_LINE)

    def test_runtime_only_and_static_only_connections_not_asserted(self):
        other = [dict(**{"from": "top.env.x.ap", "to": "top.env.y.imp"})]
        rec = run(manifest=manifest(connections=other), run_id="r1")["runtime"]["reconciliation"]
        self.assertEqual({(r["source"], r["status"]) for r in rec}, {("runtime", "runtime_only"), ("static", "unknown")})
        done = run(manifest=manifest(connections=other, connectionsComplete=True), run_id="r1")["runtime"]["reconciliation"]
        self.assertIn(("static", "not_observed"), {(r["source"], r["status"]) for r in done})

    def test_snapshot_and_profile_each_gate_the_manifest(self):
        comps = [dict(path="a", declaredClass="drv")]
        for kw, kind in ((dict(snapshotId="s2", profile="p1"), "manifest_snapshot_mismatch"),
                         (dict(snapshotId="s1", profile="p2"), "manifest_profile_mismatch")):
            r = run(manifest=manifest(components=comps, **kw), run_id="r1", snapshot_id="s1", profile="p1")
            self.assertEqual((r["runtime"]["used"], len(diags(r, kind))), (False, 1), kind)
        ok = run(manifest=manifest(components=comps, snapshotId="s1", profile="p1"), run_id="r1", snapshot_id="s1", profile="p1")
        self.assertTrue(ok["runtime"]["used"])

    def test_manifest_without_snapshot_is_unknown_not_accepted(self):
        r = run(manifest=manifest(components=[dict(path="a", declaredClass="drv")]), run_id="r1", snapshot_id="s1")
        self.assertFalse(r["runtime"]["used"])
        self.assertEqual(diags(r, "manifest_snapshot_mismatch")[0]["status"], "unknown")

    def test_not_run_and_demo_report_diagnostic(self):
        for flag, kind in ((dict(status="not_run"), "manifest_not_run"), (dict(demo=True), "manifest_demo")):
            r = run(manifest=manifest(**flag), run_id="r1", required_monitors=["m"])
            self.assertEqual(len(diags(r, kind)), 1)
            self.assertEqual(diags(r, "required_monitor_unobserved")[0]["status"], "unknown")

    def test_inst_override_via_type_id_keeps_instance_path(self):
        text = FIXTURE.replace("drv::type_id::set_type_override(drv2::get_type());",
                               'drv::type_id::set_inst_override(drv2::get_type(), "top.env.d0");')
        ov = run(text)["spans"]["factory_override"][0]
        self.assertEqual((ov["requestedType"], ov["replacementType"], ov["instance"]), ("drv", "drv2", '"top.env.d0"'))


if __name__ == "__main__":
    unittest.main()
