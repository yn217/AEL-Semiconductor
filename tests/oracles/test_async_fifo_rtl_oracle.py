"""Apply the independent async FIFO oracle to traces of the real RTL (REM-036).

async_fifo_trace_tb.sv prints edge-sampled EV lines from examples/async_fifo/rtl.
The normal run and each RTL fault run are judged by tests/reference/async_fifo_oracle.py
and written to separate logs. The RTL runs need Verilator; the trace parser is
also tested without it.
"""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reference"))
import async_fifo_oracle as oracle  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RTL = ROOT / "examples/async_fifo/rtl/async_fifo.sv"
TB = Path(__file__).resolve().parents[1] / "async_fifo_trace_tb.sv"
LOG_DIR = Path(os.environ.get("SAEL_RTL_LOG_DIR", ROOT / "build/async_fifo_rtl"))

SCENARIOS = {
    "VP-AF-01 write fast, read slow": ["+WP=5", "+RP=13"],
    "VP-AF-02 read fast, write slow": ["+WP=13", "+RP=5"],
    "VP-AF-03 non-integer ratio, wrap": ["+WP=7", "+RP=11", "+WMODE=1", "+RMODE=1"],
    "VP-AF-04 read stop, full, resume": ["+WP=5", "+RP=9", "+RMODE=2"],
    "VP-AF-05 write stop, empty, resume": ["+WP=9", "+RP=5", "+WMODE=2"],
    "VP-AF-06 reset mid-fill": ["+WP=6", "+RP=17", "+RMODE=3", "+RST2=1"],
    "probe write request before w_ready": ["+WP=5", "+RP=13", "+PROBE=1"],
}

# Recorded baseline digests: a mutation is only meaningful against this RTL and bench.
RTL_SHA256 = "d53a70e848f2c964d87e10d2cc6da2e8cc766416fb8c787f4a2772b39920daa0"
TB_SHA256 = "5d9071a33e5a465ac383169533eb5e425a1cf908471d16f0f05baf3d9cca7ded"

# name -> (old text, new text, intended requirement, intended domain).
# Each old text must occur exactly once in the RTL.
FAULTS = {
    "no_full": ("assign full = (wgray == {~wq2_rgray[PTR_W-1:PTR_W-2], wq2_rgray[PTR_W-3:0]});",
                "assign full = 1'b0;", "REQ-AF-004", "w"),
    "no_empty": ("assign empty = (rgray == rq2_wgray);", "assign empty = 1'b0;", "REQ-AF-004", "r"),
    "binary_gray": ("return b ^ (b >> 1);", "return b;", "REQ-AF-002", "w"),
    "corrupt_data": ("rd_data <= mem[rbin[ADDR_W-1:0]];", "rd_data <= mem[rbin[ADDR_W-1:0]] ^ 1;",
                     "REQ-AF-005", "r"),
    "valid_stuck": ("rd_valid <= rd_accept;", "if (rd_accept) rd_valid <= 1'b1;", "REQ-AF-005", "r"),
    "reset_keeps_pointers": ("wbin <= '0;", "wbin <= wbin;", "REQ-AF-002", "w"),
    "lifo": ("if (rd_accept) rd_data <= mem[rbin[ADDR_W-1:0]];",
             "if (rd_accept) rd_data <= mem[wbin[ADDR_W-1:0] - 1'b1];", "REQ-AF-005", "r"),
    "write_ignores_ready": ("assign wr_accept = w_ready && wr_en && !full;",
                            "assign wr_accept = wr_en && !full;", "REQ-AF-001", "w"),
}

LINE = re.compile(r"^EV (\w) (.*)$")
TRACE_FIELDS = {'x': {'t', 'level'}, 'w': {'t', 'en', 'data', 'ready', 'peerReady', 'full', 'accept', 'gray'},
                'r': {'t', 'en', 'ready', 'peerReady', 'empty', 'accept', 'valid', 'rdata', 'gray'}}


def parse_trace(text):
    events = []
    for line in text.splitlines():
        line = line.strip()
        m = LINE.fullmatch(line)
        if not m:
            if re.match(r'^EV(?:\s|$)', line):
                events.append({'d': 'invalid'})
            continue
        fields = {}
        try:
            for part in m.group(2).split():
                key, value = part.split('=')
                if not key or key in fields:
                    raise ValueError('duplicate field')
                fields[key] = int(value)
            required = TRACE_FIELDS.get(m.group(1))
            if required is None or not required <= fields.keys() or fields.keys() - required - {'probe'}:
                raise ValueError('invalid event fields')
        except ValueError:
            events.append({'d': 'invalid'})
            continue
        events.append({"d": m.group(1), **fields})
    return events


def run_rtl(rtl_text, plusargs, workdir):
    work = Path(workdir)
    rtl = work / "async_fifo.sv"
    rtl.write_text(rtl_text, encoding="utf8")
    build = subprocess.run(
        # The bench's clock offsets and periods are run-time plusargs, all non-zero. Verilator 5.052
        # warns (ZERODLY) that such a delay is not known at compile time; 5.020 does not.
        ["verilator", "--binary", "--timing", "-Wno-ZERODLY", "--top-module", "async_fifo_trace_tb",
         "--Mdir", str(work / "obj_dir"), "-o", "sim", str(rtl), str(TB)],
        capture_output=True, text=True, cwd=work)
    if build.returncode:
        raise AssertionError("Verilator build failed:\n" + build.stdout + build.stderr)
    traces = {}
    for name, args in plusargs.items():
        run = subprocess.run([str(work / "obj_dir/sim"), *args], capture_output=True,
                             text=True, cwd=work, timeout=120)
        if run.returncode or "DONE" not in run.stdout:
            raise AssertionError(f"RTL trace did not complete for {name}:\n{run.stdout}\n{run.stderr}")
        traces[name] = run.stdout
    return traces


class TraceParserTest(unittest.TestCase):
    GOOD = ("EV x t=0 level=0\nEV x t=21 level=1\n"
            "EV w t=22 en=0 data=0 ready=1 peerReady=1 full=0 accept=0 gray=0\n"
            "EV r t=24 en=0 ready=1 peerReady=1 empty=1 accept=0 valid=0 rdata=0 gray=0\n"
            "EV w t=32 en=1 data=5 ready=1 peerReady=1 full=0 accept=1 gray=0\n"
            "EV r t=34 en=1 ready=1 peerReady=1 empty=1 accept=0 valid=0 rdata=0 gray=0\n")

    def test_parses_events_and_ignores_other_lines(self):
        events = parse_trace("DONE\n" + self.GOOD)
        self.assertEqual([e["d"] for e in events], ["x", "x", "w", "r", "w", "r"])
        self.assertEqual(events[4]["data"], 5)

    def test_parsed_trace_is_judged_by_oracle(self):
        self.assertEqual(oracle.evaluate(parse_trace(self.GOOD)).verdict(), "pass")

    def test_accept_while_full_is_failed(self):
        bad = self.GOOD.replace("full=0 accept=1 gray=0", "full=1 accept=1 gray=0")
        self.assertEqual(oracle.evaluate(parse_trace(bad)).verdict(), "fail")

    def test_early_write_request_is_judged_not_environment_violation(self):
        probe = "EV w t=26 en=1 data=0 ready=0 peerReady=0 full=0 accept=0 gray=0 probe=1\n"
        self.assertEqual(oracle.evaluate(parse_trace(self.GOOD.replace("EV w t=32", probe + "EV w t=32"))).findings, [])
        bad = self.GOOD.replace("EV w t=32", probe.replace("accept=0", "accept=1") + "EV w t=32")
        self.assertIn("fail", [f["status"] for f in oracle.evaluate(parse_trace(bad)).findings])

    def test_empty_trace_is_not_a_pass_for_fw_fr(self):
        o = oracle.evaluate(parse_trace(""))
        self.assertEqual((o.checked["FW"], o.checked["FR"]), (0, 0))
        self.assertEqual(o.verdict(), "unknown")

    def test_corrupt_events_missing_peer_and_final_response_are_unknown(self):
        for text in (self.GOOD + 'EV w broken\n',
                     self.GOOD + 'EV w t=40 t=41\n',
                     self.GOOD.replace('peerReady=1 ', '', 1),
                     self.GOOD.replace('t=34 en=1 ready=1 peerReady=1 empty=1 accept=0',
                                       't=34 en=1 ready=1 peerReady=1 empty=0 accept=1')):
            with self.subTest(text=text):
                self.assertEqual(oracle.evaluate(parse_trace(text)).verdict(), 'unknown')


class BaselineDigestTest(unittest.TestCase):
    def test_rtl_and_bench_match_recorded_digests(self):
        self.assertEqual(hashlib.sha256(RTL.read_bytes()).hexdigest(), RTL_SHA256)
        self.assertEqual(hashlib.sha256(TB.read_bytes()).hexdigest(), TB_SHA256)


class FaultTableTest(unittest.TestCase):
    def test_rtl_faults_match_reference_faults_and_apply_once(self):
        text = RTL.read_text(encoding="utf8")
        self.assertEqual(set(FAULTS), set(oracle.FAULTS))
        for name, (old, _new, req, domain) in FAULTS.items():
            with self.subTest(name):
                self.assertEqual(text.count(old), 1)
                self.assertEqual((req, domain), oracle.FAULTS[name])


@unittest.skipUnless(shutil.which("verilator"), "Verilator is required for the RTL run")
class RtlOracleTest(unittest.TestCase):
    def test_normal_and_fault_logs_are_separate(self):
        text = RTL.read_text(encoding="utf8")
        header = f"rtl_sha256={hashlib.sha256(RTL.read_bytes()).hexdigest()} " \
                 f"tb_sha256={hashlib.sha256(TB.read_bytes()).hexdigest()}"
        normal_log, fault_log = [header], [header]
        with tempfile.TemporaryDirectory() as workdir:
            traces = run_rtl(text, SCENARIOS, workdir)
        for name, trace in traces.items():
            o = oracle.evaluate(parse_trace(trace), name, oracle.SPEC_DIGEST)
            normal_log.append(f"{name}: verdict={o.verdict()} FW={o.checked['FW']} "
                              f"FR={o.checked['FR']} findings={[f['reason'] for f in o.findings[:2]]}\n{trace}")
            with self.subTest(name):
                self.assertEqual(o.verdict(), "pass", o.findings[:3])
                self.assertGreater(o.checked["FW"], 0)
                self.assertGreater(o.checked["FR"], 0)
        for fault, (old, new, req, domain) in FAULTS.items():
            self.assertEqual(text.count(old), 1, f"fixture changed; review {fault}")
            with tempfile.TemporaryDirectory() as workdir:
                faulty = run_rtl(text.replace(old, new), SCENARIOS, workdir)
            killed = [n for n, t in faulty.items()
                      if any(oracle.detects(f, req, domain)
                             for f in oracle.evaluate(parse_trace(t), n, oracle.SPEC_DIGEST).findings)]
            fault_log.append(f"{fault} expects {req} at {domain}: {'KILLED' if killed else 'SURVIVED'} "
                             f"by {len(killed)}")
            fault_log.extend(f"{fault} / {n}\n{t}" for n, t in faulty.items())
            with self.subTest(fault):
                self.assertTrue(killed, f"RTL fault {fault} was not detected as {req} at {domain}")
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        (LOG_DIR / "normal_control.log").write_text("\n".join(normal_log) + "\n", encoding="utf8")
        (LOG_DIR / "fault_control.log").write_text("\n".join(fault_log) + "\n", encoding="utf8")
        self.assertFalse(any("KILLED" in line for line in normal_log))
        self.assertFalse(any("verdict" in line for line in fault_log))


if __name__ == "__main__":
    unittest.main()
