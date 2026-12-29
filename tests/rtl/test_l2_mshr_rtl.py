"""L2 MSHR evaluation RTL (REM-049): minimal Verilator run with fault controls.

The RTL is split into req_ctrl, mshr_table, refill_ctrl and resp_ctrl. The
smoke bench checks, from external handshakes only, the condition table
(allocate / merge / stall), one memory command per line with held payload,
refill to response routing in waiter order with held payload, merge on the
refill edge and free/request on the same edge (OPC-AT-03), reset in each entry
state and one refill to an unknown entry (VP-MSHR-01..10 at smoke depth). The
independent gold and UI connection are not covered here.
"""
from pathlib import Path
import importlib.util
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
RTL_DIR = ROOT / "examples/l2_mshr/rtl"
TB = ROOT / "examples/l2_mshr/verif/l2_mshr_smoke_tb.sv"
TOP = "l2_mshr_smoke_tb"
MODULES = ("l2_mshr.sv", "l2_mshr_req_ctrl.sv", "l2_mshr_table.sv",
           "l2_mshr_refill_ctrl.sv", "l2_mshr_resp_ctrl.sv")


@unittest.skipUnless(importlib.util.find_spec("pyslang"), "pyslang is required for SV compilation")
class L2MshrDirectedCompileTest(unittest.TestCase):
    def test_boundary_benches_elaborate(self):
        import pyslang
        from pyslang.ast import Compilation
        from pyslang.syntax import SyntaxTree

        benches = (
            RTL_DIR.parent / "verif/l2_mshr_merge_boundaries_tb.sv",
            ROOT / "tests/l2_mshr_alloc_release_tb.sv",
            ROOT / "tests/l2_mshr_line_boundaries_tb.sv",
            ROOT / "tests/l2_mshr_free_alloc_tb.sv",
            ROOT / "tests/l2_mshr_duplicate_refill_tb.sv",
        )
        for bench in benches:
            with self.subTest(bench=bench.name):
                compilation = Compilation()
                for path in [*(RTL_DIR / name for name in MODULES), bench]:
                    compilation.addSyntaxTree(SyntaxTree.fromFile(str(path)))
                errors = [d for d in compilation.getAllDiagnostics() if d.isError()]
                self.assertFalse(errors, pyslang.DiagnosticEngine.reportAll(compilation.sourceManager, errors))


def run_smoke(workdir, fault=None, tb=TB, top=TOP):
    """Build and run the smoke bench, optionally with one (file, old, new) fault."""
    sources = []
    for name in MODULES:
        text = (RTL_DIR / name).read_text(encoding="utf8")
        if fault and fault[0] == name:
            if text.count(fault[1]) != 1:
                raise AssertionError("fixture changed; review the fault " + fault[1])
            text = text.replace(fault[1], fault[2])
        path = Path(workdir) / name
        path.write_text(text, encoding="utf8")
        sources.append(str(path))
    build = subprocess.run(
        ["verilator", "--binary", "--timing", "--top-module", top,
         "--Mdir", str(Path(workdir) / "obj_dir"), "-o", "sim", *sources, str(tb)],
        capture_output=True, text=True, cwd=workdir)
    if build.returncode:
        raise AssertionError("Verilator build failed:\n" + build.stdout + build.stderr)
    run = subprocess.run([str(Path(workdir) / "obj_dir/sim")], capture_output=True,
                         text=True, cwd=workdir, timeout=300)
    return run.returncode, run.stdout + run.stderr


FAULTS = {
    "bank taken as line match": (
        "l2_mshr_req_ctrl.sv", "line[e] == req_line", "line[e][0] == req_line[0]",
        "condition table expects"),
    "merge into RESPOND": (
        "l2_mshr_req_ctrl.sv", "st[hit_entry] == 2'd1", "st[hit_entry] != 2'd0",
        "condition table expects"),
    "allocate a second entry when waiters are full": (
        "l2_mshr_req_ctrl.sv", "wire can_alloc = !hit && free_any;",
        "wire can_alloc = free_any && !can_merge;", "condition table expects"),
    "merge lost on the refill edge": (
        "l2_mshr_table.sv", "if (merge && req_entry == E_W'(e)) begin",
        "if (merge && req_entry == E_W'(e) && !(refill && refill_entry == E_W'(e))) begin",
        "condition table expects"),
    "command sent again": (
        "l2_mshr_refill_ctrl.sv", " && !is_sent[e] && ", " && ",
        "memory command for a line that is not waiting to send"),
    "command selection not held": (
        "l2_mshr_refill_ctrl.sv", "if (!cur_valid || sent) begin", "if (1'b1) begin",
        "memory command selection or payload changed before acceptance"),
    "unknown refill not flagged": (
        "l2_mshr_refill_ctrl.sv", "assign refill_violation = refill_hs && !refill_ok;",
        "assign refill_violation = 1'b0;", "refill violation flag does not match"),
    "entry released with a waiter left": (
        "l2_mshr_resp_ctrl.sv", "wire last = C_W'(idx) + C_W'(1) == nwait[cur];",
        "wire last = 1'b1;", "response order or entry release does not match"),
    "response selection not held": (
        "l2_mshr_resp_ctrl.sv", "end else if (!cur_valid || free) begin",
        "end else if (!cur_valid || free || !resp_ready) begin",
        "response order or entry release does not match"),
    "entry state kept across reset": (
        "l2_mshr_table.sv", "      st <= '0;\n      is_sent <= '0;",
        "      is_sent <= '0;", "condition table expects"),
}


class L2MshrFaultTargetTest(unittest.TestCase):
    def test_fault_targets_match_current_rtl_once(self):
        for name, (path, old, _new, _message) in FAULTS.items():
            with self.subTest(name):
                text = (RTL_DIR / path).read_text(encoding="utf8")
                self.assertEqual(text.count(old), 1, path)


@unittest.skipUnless(shutil.which("verilator"), "Verilator is required for the RTL run")
class L2MshrSmokeTest(unittest.TestCase):
    def test_line_offset_and_bank_boundaries(self):
        with tempfile.TemporaryDirectory() as workdir:
            code, output = run_smoke(workdir, tb=ROOT / "tests/l2_mshr_line_boundaries_tb.sv",
                                     top="l2_mshr_line_boundaries_tb")
        self.assertEqual(code, 0, output)
        self.assertIn("PASS line offset and bank boundaries", output)

    def test_directed_merge_boundaries(self):
        with tempfile.TemporaryDirectory() as workdir:
            code, output = run_smoke(workdir, tb=RTL_DIR.parent / "verif/l2_mshr_merge_boundaries_tb.sv",
                                     top="l2_mshr_merge_boundaries_tb")
        self.assertEqual(code, 0, output)
        for pattern in ("02", "03", "09"):
            self.assertIn(f"CHECK VP-MSHR-{pattern} CP-01 PASS", output)

    def test_allocation_capacity_and_held_response(self):
        with tempfile.TemporaryDirectory() as workdir:
            code, output = run_smoke(workdir, tb=ROOT / "tests/l2_mshr_alloc_release_tb.sv",
                                     top="l2_mshr_alloc_release_tb")
        self.assertEqual(code, 0, output)
        for pattern in ("01", "07"):
            self.assertIn(f"CHECK VP-MSHR-{pattern} CP-01 PASS", output)

    def test_pre_edge_free_allocation_boundaries(self):
        with tempfile.TemporaryDirectory() as workdir:
            code, output = run_smoke(workdir, tb=ROOT / "tests/l2_mshr_free_alloc_tb.sv",
                                     top="l2_mshr_free_alloc_tb")
        self.assertEqual(code, 0, output)
        self.assertIn("PASS pre-edge free allocation boundaries", output)

    def test_duplicate_refill_preserves_response(self):
        with tempfile.TemporaryDirectory() as workdir:
            code, output = run_smoke(workdir, tb=ROOT / "tests/l2_mshr_duplicate_refill_tb.sv",
                                     top="l2_mshr_duplicate_refill_tb")
        self.assertEqual(code, 0, output)
        self.assertIn("PASS duplicate refill diagnosed", output)

    def test_rtl_lints_clean(self):
        lint = subprocess.run(["verilator", "--lint-only", "-Wall", "--top-module", "l2_mshr",
                               *(str(RTL_DIR / name) for name in MODULES)],
                              capture_output=True, text=True)
        self.assertEqual(lint.returncode, 0, lint.stdout + lint.stderr)

    def test_minimum_patterns_pass(self):
        with tempfile.TemporaryDirectory() as workdir:
            code, output = run_smoke(workdir)
        self.assertEqual(code, 0, output)
        self.assertIn("PASS", output)
        summary = re.search(r"SUMMARY (.*) errors=0", output)
        self.assertIsNotNone(summary, output)
        counts = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", summary.group(1))}
        for name in ("alloc", "merge", "full_stall", "merge_full", "waiter_full_stall",
                     "same_bank", "cmd_stall_req", "merge_refill", "resp_stall_refill",
                     "free_full_stall", "resp_line_stall"):
            self.assertGreater(counts[name], 0, name)
        self.assertEqual(counts["violations"], 1)
        self.assertEqual(re.search(r"resets=(\d+)/(\d+)/(\d+)", output).groups(), ("1", "1", "1"))

    def test_faults_are_detected(self):
        for name, (path, old, new, message) in FAULTS.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as workdir:
                code, output = run_smoke(workdir, (path, old, new))
                self.assertNotEqual(code, 0, output)
                first = next(line for line in output.splitlines() if line.startswith("FAIL"))
                self.assertIn(message, first)


if __name__ == "__main__":
    unittest.main()
