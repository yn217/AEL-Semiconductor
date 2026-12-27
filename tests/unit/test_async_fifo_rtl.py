"""Async FIFO evaluation RTL (REM-036): structure check and minimal Verilator run.

The structure check covers REQ-AF-003/004 (two synchronizer stages per
direction, only the second stage used by the flags, domain reset on both
stages). The simulation covers two independent clocks, sender Gray steps,
pointer wrap, full/empty suppression, FIFO order, clock stop/restart and a
common reset with data inside (VP-AF-01 through VP-AF-06). Synchronizer fault
injection beyond the structure check (VP-AF-07) and CDC evidence (VP-AF-08)
are not covered by the smoke simulation.
"""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
RTL = ROOT / "examples/async_fifo/rtl/async_fifo.sv"
TB = ROOT / "examples/async_fifo/verif/async_fifo_smoke_tb.sv"
SVA = ROOT / "examples/async_fifo/verif/async_fifo_sva.sv"
RESET_CDC_SVA = ROOT / "tests/fixtures/async_fifo_reset_cdc_sva.sv"

# (destination clock, destination reset, source Gray pointer, stage 1, stage 2, flag)
CROSSINGS = (("wclk", "w_ready", "rgray", "wq1_rgray", "wq2_rgray", "full"),
             ("rclk", "r_ready", "wgray", "rq1_wgray", "rq2_wgray", "empty"))


def _names(node, ast):
    found = []

    def visit(obj):
        if isinstance(obj, ast.NamedValueExpression):
            found.append(obj.symbol.name)
        return ast.VisitAction.Advance

    node.visit(visit)
    return found


def synchronizer_problems(text):
    """Return the REQ-AF-003/004 structure problems found in the RTL text."""
    from pyslang import ast, syntax

    compilation = ast.Compilation()
    compilation.addSyntaxTree(syntax.SyntaxTree.fromText(text))
    errors = [str(d.code) for d in compilation.getAllDiagnostics() if d.isError()]
    if errors:
        return ["RTL does not elaborate: " + ", ".join(errors)]
    top = compilation.getRoot().topInstances[0]

    blocks, continuous, all_refs = [], {}, []

    def visit(obj):
        if isinstance(obj, ast.ProceduralBlockSymbol):
            blocks.append(obj)
        elif isinstance(obj, ast.ContinuousAssignSymbol):
            assignment = obj.assignment
            continuous[_names(assignment.left, ast)[0]] = _names(assignment.right, ast)
        elif isinstance(obj, ast.NamedValueExpression):
            all_refs.append(obj.symbol.name)
        return ast.VisitAction.Advance

    top.visit(visit)

    # Nonblocking assignments: (target, block events, right-hand names, left-hand names)
    assignments = []
    for block in blocks:
        events = str(block.body.timing.syntax) if hasattr(block.body, "timing") else ""

        def collect(obj, events=events):
            if isinstance(obj, ast.AssignmentExpression) and obj.isNonBlocking:
                left = _names(obj.left, ast)
                assignments.append((left[0], events, _names(obj.right, ast), left))
            return ast.VisitAction.Advance

        block.body.visit(collect)

    problems = []
    for clock, reset, source, stage1, stage2, flag in CROSSINGS:
        for stage, feed in ((stage1, source), (stage2, stage1)):
            writes = [a for a in assignments if a[0] == stage]
            if not writes:
                problems.append(f"{stage} is not a register")
                continue
            for _, events, right, _ in writes:
                if not re.search(rf"\bposedge\s+{clock}\b", events):
                    problems.append(f"{stage} is not clocked by {clock}")
                if not re.search(rf"\bnegedge\s+{reset}\b", events):
                    problems.append(f"{stage} is not reset by {reset}")
                if right and right != [feed]:
                    problems.append(f"{stage} is fed by {right}, expected {feed}")
            if not any(a[2] == [feed] for a in writes):
                problems.append(f"{stage} never samples {feed}")
        # Stage 1 may only feed stage 2 (no functional use of the first stage).
        reads = all_refs.count(stage1) - sum(a[3].count(stage1) for a in assignments)
        reads_in_stage2 = sum(a[2].count(stage1) for a in assignments if a[0] == stage2)
        if reads != reads_in_stage2:
            problems.append(f"{stage1} is used outside {stage2}")
        flag_inputs = continuous.get(flag, [])
        if stage2 not in flag_inputs:
            problems.append(f"{flag} does not use {stage2}")
        if source in flag_inputs or stage1 in flag_inputs:
            problems.append(f"{flag} uses the unsynchronized or first-stage pointer")
    return problems


def run_smoke(rtl_text, workdir, *, with_sva=False):
    """Build and run the smoke bench against rtl_text; return (exit code, output)."""
    rtl = Path(workdir) / "async_fifo.sv"
    rtl.write_text(rtl_text, encoding="utf8")
    options = ["--assert", str(SVA), str(RESET_CDC_SVA)] if with_sva else []
    build = subprocess.run(
        ["verilator", "--binary", "--timing", "--top-module", "async_fifo_smoke_tb",
         "--Mdir", str(Path(workdir) / "obj_dir"), "-o", "sim", str(rtl), str(TB), *options],
        capture_output=True, text=True, cwd=workdir)
    if build.returncode:
        raise AssertionError("Verilator build failed:\n" + build.stdout + build.stderr)
    run = subprocess.run([str(Path(workdir) / "obj_dir/sim")], capture_output=True,
                         text=True, cwd=workdir, timeout=120)
    return run.returncode, run.stdout + run.stderr


try:
    import pyslang  # noqa: F401
    HAVE_PYSLANG = True
except ImportError:
    HAVE_PYSLANG = False


@unittest.skipUnless(HAVE_PYSLANG, "pyslang==11.0.0 from requirements.txt is required")
class SynchronizerStructureTest(unittest.TestCase):
    def test_fixture_has_two_stages_per_direction(self):
        self.assertEqual(synchronizer_problems(RTL.read_text(encoding="utf8")), [])

    def test_structure_faults_are_detected(self):
        text = RTL.read_text(encoding="utf8")
        faults = {
            "flag uses first stage": (
                "{~wq2_rgray[PTR_W-1:PTR_W-2], wq2_rgray[PTR_W-3:0]}",
                "{~wq1_rgray[PTR_W-1:PTR_W-2], wq1_rgray[PTR_W-3:0]}"),
            "single stage": ("rq2_wgray <= rq1_wgray;", "rq2_wgray <= wgray;"),
            "raw pointer in flag": ("(rgray == rq2_wgray)", "(rgray == wgray)"),
            "stage without domain reset": (
                "always_ff @(posedge wclk or negedge w_ready) begin : p_sync_r2w",
                "always_ff @(posedge wclk) begin : p_sync_r2w"),
        }
        for name, (old, new) in faults.items():
            with self.subTest(name):
                self.assertEqual(text.count(old), 1, "fixture changed; review the fault")
                self.assertNotEqual(synchronizer_problems(text.replace(old, new)), [])


@unittest.skipUnless(shutil.which("verilator"), "Verilator is required for the RTL run")
class AsyncFifoSmokeTest(unittest.TestCase):
    def test_bound_assertions_pass(self):
        with tempfile.TemporaryDirectory() as workdir:
            code, output = run_smoke(RTL.read_text(encoding="utf8"), workdir, with_sva=True)
            self.assertEqual(code, 0, output)
            self.assertIn("PASS", output)

    def test_bound_assertion_rejects_empty_read_fault(self):
        rtl = RTL.read_text(encoding="utf8")
        old = "assign rd_accept = r_ready && rd_en && !empty;"
        self.assertEqual(rtl.count(old), 1)
        with tempfile.TemporaryDirectory() as workdir:
            code, output = run_smoke(rtl.replace(old, "assign rd_accept = r_ready && rd_en;"),
                                     workdir, with_sva=True)
            self.assertNotEqual(code, 0, output)
            self.assertIn("a_read_accept", output)

    def test_bound_assertion_rejects_ready_during_reset(self):
        rtl = RTL.read_text(encoding="utf8")
        old = "assign w_ready = wrst_sync[1];"
        self.assertEqual(rtl.count(old), 1)
        with tempfile.TemporaryDirectory() as workdir:
            code, output = run_smoke(rtl.replace(old, "assign w_ready = 1'b1;"),
                                     workdir, with_sva=True)
        self.assertNotEqual(code, 0, output)
        self.assertIn("a_write_reset", output)

    def test_two_clock_smoke_passes(self):
        with tempfile.TemporaryDirectory() as workdir:
            code, output = run_smoke(RTL.read_text(encoding="utf8"), workdir)
        self.assertEqual(code, 0, output)
        self.assertIn("PASS", output)
        summary = re.search(r"SUMMARY writes=(\d+) reads=(\d+) write_gray_steps=(\d+) errors=0",
                            output)
        self.assertIsNotNone(summary, output)
        writes, reads, steps = map(int, summary.groups())
        self.assertGreaterEqual(writes, 2 * 8 + 2, "write pointer did not wrap")
        self.assertGreaterEqual(reads, 2 * 8 + 2, "read pointer did not wrap")
        self.assertEqual(steps, writes, "each accepted write is one Gray step")

    def test_behaviour_faults_are_detected(self):
        text = RTL.read_text(encoding="utf8")
        faults = {
            "binary pointer sent across": ("return b ^ (b >> 1);", "return b;",
                                           "Gray changed by more than one bit"),
            "full never asserted": (
                "assign full = (wgray == {~wq2_rgray[PTR_W-1:PTR_W-2], wq2_rgray[PTR_W-3:0]});",
                "assign full = 1'b0;", "overflow"),
        }
        for name, (old, new, message) in faults.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as workdir:
                self.assertEqual(text.count(old), 1, "fixture changed; review the fault")
                code, output = run_smoke(text.replace(old, new), workdir)
                self.assertNotEqual(code, 0, output)
                self.assertIn(message, output)


if __name__ == "__main__":
    unittest.main()
