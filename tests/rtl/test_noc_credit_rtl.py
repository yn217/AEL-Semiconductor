"""NoC credit / packet lock evaluation RTL (REM-050): minimal Verilator run with fault controls.

The RTL is split into input_fifo, vc_arbiter, packet_owner, credit_counter
and output_mux. The smoke bench checks, from external handshakes only, credit
gating with same-edge returns, separate VC credits, output hold while stalled,
round robin, packet lock without interleave, release only on an accepted tail,
per-source order without loss or duplication, reset with a locked packet and
one return at full credit (VP-NOC-01..11 at smoke depth). The independent gold,
progress under the REQ-NOC-007 assumptions and UI connection are not covered.
"""
from pathlib import Path
import importlib.util
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
RTL_DIR = ROOT / "examples/noc_credit/rtl"
TB = ROOT / "examples/noc_credit/verif/noc_credit_smoke_tb.sv"
TOP = "noc_credit_smoke_tb"
MODULES = ("noc_credit.sv", "noc_input_fifo.sv", "noc_vc_arbiter.sv", "noc_packet_owner.sv",
           "noc_credit_counter.sv", "noc_output_mux.sv")


@unittest.skipUnless(importlib.util.find_spec("pyslang"), "pyslang is required for SV compilation")
class NocCreditCompileTest(unittest.TestCase):
    def test_packet_lock_directed_bench_compiles(self):
        import pyslang
        from pyslang.ast import Compilation
        from pyslang.syntax import SyntaxTree
        compilation = Compilation()
        for path in [*(RTL_DIR / name for name in MODULES), ROOT / "tests/noc_credit_packet_lock_tb.sv"]:
            compilation.addSyntaxTree(SyntaxTree.fromFile(str(path)))
        errors = [diagnostic for diagnostic in compilation.getAllDiagnostics() if diagnostic.isError()]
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


@unittest.skipUnless(shutil.which("verilator"), "Verilator is required for the RTL run")
class NocCreditSmokeTest(unittest.TestCase):
    def test_packet_lock_through_credit_exhaustion_and_stalled_tail(self):
        with tempfile.TemporaryDirectory() as workdir:
            code, output = run_smoke(workdir, tb=ROOT / "tests/noc_credit_packet_lock_tb.sv",
                                     top="noc_credit_packet_lock_tb")
        self.assertEqual(code, 0, output)
        self.assertIn("PASS packet lock and credit boundary", output)

    def test_counter_rejects_send_at_zero_even_with_return(self):
        with tempfile.TemporaryDirectory() as workdir:
            code, output = run_smoke(workdir, tb=ROOT / "tests/noc_credit_counter_boundary_tb.sv",
                                     top="noc_credit_counter_boundary_tb")
        self.assertEqual(code, 0, output)
        self.assertIn("PASS counter boundary", output)

    def test_reset_discards_packet_and_restores_credit(self):
        with tempfile.TemporaryDirectory() as workdir:
            code, output = run_smoke(workdir, tb=ROOT / "tests/noc_credit_reset_boundary_tb.sv",
                                     top="noc_credit_reset_boundary_tb")
        self.assertEqual(code, 0, output)
        self.assertIn("PASS reset packet discard and credit restoration", output)

    def test_rtl_lints_clean(self):
        lint = subprocess.run(["verilator", "--lint-only", "-Wall", "--top-module", "noc_credit",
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
        for name in ("completed", "full_c", "exhaust", "zero_return", "same_vc", "cross_vc",
                     "hold_contest", "owner_wait", "tail_stall", "next_after_tail",
                     "single_contest", "reset_mid"):
            self.assertGreater(counts[name], 0, name)
        self.assertEqual(counts["violations"], 1)

    def test_faults_are_detected(self):
        faults = {
            "credit not checked": (
                "noc_credit.sv", "&& credit[s % 2] != '0;", ";",
                "with no credit"),
            "same-edge return used for sending": (
                "noc_credit.sv", "&& credit[s % 2] != '0;",
                "&& (credit[s % 2] != '0 || credit_return[s % 2]);", "with no credit"),
            "owner follows presentation, not acceptance": (
                "noc_credit.sv", ".clk, .rst_n, .accept, .accept_type",
                ".clk, .rst_n, .accept(out_valid), .accept_type",
                "output valid, VC or payload changed before acceptance"),
            "presented choice not held": (
                "noc_vc_arbiter.sv", "pend_valid <= 1'b1;", "pend_valid <= 1'b0;",
                "output valid, VC or payload changed before acceptance"),
            "round robin not advanced": (
                "noc_vc_arbiter.sv", "if (packet_done) rr <= done_src + 2'd1;",
                "if (packet_done) rr <= 2'd0;", "round robin chose"),
            "send charged to both VCs": (
                "noc_credit.sv", ".sent(accept && out_vc == 1'(v))", ".sent(accept)",
                # The other VC loses a credit it never spent. Which check sees it
                # first depends on the stimulus order (Verilator 5.020 and 5.052
                # differ here): a stalled eligible packet or a wrong round-robin pick.
                ("round robin chose", "an eligible packet was not offered")),
            "return at full credit not flagged": (
                "noc_credit_counter.sv", "assign violation = rst_n && (underflow || overflow);",
                "assign violation = rst_n && underflow;",
                "credit violation flag on VC 0 does not match"),
            "pop on presentation": (
                "noc_credit.sv", "assign pop[s] = accept && cur_src == 2'(s);",
                "assign pop[s] = out_valid && cur_src == 2'(s);",
                "output valid, VC or payload changed before acceptance"),
        }
        for name, (path, old, new, message) in faults.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as workdir:
                code, output = run_smoke(workdir, (path, old, new))
                self.assertNotEqual(code, 0, output)
                first = next(line for line in output.splitlines() if line.startswith("FAIL"))
                messages = message if isinstance(message, tuple) else (message,)
                self.assertTrue(any(m in first for m in messages), first)


if __name__ == "__main__":
    unittest.main()
