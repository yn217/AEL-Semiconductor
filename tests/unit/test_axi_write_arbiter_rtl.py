"""AXI write arbiter evaluation RTL (REM-037): minimal Verilator run with fault controls.

The smoke bench checks, from external handshakes only, AW arbitration and
payload hold, W routing to the owner only after AW was sent, beat counting
with WLAST stalls, B routing, round robin and reset in each transaction phase
(VP-AWA-01..09 at smoke depth). Environment violations (VP-AWA-10), the
independent gold and UI connection are not covered here.
"""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
RTL = ROOT / "examples/axi_write_arbiter/rtl/axi_write_arbiter.sv"
TB = ROOT / "examples/axi_write_arbiter/verif/axi_write_arbiter_smoke_tb.sv"
TOP = "axi_write_arbiter_smoke_tb"


def run_smoke(rtl_text, workdir, tb=TB, top=TOP):
    """Build and run the smoke bench against rtl_text; return (exit code, output)."""
    rtl = Path(workdir) / "axi_write_arbiter.sv"
    rtl.write_text(rtl_text, encoding="utf8")
    build = subprocess.run(
        ["verilator", "--binary", "--timing", "--top-module", top,
         "--Mdir", str(Path(workdir) / "obj_dir"), "-o", "sim", str(rtl), str(tb)],
        capture_output=True, text=True, cwd=workdir)
    if build.returncode:
        raise AssertionError("Verilator build failed:\n" + build.stdout + build.stderr)
    run = subprocess.run([str(Path(workdir) / "obj_dir/sim")], capture_output=True,
                         text=True, cwd=workdir, timeout=300)
    return run.returncode, run.stdout + run.stderr


@unittest.skipUnless(shutil.which("verilator"), "Verilator is required for the RTL run")
class AxiWriteArbiterSmokeTest(unittest.TestCase):
    def test_directed_stalls_and_resets(self):
        with tempfile.TemporaryDirectory() as workdir:
            code, output = run_smoke(RTL.read_text(encoding="utf8"), workdir,
                                     ROOT / "tests/axi_write_arbiter_directed_tb.sv",
                                     "axi_write_arbiter_directed_tb")
        self.assertEqual(code, 0, output)
        self.assertIn("PASS directed AXI stalls and resets", output)

    def test_rtl_lints_clean(self):
        lint = subprocess.run(["verilator", "--lint-only", "-Wall", str(RTL)],
                              capture_output=True, text=True)
        self.assertEqual(lint.returncode, 0, lint.stdout + lint.stderr)

    def test_minimum_patterns_pass(self):
        with tempfile.TemporaryDirectory() as workdir:
            code, output = run_smoke(RTL.read_text(encoding="utf8"), workdir)
        self.assertEqual(code, 0, output)
        self.assertIn("PASS", output)
        summary = re.search(r"SUMMARY (.*) errors=0", output)
        self.assertIsNotNone(summary, output)
        counts = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", summary.group(1))}
        # Every minimum pattern was exercised at least once.
        for name in ("solo_other", "both_aw", "aw_stall_other", "early_w", "w_stall_other",
                     "last_stall", "b_stall_other", "len0", "len_multi", "len_max"):
            self.assertGreater(counts[name], 0, name)
        self.assertEqual(re.search(r"resets=(\d+)/(\d+)/(\d+)", output).groups(), ("1", "1", "1"))

    def test_faults_are_detected(self):
        text = RTL.read_text(encoding="utf8")
        faults = {
            "round robin stuck": ("rr_ptr <= ~owner;", "rr_ptr <= 1'b0;",
                                  "round robin expects"),
            "released on WLAST presented": (
                "wire w_final = w_hs && (beats == aw_len);",
                "wire w_final = m_wvalid && m_wlast;",
                "target WVALID, data or WLAST changed before WREADY"),
            "W accepted before AW sent": (
                "wire w_open = rst_n && (state == WRITE);",
                "wire w_open = rst_n && (state == WRITE || state == AW_PENDING);",
                "outside its W phase"),
            "B to the other initiator": (
                "if (b_open) s_bvalid[owner] = m_bvalid;",
                "if (b_open) s_bvalid[~owner] = m_bvalid;", "BVALID to initiator"),
            "AW payload from the wrong initiator": (
                "aw_addr <= s_awaddr[grant];", "aw_addr <= s_awaddr[rr_ptr];",
                "target AW payload differs"),
        }
        for name, (old, new, message) in faults.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as workdir:
                self.assertEqual(text.count(old), 1, "fixture changed; review the fault")
                code, output = run_smoke(text.replace(old, new), workdir)
                self.assertNotEqual(code, 0, output)
                self.assertIn(message, output)


if __name__ == "__main__":
    unittest.main()
