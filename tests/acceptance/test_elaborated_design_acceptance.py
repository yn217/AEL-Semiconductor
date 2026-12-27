"""Acceptance tests for docs/92 (ELAB-D01..D10, SYS-92-01..04).
Expected values are written by hand from the spec text and the SV source of each fixture, not copied from output.
Items the product does not implement yet fail on purpose (no skip/xfail)."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import threading
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Namespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import elaboration
import elaboration_jobs
import elaborated_design
from source_index import open_source
import sv_macros

CASES = ROOT / "tests/contracts/analysis-engine-cases.json"


def profile(text, top="top", defines=None, parameters=None):
    return dict(tops=[top], defines=defines or {}, parameters=parameters or {}, includeDirs=[],
                sources=[dict(id="A1", path="a.sv", text=text)], includes=[])


def elaborate(text, **kw):
    return elaboration.compile_profile(profile(text, **kw))


def by_path(result):
    return {row["path"]: row for row in result["items"]}


def record(prof):
    return dict(configDigest=elaboration.config_digest(prof), configParts=elaboration.config_parts(prof))


def run_job(model, baseline, result):
    """Run one elaboration job whose worker returns `result`; return the job's final public state."""
    slot = threading.Semaphore(1)
    jobs = elaboration_jobs.ElaborationJobs(slot)
    with patch.object(elaboration, "run", return_value=result):
        started = jobs.start(model, baseline=baseline)
        slot.acquire(timeout=30)
        slot.release()
    return jobs.get(started["jobId"], model.snapshot_id)


WIDTH_OK = ("module leaf #(parameter WIDTH=1)(input [WIDTH-1:0] d, output [WIDTH-1:0] q); assign q=d; endmodule\n"
            "module top; wire [7:0] a,b; wire [15:0] c,e;\n leaf #(.WIDTH(8)) u8(.d(a),.q(b));\n"
            " leaf #(.WIDTH(16)) u16(.d(c),.q(e));\nendmodule\n")
WIDTH_BAD = WIDTH_OK.replace("#(.WIDTH(16))", "#(.WIDTH(8))")

GEN_OK = ("module leaf; endmodule\nmodule top #(parameter SEL=0);\n"
          " for (genvar i=0;i<3;i++) begin : g leaf u(); end\n"
          " if (SEL) begin : on leaf yes(); end else begin : off leaf no(); end\nendmodule\n")

CONN = ("module leaf(input a, input b, output y); assign y=a&b; endmodule\n"
        "module top; wire p,q,r,s,t,v;\n leaf n(.a(p),.b(q),.y(r));\n leaf pos(s,t,v);\n leaf open(.a(p),.b(),.y());\nendmodule\n")

CONCAT = ("module leaf(input [7:0] d, output [3:0] q); assign q=d[3:0]; endmodule\n"
          "module top; wire [3:0] h,l; wire [3:0] o; leaf u({h,l},o); endmodule\n")


class ElabD(unittest.TestCase):
    def test_d01_two_widths_one_definition(self):
        rows = by_path(elaborate(WIDTH_OK))
        self.assertEqual({k: v["parameters"]["WIDTH"] for k, v in rows.items() if k != "top"},
                         {"top.u8": "8", "top.u16": "16"})
        self.assertEqual({v["module"] for k, v in rows.items() if k != "top"}, {"leaf"})
        self.assertEqual(rows["top.u16"]["ports"][0]["type"], "logic[15:0]")

    def test_d01_fault_identical_widths_are_not_distinguished(self):
        rows = by_path(elaborate(WIDTH_BAD))
        self.assertEqual(rows["top.u8"]["parameters"]["WIDTH"], rows["top.u16"]["parameters"]["WIDTH"])
        self.assertNotEqual(rows["top.u16"]["parameters"]["WIDTH"], "16")

    def test_d02_generate_for_and_unselected_branch(self):
        result = elaborate(GEN_OK)
        paths = sorted(by_path(result))
        self.assertEqual([p for p in paths if p.startswith("top.g")], ["top.g[0].u", "top.g[1].u", "top.g[2].u"])
        self.assertIn("top.off.no", paths)
        self.assertNotIn("top.on.yes", paths)
        self.assertEqual([u["name"] for u in result["unselected"]], ["on"])

    def test_d02_fault_selecting_other_branch_swaps_them(self):
        result = elaborate(GEN_OK, parameters={"SEL": 1})
        paths = by_path(result)
        self.assertIn("top.on.yes", paths)
        self.assertNotIn("top.off.no", paths)
        self.assertEqual([u["name"] for u in result["unselected"]], ["off"])

    def test_d03_named_positional_unconnected(self):
        rows = by_path(elaborate(CONN))
        styles = {k: [c.get("style") for c in rows[k].get("connections", [])] for k in ("top.n", "top.pos", "top.open")}
        self.assertEqual(styles["top.n"], ["named"] * 3)
        self.assertEqual(styles["top.pos"], ["positional"] * 3)
        states = {c["port"]: c["state"] for c in rows["top.open"].get("connections", [])}
        self.assertEqual(states, {"a": "connected", "b": "unconnected", "y": "unconnected"})

    def test_d03_fault_unresolved_port_is_not_unconnected(self):
        result = elaborate(CONN.replace(".y(r)", ".zz(r)", 1))
        self.assertEqual(result["status"], "error")

    def test_d04_concatenation_and_width_conversion(self):
        rows = by_path(elaborate(CONCAT))
        conn = {c["port"]: c for c in rows["top.u"].get("connections", [])}
        self.assertEqual(conn["d"]["actualWidth"], 8)
        self.assertEqual(conn["d"]["formKind"], "concatenation")

    def test_d04_fault_width_mismatch_is_reported(self):
        rows = by_path(elaborate(CONCAT.replace("{h,l}", "h")))
        conn = {c["port"]: c for c in rows["top.u"].get("connections", [])}
        self.assertEqual((conn["d"]["actualWidth"], conn["d"]["formalWidth"]), (4, 8))
        self.assertEqual(conn["d"]["conversion"], "zero_extend")

    def _macro(self, text):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "m.sv"
            path.write_bytes(text.encode())
            return sv_macros.scan(open_source(path))

    def test_d05_macro_definition_and_call_spans(self):
        scanned = self._macro("`define W 8\nmodule m; wire [`W-1:0] x; endmodule\n")
        # `define W: name W is line 1, column 9. Call `W: byte 12 ("`define W 8\n") + 16 ("module m; wire [").
        self.assertEqual(scanned[0], {"W": [(1, 9)]})
        self.assertEqual(self._call_offsets(scanned[1]), [28])

    def test_d05_fault_call_without_definition_has_no_definition_span(self):
        scanned = self._macro("module m; wire [`W-1:0] x; endmodule\n")
        self.assertEqual(scanned[0], {})
        self.assertEqual(self._call_offsets(scanned[1]), [16])

    def test_d05_definition_and_call_end_offsets(self):
        spans = elaborated_design.macro_spans("`define W 8\nmodule m; wire [`W-1:0] x; endmodule\n")
        self.assertEqual(spans["definitions"], [dict(name="W", line=1, offset=8, end=9)])
        self.assertEqual([(c["name"], c["line"], c["column"], c["offset"], c["end"], c["definition"])
                          for c in spans["calls"]], [("W", 2, 17, 28, 30, "defined")])

    def test_d05_fault_call_without_definition_has_unknown_definition(self):
        spans = elaborated_design.macro_spans("module m; wire [`W-1:0] x; endmodule\n")
        self.assertEqual(spans["definitions"], [])
        self.assertEqual([(c["name"], c["line"], c["column"], c["offset"], c["end"], c["definition"])
                          for c in spans["calls"]], [("W", 1, 17, 16, 18, "unknown")])

    @staticmethod
    def _call_offsets(bits):
        return [i * 8 + b for i, byte in enumerate(bits) for b in range(8) if byte >> b & 1]

    def test_d06_unresolved_package_is_partial(self):
        result = elaborate("module top; import pk::*; leaf u(); endmodule\nmodule leaf; endmodule\n")
        self.assertEqual(result["status"], "partial")
        self.assertEqual([(u["kind"], u["name"]) for u in result["unresolved"]], [("package", "pk")])
        self.assertIn("top.u", by_path(result))

    def test_d06_qualified_unresolved_package_is_partial(self):
        result = elaborate("module top; logic [nopkg::W-1:0] a; nopkg::t b; endmodule\n")
        self.assertEqual(result["status"], "partial")
        self.assertEqual([(u["kind"], u["name"]) for u in result["unresolved"]], [("package", "nopkg")] * 2)
        self.assertEqual(result["errorCount"], 2)
        self.assertIn("top", by_path(result))

    def test_d06_unresolved_package_in_assign_is_unknown_not_a_crash(self):
        result = elaborate("module top; wire q; assign q = nopkg::X; endmodule\n")
        self.assertEqual(result["status"], "partial")
        processes = by_path(result)["top"]["processes"]
        self.assertEqual([(p["kind"], p["lhs"]) for p in processes], [("unknown_statement", None)])

    def test_d06_fault_resolved_package_is_not_partial(self):
        result = elaborate("package pk; typedef logic [3:0] t; endpackage\n"
                           "module top; import pk::*; t x; endmodule\n")
        self.assertEqual(result["status"], "elaborated")
        self.assertNotIn("unresolved", result)

    def test_d07_blackbox_ports_are_not_invented(self):
        result = elaborate("module top; wire a; ghost g(.x(a)); endmodule\n")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["items"], [])
        self.assertEqual([(u["kind"], u["name"]) for u in result["unresolved"]], [("module", "ghost")])

    def test_d07_fault_defined_module_keeps_its_ports(self):
        result = elaborate("module ghost(input x); endmodule\nmodule top; wire a; ghost g(.x(a)); endmodule\n")
        self.assertEqual([p["name"] for p in by_path(result)["top.g"]["ports"]], ["x"])

    def test_d08_multiple_drivers_by_type_and_scope(self):
        text = ("module top; wire w; logic r; assign w=1'b0; assign w=1'b1;\n"
                " always_comb r=1'b0; always_comb r=1'b1; endmodule\n")
        drivers = elaborate(text).get("drivers", [])
        self.assertEqual({d["signal"]: d["kind"] for d in drivers},
                         {"top.w": "continuous", "top.r": "procedural"})

    def test_d08_fault_single_driver_reports_none(self):
        result = elaborate("module top; wire w; assign w=1'b0; endmodule\n")
        self.assertEqual(result.get("drivers"), [])

    def test_d08_same_name_in_two_instances_is_not_mixed(self):
        text = ("module leaf; wire w; assign w=1'b0; assign w=1'b1; endmodule\n"
                "module top; wire w; assign w=1'b1; leaf u1(); leaf u2(); endmodule\n")
        drivers = {d["signal"]: d["count"] for d in elaborate(text).get("drivers", [])}
        self.assertEqual(drivers, {"top.u1.w": 2, "top.u2.w": 2})

    def test_d08_fault_instance_driver_does_not_add_to_top_signal(self):
        text = ("module leaf; wire w; assign w=1'b0; endmodule\n"
                "module top; wire w; assign w=1'b0; assign w=1'b1; leaf u(); endmodule\n")
        drivers = {d["signal"]: d["count"] for d in elaborate(text).get("drivers", [])}
        self.assertEqual(drivers, {"top.w": 2})

    def test_d08_same_name_in_generate_blocks_is_not_mixed(self):
        text = ("module top; for (genvar i=0;i<2;i++) begin : g wire w; assign w=1'b0; assign w=1'b1; end\n"
                " wire w; assign w=1'b0; endmodule\n")
        drivers = {d["signal"]: d["count"] for d in elaborate(text).get("drivers", [])}
        self.assertEqual(drivers, {"top.g[0].w": 2, "top.g[1].w": 2})

    def test_d09_profile_change_invalidates_old_result(self):
        old = profile(WIDTH_OK)
        stored = dict(configDigest=elaboration.config_digest(old), configParts=elaboration.config_parts(old))
        self.assertEqual(elaboration.invalidated_by(stored, deepcopy(old)), [])
        new = deepcopy(old)
        new["defines"] = {"X": "1"}
        self.assertEqual(elaboration.invalidated_by(stored, new), ["defines"])

    def test_d09_language_and_tool_mode_change_invalidates_old_result(self):
        old = dict(profile(WIDTH_OK), languageMode="systemverilog", toolMode="generic")
        stored = dict(configDigest=elaboration.config_digest(old), configParts=elaboration.config_parts(old))
        self.assertEqual(elaboration.invalidated_by(stored, deepcopy(old)), [])
        self.assertEqual(elaboration.invalidated_by(stored, dict(old, languageMode="verilog")), ["languageMode"])
        self.assertEqual(elaboration.invalidated_by(stored, dict(old, toolMode="vendor")), ["toolMode"])

    def test_d09_fault_result_without_digest_is_never_current(self):
        self.assertEqual(elaboration.invalidated_by({}, profile(WIDTH_OK)), ["unknown"])

    def test_d10_cross_os_normalised_result(self):
        lf = elaborate(WIDTH_OK)
        again = elaborate(WIDTH_OK)
        for key in ("parserVersion", "platform", "normalizedDigest"):
            self.assertIn(key, lf)
        self.assertEqual(lf["normalizedDigest"], again["normalizedDigest"])
        # Another OS differs only in platform text and diagnostics wording; neither may change the digest.
        self.assertEqual(lf["normalizedDigest"], elaboration.normalized_digest(dict(again, platform="other-os", diagnostics="x")))

    def test_d10_fault_different_design_changes_normalised_digest(self):
        self.assertNotEqual(elaborate(WIDTH_OK)["normalizedDigest"], elaborate(WIDTH_BAD)["normalizedDigest"])

    def test_d10_fault_windows_style_paths_are_rejected(self):
        for bad in ("..\\x.sv", "C:\\x.sv", "/abs.sv"):
            with self.assertRaises(ValueError):
                elaboration.model_loader_path(bad)


class Sys92(unittest.TestCase):
    def test_sys01_combined_scenario(self):
        text = ("module leaf #(parameter W=1)(input [W-1:0] d); endmodule\n"
                "module top; wire [7:0] a; wire [15:0] b;\n"
                " for (genvar i=0;i<2;i++) begin : g leaf #(.W(8)) u(.d(a)); end\n"
                " leaf #(.W(16)) wide(.d(b));\nendmodule\n")
        rows = by_path(elaborate(text))
        self.assertEqual(sorted(rows), ["top", "top.g[0].u", "top.g[1].u", "top.wide"])
        self.assertEqual(rows["top.wide"]["parameters"]["W"], "16")

    def test_sys01_multiple_drivers_and_macro_source(self):
        text = ("`define W 1\nmodule top; wire [`W-1:0] w; assign w=1'b0; assign w=1'b1; endmodule\n")
        drivers = elaborate(text)["drivers"]
        self.assertEqual([(d["signal"], d["kind"], d["count"]) for d in drivers], [("top.w", "continuous", 2)])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "m.sv"
            path.write_bytes(text.encode())
            definitions, calls = sv_macros.scan(open_source(path))[:2]
        self.assertEqual(definitions, {"W": [(1, 9)]})
        self.assertEqual([i * 8 + b for i, v in enumerate(calls) for b in range(8) if v >> b & 1], [30])

    def test_sys01_fault_unresolved_module_fails_whole_run(self):
        self.assertEqual(elaborate("module top; nope u(); endmodule\n")["status"], "error")

    def test_sys02_mixed_snapshot_or_profile_is_rejected(self):
        a, b = profile(WIDTH_OK), profile(WIDTH_OK, defines={"X": "1"})
        self.assertTrue(hasattr(elaboration, "require_same_profile"))
        with self.assertRaises(ValueError):
            elaboration.require_same_profile(a, b)

    def test_sys02_fault_same_profile_is_accepted(self):
        self.assertTrue(hasattr(elaboration, "require_same_profile"))
        elaboration.require_same_profile(profile(WIDTH_OK), profile(WIDTH_OK))

    def test_sys02_job_refuses_result_from_another_profile(self):
        old = dict(elaborate(WIDTH_OK), **record(profile(WIDTH_OK)))
        other = dict(elaborate(WIDTH_OK, defines={"X": "1"}), **record(profile(WIDTH_OK, defines={"X": "1"})))
        model, baseline = Namespace(snapshot_id="S2", profile="p", elaboration_result=None), Namespace(snapshot_id="S1", profile="p", elaboration_result=old)
        state = run_job(model, baseline, other)
        self.assertEqual(state["state"], "failed")
        self.assertEqual(state["errorCode"], "invalid_input")
        self.assertIsNone(model.elaboration_result)
        self.assertIs(baseline.elaboration_result, old)

    def test_sys02_job_accepts_result_from_same_profile(self):
        old = dict(elaborate(WIDTH_OK), **record(profile(WIDTH_OK)))
        new = dict(elaborate(WIDTH_OK), **record(profile(WIDTH_OK)))
        model, baseline = Namespace(snapshot_id="S2", profile="p", elaboration_result=None), Namespace(snapshot_id="S1", profile="p", elaboration_result=old)
        state = run_job(model, baseline, new)
        self.assertEqual(state["state"], "completed")
        self.assertIs(model.elaboration_result, new)

    def test_sys03_failure_is_explicit_and_not_success(self):
        result = elaborate("module top; wire w; assign w = undeclared_y; endmodule\n")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["items"], [])
        self.assertTrue(result["diagnostics"])

    def test_sys03_fault_failed_run_does_not_replace_stored_result(self):
        self.assertTrue(hasattr(elaboration, "publish"))
        old = elaborate("module top; endmodule\n")
        bad = elaborate("module top; missing u(); endmodule\n")
        current, outcome = elaboration.publish(old, bad)
        self.assertIs(current, old)
        self.assertFalse(outcome["published"])

    def test_sys03_interrupted_and_unsupported_runs_do_not_replace_stored_result(self):
        old = elaborate("module top; endmodule\n")
        limit = dict(old, status="limit", truncated=True)
        partial = elaborate("module top; import pk::*; endmodule\n")
        for result in (limit, partial):
            current, outcome = elaboration.publish(old, result)
            self.assertIs(current, old)
            self.assertFalse(outcome["published"])
            self.assertTrue(outcome["failedScopes"])

    def test_sys03_job_failed_run_keeps_stored_result(self):
        old = dict(elaborate("module top; endmodule\n"), **record(profile("module top; endmodule\n")))
        model = Namespace(snapshot_id="S2", profile="p", elaboration_result=None)
        baseline = Namespace(snapshot_id="S1", profile="p", elaboration_result=old)
        new = dict(elaborate("module top; missing u(); endmodule\n"), **record(profile("module top; missing u(); endmodule\n")))
        state = run_job(model, baseline, new)
        self.assertEqual((state["state"], state["errorCode"]), ("failed", "not_publishable"))
        self.assertIsNone(model.elaboration_result)
        self.assertIs(baseline.elaboration_result, old)
        self.assertFalse(model.elaboration_publication["published"])

    def test_sys03_job_interrupted_and_unsupported_runs_keep_stored_result(self):
        old = elaborate("module top; endmodule\n")
        limit = dict(old, status="limit", truncated=True)
        partial = elaborate("module top; import pk::*; endmodule\n")
        for result in (limit, partial):
            model = Namespace(snapshot_id="S2", profile="p", elaboration_result=None)
            baseline = Namespace(snapshot_id="S1", profile="p", elaboration_result=old)
            state = run_job(model, baseline, result)
            self.assertEqual(state["state"], "failed")
            self.assertIsNone(model.elaboration_result)
            self.assertIs(baseline.elaboration_result, old)

    def test_d06_job_partial_keeps_stored_result_and_names_unresolved_package(self):
        old = dict(elaborate("module top; endmodule\n"), **record(profile("module top; endmodule\n")))
        model = Namespace(snapshot_id="S2", profile="p", elaboration_result=None)
        baseline = Namespace(snapshot_id="S1", profile="p", elaboration_result=old)
        text = "module top; import pk::*; leaf u(); endmodule\nmodule leaf; endmodule\n"
        state = run_job(model, baseline, dict(elaborate(text), **record(profile(text))))
        self.assertEqual((state["state"], state["errorCode"]), ("failed", "not_publishable"))
        self.assertEqual([(s["kind"], s["name"]) for s in state["failedScopes"]], [("package", "pk")])
        self.assertIsNone(model.elaboration_result)
        self.assertIs(baseline.elaboration_result, old)

    def test_d09_job_new_source_version_is_published_and_old_result_is_stale(self):
        old_profile, new_profile = profile(WIDTH_OK), profile(WIDTH_BAD)
        old = dict(elaborate(WIDTH_OK), **record(old_profile))
        new = dict(elaborate(WIDTH_BAD), **record(new_profile))
        model = Namespace(snapshot_id="S2", profile="p", elaboration_result=None)
        baseline = Namespace(snapshot_id="S1", profile="p", elaboration_result=old)
        state = run_job(model, baseline, new)
        self.assertEqual(state["state"], "completed")
        self.assertIs(model.elaboration_result, new)
        self.assertEqual(elaboration.invalidated_by(record(old_profile), new_profile), ["sources"])

    def test_sys03_good_run_replaces_stored_result(self):
        old = elaborate("module top; endmodule\n")
        new = elaborate("module top; wire a; endmodule\n")
        current, outcome = elaboration.publish(old, new)
        self.assertIs(current, new)
        self.assertTrue(outcome["published"])

    def test_sys04_oracle_repro_and_evidence_are_stored(self):
        cases = json.loads(CASES.read_text(encoding="utf-8"))
        # The design contract is still unexecuted. The executable fixtures above
        # provide the remaining independent scenarios without rewriting it.
        self.assertIn("ELAB-D01", [c["id"] for c in cases["elaboration"]])
        self.assertEqual(cases["status"], "design-contract-not-executed")
        data = profile("module top; endmodule")
        result = elaboration.compile_profile(data)
        evidence = result["executionEvidence"]
        self.assertEqual(evidence["inputDigest"], elaboration.config_digest(data))
        self.assertEqual(evidence["outputDigest"], result["normalizedDigest"])
        self.assertEqual(evidence["status"], "elaborated")

    def test_sys04_fault_unexecuted_contract_is_not_a_pass(self):
        cases = json.loads(CASES.read_text(encoding="utf-8"))
        self.assertEqual(cases["status"], "design-contract-not-executed")


if __name__ == "__main__":
    unittest.main()
