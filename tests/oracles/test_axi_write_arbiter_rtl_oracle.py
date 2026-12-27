"""AXI write arbiter (REM-037, #205): RTL simulation trace -> independent oracle, SVA run, separate logs.

tests/axi_write_arbiter_trace_tb.sv holds no expected values. It prints the port values of every clock
edge, which this file turns into the edges of examples/axi_write_arbiter/verif/axi_write_arbiter_oracle.py
(written from specs/axi_write_arbiter.md, reads no RTL). The SVA file binds its checks to the DUT and
runs in a second simulation of the same bench.

The normal control must PASS: no oracle failure and no SVA failure. In the violation scenario the bench
sends a WLAST that disagrees with AWLEN or a BID that differs from the accepted AWID; the oracle
records these as environment violations and stops checking that transaction, as the spec leaves the
recovery open. The RTL fault controls (must be detected) and the normal control are written to
normal_control.log and fault_control.log in AWA_LOG_DIR (default: a temp directory).
Parser and log tests run without a simulator; the RTL runs need Verilator and are skipped without it.
"""
from pathlib import Path
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
RTL = ROOT / "examples/axi_write_arbiter/rtl/axi_write_arbiter.sv"
SVA = ROOT / "examples/axi_write_arbiter/verif/axi_write_arbiter_sva.sv"
B_SVA = ROOT / "tests/axi_write_arbiter_b_response_sva.sv"
TB = ROOT / "tests/axi_write_arbiter_trace_tb.sv"
TOP = "axi_write_arbiter_trace_tb"
spec = importlib.util.spec_from_file_location(
    "awa_oracle", ROOT / "examples/axi_write_arbiter/verif/axi_write_arbiter_oracle.py")
awa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(awa)

NORMAL = ("both", "stall", "early", "wlast", "bstall", "maxlen", "reset")
SCENARIOS = NORMAL + ("violation",)
SEEDS = (1, 2)
FIELDS = 40
ASSERTION = re.compile(r"Assertion failed in \S*\.(\w+):")

# RTL fault controls; each must be detected by the oracle or the SVA run.
FAULTS = {
    "round robin stuck": ("rr_ptr <= ~owner;", "rr_ptr <= 1'b0;"),
    "released on WLAST presented": ("wire w_final = w_hs && (beats == aw_len);",
                                    "wire w_final = m_wvalid && m_wlast;"),
    "W accepted before AW sent": ("wire w_open = rst_n && (state == WRITE);",
                                  "wire w_open = rst_n && (state == WRITE || state == AW_PENDING);"),
    "B to the other initiator": ("if (b_open) s_bvalid[owner] = m_bvalid;",
                                 "if (b_open) s_bvalid[~owner] = m_bvalid;"),
    "AW payload from the wrong initiator": ("aw_addr <= s_awaddr[grant];", "aw_addr <= s_awaddr[rr_ptr];"),
    "pending AW payload follows the input": ("assign m_awaddr = aw_addr;",
                                             "assign m_awaddr = s_awaddr[owner];"),
    "W ready to both initiators": ("if (w_open) s_wready[owner] = m_wready;",
                                   "if (w_open) s_wready = {2{m_wready}};"),
    "new AW during the response": (
        "grant_valid = rst_n && (state == IDLE) && (s_awvalid != 2'b00);",
        "grant_valid = rst_n && (state == IDLE || state == RESP) && (s_awvalid != 2'b00);"),
    "target AW valid during reset": ("assign m_awvalid = rst_n && (state == AW_PENDING);",
                                     "assign m_awvalid = (state == AW_PENDING);"),
    "AW size corrupted": ("assign m_awsize = aw_size;", "assign m_awsize = ~aw_size;"),
    "W strobes corrupted": ("assign m_wstrb = s_wstrb[owner];", "assign m_wstrb = ~s_wstrb[owner];"),
    "B response corrupted": ("assign s_bresp = m_bresp;", "assign s_bresp = ~m_bresp;"),
    "reset keeps the round robin pointer": ("rr_ptr <= 1'b0;", "rr_ptr <= rr_ptr;"),
    "beat counter counts two per W beat": ("else if (w_hs) beats <= beats + 8'd1;",
                                           "else if (w_hs) beats <= beats + 8'd2;"),
    "B released without the initiator's BREADY": ("assign m_bready = b_open && s_bready[owner];",
                                                  "assign m_bready = b_open;"),
}


def bits2(text):
    """'10' is printed index 1 first."""
    return [int(text[1]), int(text[0])]


def parse_trace(text):
    """Turn the bench's "TR" lines into oracle edges; other lines are ignored."""
    edges = []
    for line in text.splitlines():
        if not line.startswith("TR "):
            continue
        f = line.split()[1:]
        if len(f) != FIELDS:
            raise ValueError("malformed trace line: " + line)
        (rst_n, s_awvalid, s_awready, awid0, awid1, awaddr0, awaddr1, awlen0, awlen1, awsize0, awsize1,
         awburst0, awburst1, s_wvalid, s_wready, wdata0, wdata1, wstrb0, wstrb1, s_wlast,
         s_bvalid, s_bready, s_bid, s_bresp, m_awvalid, m_awready, m_awid, m_awaddr, m_awlen,
         m_awsize, m_awburst, m_wvalid, m_wready, m_wdata, m_wstrb, m_wlast, m_bvalid, m_bready,
         m_bid, m_bresp) = f
        h = lambda v: int(v, 16)
        aw = lambda i, a, l, s, b: dict(id=h(i), addr=h(a), len=h(l), size=h(s), burst=h(b))
        w = lambda d, s, l: dict(data=h(d), strb=h(s), last=int(l))
        awv, wv, last = bits2(s_awvalid), bits2(s_wvalid), bits2(s_wlast)
        payload = [aw(awid0, awaddr0, awlen0, awsize0, awburst0), aw(awid1, awaddr1, awlen1, awsize1, awburst1)]
        data = [w(wdata0, wstrb0, last[0]), w(wdata1, wstrb1, last[1])]
        edges.append(awa.edge(
            rst_n=int(rst_n), s_awvalid=awv, s_awready=bits2(s_awready),
            s_aw=[payload[i] if awv[i] else None for i in (0, 1)],
            m_awvalid=int(m_awvalid), m_awready=int(m_awready),
            m_aw=aw(m_awid, m_awaddr, m_awlen, m_awsize, m_awburst) if m_awvalid == "1" else None,
            s_wvalid=wv, s_wready=bits2(s_wready), s_w=[data[i] if wv[i] else None for i in (0, 1)],
            m_wvalid=int(m_wvalid), m_wready=int(m_wready),
            m_w=w(m_wdata, m_wstrb, m_wlast) if m_wvalid == "1" else None,
            m_bvalid=int(m_bvalid), m_bid=h(m_bid), m_bresp=h(m_bresp), s_bid=h(s_bid), s_bresp=h(s_bresp),
            s_bvalid=bits2(s_bvalid), s_bready=bits2(s_bready),
            m_bready=int(m_bready)))
    return edges


def judge(text):
    edges = parse_trace(text)
    oracle = awa.Oracle()
    for cycle, edge in enumerate(edges):
        oracle.step(cycle, edge)
    failures = [r for r in oracle.results if r["status"] == "fail"]
    return dict(edges=len(edges), checks=len(oracle.results),
                aw=sum(sum(a & r for a, r in zip(e["s_awvalid"], e["s_awready"])) for e in edges if e["rst_n"]),
                b=sum(sum(v & r for v, r in zip(e["s_bvalid"], e["s_bready"])) for e in edges if e["rst_n"]),
                oracle_errors=len(failures), first_oracle_error=failures[0] if failures else None,
                env_violations=len(oracle.violations), ended="END" in text)


def build(workdir, rtl_text, sva=False):
    workdir = Path(workdir)
    rtl = workdir / "axi_write_arbiter.sv"
    rtl.write_text(rtl_text, encoding="utf8")
    args = ["verilator", "--binary", "--timing", "--top-module", TOP, "--Mdir", str(workdir / "obj_dir"),
            "-o", "sim", str(rtl), str(TB)]
    if sva:
        args[1:1] = ["--assert"]
        args.extend((str(SVA), str(B_SVA)))
    done = subprocess.run(args, capture_output=True, text=True, cwd=workdir)
    if done.returncode:
        raise AssertionError("Verilator build failed:\n" + done.stdout + done.stderr)
    return workdir / "obj_dir/sim"


def control(rtl_text):
    result = dict(runs={}, oracle_errors=0, env_violations=0, sva_failures=[])
    with tempfile.TemporaryDirectory() as plain, tempfile.TemporaryDirectory() as with_sva:
        sim, sva_sim = build(plain, rtl_text), build(with_sva, rtl_text, sva=True)
        for scn in SCENARIOS:
            for seed in SEEDS:
                key = f"{scn}/{seed}"
                run = subprocess.run([str(sim), f"+SCN={scn}", f"+SEED={seed}"], capture_output=True,
                                     text=True, timeout=300)
                verdict = judge(run.stdout + run.stderr)
                sva = subprocess.run([str(sva_sim), f"+SCN={scn}", f"+SEED={seed}",
                                      "+verilator+error+limit+1000"], capture_output=True, text=True, timeout=300)
                failed = ASSERTION.findall(sva.stdout + sva.stderr)
                verdict.update(sim_returncode=run.returncode, sva_returncode=sva.returncode,
                               sva_failed=sorted(set(failed)))
                result["runs"][key] = verdict
                result["oracle_errors"] += verdict["oracle_errors"]
                result["env_violations"] += verdict["env_violations"]
                # The violation scenario breaks the environment contract the SVA ledger assumes, so its
                # SVA results are recorded but not counted.
                if scn != "violation":
                    result["sva_failures"] += [key + ": " + name for name in verdict["sva_failed"]]
                if not verdict["ended"] or run.returncode or (sva.returncode and not failed):
                    result.setdefault("errors", []).append(key)
    return result


def classify(result, kind):
    """normal: PASS only if neither the oracle nor the SVA complains. fault: DETECTED if either does."""
    flagged = result["oracle_errors"] > 0 or bool(result["sva_failures"])
    if kind == "normal":
        return "FAIL" if flagged or result.get("errors") else "PASS"
    return "DETECTED" if flagged else "MISSED"


def write_logs(log_dir, normal, faults):
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "normal_control.log").write_text(
        json.dumps(dict(kind="normal", verdict=classify(normal, "normal"), result=normal),
                   indent=2, default=str) + "\n", encoding="utf8")
    entries = {n: dict(verdict=classify(r, "fault"), result=r) for n, r in faults.items()}
    (log_dir / "fault_control.log").write_text(
        json.dumps(dict(kind="fault", entries=entries), indent=2, default=str) + "\n", encoding="utf8")
    return log_dir / "normal_control.log", log_dir / "fault_control.log"


def tr(rst_n=1, awv="00", awr="00", wv="00", wr="00", last="00", bv="00", br="00", m_awv=0, m_awr=0,
       m_aw=(0, 0, 0), m_wv=0, m_wr=0, m_w=(0, 0, 0), m_bv=0, m_br=0, m_bid=0,
       s_bid=None, m_bresp=0, s_bresp=None, s_aw0=(1, 0x100, 0)):
    """One bench line for the parser tests; initiator 0 asks with s_aw0 = (id, addr, len)."""
    i0, a0, l0 = s_aw0
    mi, ma, ml = m_aw
    md, ms, mlast = m_w
    return (f"TR {rst_n} {awv} {awr} {i0:x} 0 {a0:x} 0 {l0:x} 0 2 0 1 0 {wv} {wr} 5 0 f 0 {last} "
            f"{bv} {br} {m_bid if s_bid is None else s_bid:x} {m_bresp if s_bresp is None else s_bresp:x} "
            f"{m_awv} {m_awr} {mi:x} {ma:x} {ml:x} 2 1 {m_wv} {m_wr} {md:x} {ms:x} {mlast} "
            f"{m_bv} {m_br} {m_bid:x} {m_bresp:x}")


class TraceParserAndLogTest(unittest.TestCase):
    GOOD = [tr(rst_n=0), tr(awv="01", awr="01"),
            tr(m_awv=1, m_awr=1, m_aw=(1, 0x100, 0)),
            tr(wv="01", wr="01", last="01", m_wv=1, m_wr=1, m_w=(5, 0xf, 1)),
            tr(bv="01", br="01", m_bv=1, m_br=1, m_bid=1), "END"]

    def test_conforming_trace_passes(self):
        result = judge("\n".join(self.GOOD))
        self.assertEqual(result["oracle_errors"], 0, result)
        self.assertEqual((result["aw"], result["b"]), (1, 1))

    def test_wrong_target_payload_and_wrong_b_route_fail(self):
        bad = list(self.GOOD)
        bad[2] = tr(m_awv=1, m_awr=1, m_aw=(1, 0x104, 0))
        self.assertGreater(judge("\n".join(bad))["oracle_errors"], 0)
        bad = list(self.GOOD)
        bad[4] = tr(bv="10", br="01", m_bv=1, m_br=1, m_bid=1)
        self.assertGreater(judge("\n".join(bad))["oracle_errors"], 0)

    def test_bid_mismatch_is_an_environment_violation(self):
        bad = list(self.GOOD)
        bad[4] = tr(bv="01", br="01", m_bv=1, m_br=1, m_bid=7)
        result = judge("\n".join(bad))
        self.assertEqual((result["oracle_errors"], result["env_violations"]), (0, 1))

    def test_b_response_and_id_are_forwarded(self):
        for changed in (dict(s_bresp=1), dict(s_bid=7)):
            bad = list(self.GOOD)
            bad[4] = tr(bv="01", br="01", m_bv=1, m_br=1, m_bid=1, m_bresp=2, **changed)
            result = judge("\n".join(bad))
            self.assertEqual(result['first_oracle_error']['checkpointId'], 'b-response-payload')

    def test_malformed_line_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_trace("TR 1 00 00\n")

    def test_logs_are_separate(self):
        ok = dict(oracle_errors=0, sva_failures=[])
        with tempfile.TemporaryDirectory() as tmp:
            normal_log, fault_log = write_logs(tmp, ok, {"a": dict(ok, oracle_errors=2), "b": ok})
            self.assertNotEqual(normal_log, fault_log)
            self.assertEqual(json.loads(normal_log.read_text(encoding="utf8"))["verdict"], "PASS")
            fault = json.loads(fault_log.read_text(encoding="utf8"))
            self.assertEqual({k: v["verdict"] for k, v in fault["entries"].items()},
                             {"a": "DETECTED", "b": "MISSED"})


@unittest.skipUnless(shutil.which("verilator"), "Verilator is required for the RTL run")
class AxiWriteArbiterRtlOracleTest(unittest.TestCase):
    def test_normal_and_fault_controls_with_oracle_and_sva(self):
        log_dir = os.environ.get("AWA_LOG_DIR") or tempfile.mkdtemp(prefix="awa_logs_")
        text = RTL.read_text(encoding="utf8")
        normal = control(text)
        faults = {}
        for name, (old, new) in FAULTS.items():
            self.assertEqual(text.count(old), 1, "fixture changed; review the fault " + name)
            faults[name] = control(text.replace(old, new))
        normal_log, fault_log = write_logs(log_dir, normal, faults)
        print("logs:", normal_log, fault_log)
        self.assertEqual(classify(normal, "normal"), "PASS", json.dumps(normal, indent=1, default=str)[:4000])
        for key, run in normal["runs"].items():
            with self.subTest(key):
                self.assertTrue(run["ended"])
                # maxlen sends 256-beat bursts, so only a few transactions fit in the run.
                self.assertGreater(run["b"], 2 if key.startswith("maxlen/") else 10)
                # Environment violations appear only where the bench injects them.
                self.assertEqual(run["env_violations"] > 0, key.startswith("violation/"), run)
        for name, result in faults.items():
            with self.subTest(name):
                self.assertEqual(classify(result, "fault"), "DETECTED",
                                 json.dumps(result, indent=1, default=str)[:3000])


if __name__ == "__main__":
    unittest.main()
