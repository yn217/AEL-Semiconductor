"""NoC credit (REM-050): RTL simulation trace -> independent oracle, SVA run, separate control logs.

tests/noc_credit_trace_tb.sv holds no expected values and prints the pre-edge ports of every clock
edge. The trace is parsed here and checked by examples/noc_credit/verif/noc_credit_oracle.py, which
does not read the RTL. The SVA module is compiled and run in a second simulation of the same bench.
The normal control (must PASS) and the fault controls (must be detected) are written to different
log files: normal_control.log and fault_control.log in NOC_CREDIT_LOG_DIR (default: a temp directory).

Parser, log and classification tests run without a simulator. The RTL runs need Verilator and are
skipped without it. Run with Verilator 5.020 and 5.052 on Linux (#593); not run on Windows.
"""
from pathlib import Path
import importlib.util
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
RTL_DIR = ROOT / "examples/noc_credit/rtl"
VERIF = ROOT / "examples/noc_credit/verif"
TB = ROOT / "tests/noc_credit_trace_tb.sv"
SVA = VERIF / "noc_credit_sva.sv"
TOP = "noc_credit_trace_tb"
MODULES = ("noc_credit.sv", "noc_input_fifo.sv", "noc_vc_arbiter.sv", "noc_packet_owner.sv",
           "noc_credit_counter.sv", "noc_output_mux.sv")

spec = importlib.util.spec_from_file_location("noc_credit_oracle", VERIF / "noc_credit_oracle.py")
orc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(orc)

FAULTS = {
    "credit_not_checked": ("noc_credit.sv", "&& credit[s % 2] != '0;", ";"),
    "same_edge_return_used_for_sending": (
        "noc_credit.sv", "&& credit[s % 2] != '0;",
        "&& (credit[s % 2] != '0 || credit_return[s % 2]);"),
    "owner_follows_presentation": (
        "noc_credit.sv", ".clk, .rst_n, .accept, .accept_type",
        ".clk, .rst_n, .accept(out_valid), .accept_type"),
    "presented_choice_not_held": (
        "noc_vc_arbiter.sv", "pend_valid <= 1'b1;", "pend_valid <= 1'b0;"),
    "round_robin_not_advanced": (
        "noc_vc_arbiter.sv", "if (packet_done) rr <= done_src + 2'd1;",
        "if (packet_done) rr <= 2'd0;"),
    "send_charged_to_both_vcs": ("noc_credit.sv", ".sent(accept && out_vc == 1'(v))", ".sent(accept)"),
    "return_charged_to_other_vc": (
        "noc_credit.sv", ".returned(credit_return[v])", ".returned(credit_return[1-v])"),
    "tail_released_on_other_vc_return": (
        "noc_credit.sv", ".clk, .rst_n, .accept, .accept_type",
        ".clk, .rst_n, .accept(accept || (out_valid && out_type == 2'd2 && credit_return[out_vc ^ 1'b1])), .accept_type"),
    "return_at_full_credit_not_flagged": (
        "noc_credit_counter.sv", "assign violation = rst_n && (underflow || overflow);",
        "assign violation = rst_n && underflow;"),
    "pop_on_presentation": (
        "noc_credit.sv", "assign pop[s] = accept && cur_src == 2'(s);",
        "assign pop[s] = out_valid && cur_src == 2'(s);"),
}

RTL_DIGESTS = {
    "noc_credit.sv": "adc01b443397bcea6395dd9f1a90238d6665cbee3aec7450b2e5507b16ec41f9",
    "noc_input_fifo.sv": "d394dc4da57fac4ec689bc3e327396c93c0ca0abcde1d3e33b0f16fc8a29c417",
    "noc_vc_arbiter.sv": "4c5a5e02cebb25e3153f9cfaefeaf0d231d5f99b7a8bb30564fcd79cb2ff2cd3",
    "noc_packet_owner.sv": "6bb046f60547ba12d70bedc23913a89251ad7be4cd0756930419d1cf5654b914",
    "noc_credit_counter.sv": "f318f3e1ac8bd28dd5d7014e3c3184cc40c98120b160789de7ba32e195637944",
    "noc_output_mux.sv": "99cffb22ce3e6060b399b4695e10e5d96808a8d61177655359d01d8589878276",
}

# Intended detection rule (REQ id as reported by the oracle) per mutation, from the spec requirement
# each mutation breaks. Confirmed only by a run with Verilator.
INTENDED = {
    "credit_not_checked": {"REQ-NOC-002"},
    "same_edge_return_used_for_sending": {"REQ-NOC-002"},
    "owner_follows_presentation": {"REQ-NOC-004"},
    "presented_choice_not_held": {"REQ-NOC-003"},
    "round_robin_not_advanced": {"REQ-NOC-003"},
    "send_charged_to_both_vcs": {"REQ-NOC-002"},
    "return_charged_to_other_vc": {"REQ-NOC-002"},
    "tail_released_on_other_vc_return": {"REQ-NOC-004"},
    "return_at_full_credit_not_flagged": {"REQ-NOC-002"},
    "pop_on_presentation": {"REQ-NOC-006"},
}

FIELDS = 20


def parse_trace(text):
    """Turn "TR ..." lines of the bench into oracle records; other lines are ignored."""
    trace, done = [], None
    for line in text.splitlines():
        if line.startswith("DONE "):
            if done is not None:
                raise ValueError("duplicate DONE")
            done = dict(kv.split("=", 1) for kv in line.split()[1:])
            continue
        if not line.startswith("TR "):
            continue
        if done is not None:
            raise ValueError("trace after DONE")
        tok = line.split()[1:]
        if len(tok) != FIELDS:
            raise ValueError("malformed trace line: " + line)
        for i in (0, 1, 2, 3, 4, 5, 6, 11, 12, 13, 16, 17, 18, 19):
            if tok[i] not in ("0", "1"):
                raise ValueError("invalid bit in trace: " + line)
        if any(tok[i] not in ("0", "1", "2", "3") for i in (7, 8, 14)):
            raise ValueError("invalid flit type in trace: " + line)
        d = [int(tok[i]) for i in (1, 2, 3, 4, 5, 6, 7, 8)] + [int(tok[9], 16), int(tok[10], 16)]
        o = [int(tok[i]) for i in (11, 12, 13, 14)] + [int(tok[15], 16)]
        r = [int(tok[i]) for i in (16, 17, 18, 19)]
        trace.append(dict(
            rst_n=int(tok[0]), in_valid=d[0:2], in_ready=d[2:4], in_vc=d[4:6], in_type=d[6:8], in_data=d[8:10],
            out_valid=o[0], out_ready=o[1], out_vc=o[2], out_type=o[3], out_data=o[4],
            credit_return=r[0:2], credit_violation=r[2:4]))
    return trace, done


def format_trace(trace):
    lines = []
    for r in trace:
        lines.append("TR %d %d %d %d %d %d %d %d %d %x %x %d %d %d %d %x %d %d %d %d" % (
            r["rst_n"], *r["in_valid"], *r["in_ready"], *r["in_vc"], *r["in_type"], *r["in_data"],
            r["out_valid"], r["out_ready"], r["out_vc"], r["out_type"], r["out_data"],
            *r["credit_return"], *r["credit_violation"]))
    return "\n".join(lines) + "\n"


def judge_trace(text):
    trace, done = parse_trace(text)
    o = orc.check(trace)
    return dict(edges=len(trace), accepted=o.accepted, oracle_errors=len(o.errors),
                first_oracle_error=list(o.errors[0]) if o.errors else None,
                env_violations=len(o.env_violations), packet_env_violations=len(o.packet_env_violations),
                unknown=len(o.unknown), done=done)


def classify(result, kind):
    """Require complete execution and the intended oracle rule for fault detection."""
    done = result.get("done")
    complete = (isinstance(done, dict) and str(done.get("cycles", "")).isdigit()
                and int(done["cycles"]) > 0 and "bad_returns" in done
                and result.get("edges", 0) == int(done["cycles"]))
    valid = (complete and result.get("sim_returncode") == 0
             and result.get("sva_returncode") == 0
             and not result.get("env_violations", 0)
             and not result.get("packet_env_violations", 0)
             and not result.get("sva_env_violations", 0)
             and not result.get("unknown", 0)
             and result.get("accepted", 0) > 0)
    if not valid:
        return "INVALID"
    if kind == "normal":
        return "FAIL" if result["oracle_errors"] or result["sva_failed"] or int(done["bad_returns"]) else "PASS"
    intended = INTENDED.get(result.get("fault"), set())
    first = result.get("first_oracle_error")
    if result["oracle_errors"] and first and first[1] in intended:
        return "DETECTED"
    return "MISSED"


def write_logs(log_dir, normal, faults):
    """Normal and fault controls go to two separate files."""
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "normal_control.log").write_text(
        json.dumps(dict(kind="normal", verdict=classify(normal, "normal"), result=normal),
                   indent=2, default=str) + "\n", encoding="utf8")
    entries = {n: dict(verdict=classify(r, "fault"), result=r) for n, r in faults.items()}
    (log_dir / "fault_control.log").write_text(
        json.dumps(dict(kind="fault", entries=entries), indent=2, default=str) + "\n", encoding="utf8")
    return log_dir / "normal_control.log", log_dir / "fault_control.log"


def stand_in(fault=None, seed=1):
    trace = orc.random_trace(seed, fault=fault, ret_prob=0.15, resets=(200,))
    return format_trace(trace) + f"DONE cycles={len(trace)} bad_returns=0\n"


class TraceParserAndLogTest(unittest.TestCase):
    def test_roundtrip_of_conforming_trace_passes_oracle(self):
        result = judge_trace(stand_in())
        self.assertEqual(result["oracle_errors"], 0, result)
        self.assertGreater(result["accepted"], 20)

    def test_injected_fault_in_text_trace_is_detected(self):
        hits = sum(1 for seed in range(1, 11) if judge_trace(stand_in("no_credit_gate", seed))["oracle_errors"])
        self.assertGreater(hits, 0)

    def test_malformed_line_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_trace("TR 1 0 0\n")
        with self.assertRaises(ValueError):
            parse_trace("DONE cycles=1 bad_returns=0\nDONE cycles=1 bad_returns=0\n")
        with self.assertRaises(ValueError):
            parse_trace("DONE cycles=1 bad_returns=0\nTR " + "0 " * 20)

    def test_non_trace_lines_are_ignored_and_done_is_read(self):
        trace, done = parse_trace("noise\nTR " + "0 " * 20 + "\nDONE cycles=5 bad_returns=1\n")
        self.assertEqual(len(trace), 1)
        self.assertEqual(done["bad_returns"], "1")

    def test_classification_and_separate_logs(self):
        ok = dict(judge_trace(stand_in()), sva_failed=False, sim_returncode=0, sva_returncode=0)
        bad = dict(ok, oracle_errors=1, first_oracle_error=[2, "REQ-NOC-004", "injected"],
                   fault="owner_follows_presentation")
        self.assertEqual(classify(ok, "normal"), "PASS")
        self.assertEqual(classify(bad, "normal"), "FAIL")
        self.assertEqual(classify(bad, "fault"), "DETECTED")
        self.assertEqual(classify(dict(ok, fault="owner_follows_presentation"), "fault"), "MISSED")
        for invalid in (dict(bad, done=None), dict(bad, sim_returncode=1),
                        dict(bad, sva_returncode=1), dict(bad, unknown=1),
                        dict(bad, env_violations=1), dict(bad, edges=0)):
            self.assertEqual(classify(invalid, "fault"), "INVALID")
        self.assertEqual(classify(dict(bad, first_oracle_error=[2, "REQ-NOC-002", "other"]), "fault"), "MISSED")
        with tempfile.TemporaryDirectory() as tmp:
            normal_log, fault_log = write_logs(tmp, ok, {"owner_follows_presentation": bad, "none": ok})
            self.assertNotEqual(normal_log, fault_log)
            normal = json.loads(normal_log.read_text(encoding="utf8"))
            fault = json.loads(fault_log.read_text(encoding="utf8"))
            self.assertEqual(normal["verdict"], "PASS")
            self.assertNotIn("entries", normal)
            self.assertEqual(fault["entries"]["owner_follows_presentation"]["verdict"], "DETECTED")
            self.assertEqual(fault["entries"]["none"]["verdict"], "MISSED")


class MutationFixtureTest(unittest.TestCase):
    def test_base_rtl_digests_are_pinned(self):
        for name, digest in RTL_DIGESTS.items():
            with self.subTest(name):
                self.assertEqual(hashlib.sha256((RTL_DIR / name).read_bytes()).hexdigest(), digest)

    def test_each_mutation_has_one_fixture_and_intended_checkpoint(self):
        self.assertEqual(set(INTENDED), set(FAULTS))
        for name, (module, old, new) in FAULTS.items():
            with self.subTest(name):
                self.assertIn(module, RTL_DIGESTS)
                self.assertEqual((RTL_DIR / module).read_text(encoding="utf8").count(old), 1)
                self.assertNotEqual(old, new)
                self.assertTrue(INTENDED[name])


def run_bench(workdir, fault=None, sva=False, packet_negative=False, bad_return=False, directed_tail=False):
    workdir = Path(workdir)
    sources = []
    for name in MODULES:
        text = (RTL_DIR / name).read_text(encoding="utf8")
        if fault and fault[0] == name:
            if text.count(fault[1]) != 1:
                raise AssertionError("fixture changed; review the fault " + fault[1])
            text = text.replace(fault[1], fault[2])
        path = workdir / name
        path.write_text(text, encoding="utf8")
        sources.append(str(path))
    args = ["verilator", "--binary", "--timing", "--top-module", TOP, "--Mdir", str(workdir / "obj_dir"),
            "-o", "sim"]
    if sva:
        args += ["--assert", "+define+NOC_SVA", str(SVA)]
        if bad_return:
            args += ["+define+NOC_ALLOW_INVALID_RETURN"]
    build = subprocess.run(args + sources + [str(TB)], capture_output=True, text=True, cwd=workdir)
    if build.returncode:
        raise AssertionError("Verilator build failed:\n" + build.stdout + build.stderr)
    # Keep running after a failed assertion so that one environment assumption hit (the injected
    # bad return) does not stop the run and hide later DUT assertion failures.
    args = [str(workdir / "obj_dir/sim"), "+verilator+error+limit+1000"]
    if packet_negative:
        args.append("+PACKET_NEGATIVE=1")
    if bad_return:
        args.append("+BAD_RETURN=1")
    if directed_tail:
        args.append("+DIRECTED_TAIL=1")
    run = subprocess.run(args,
                         capture_output=True, text=True, cwd=workdir, timeout=300)
    return run.returncode, run.stdout + run.stderr


ASSUMPTION = re.compile(r"Assertion failed in \S*\.m_\w+:")


def split_sva_failures(text):
    """DUT failures and environment-assumption hits (m_* names), kept apart.

    An assumption hit records an environment violation and is not a DUT failure, as the oracle
    counts env_violations apart from oracle_errors.
    """
    lines = [line for line in text.splitlines() if "Assertion failed" in line or "%Error" in line]
    env = [line for line in lines if ASSUMPTION.search(line)]
    return [line for line in lines if line not in env], env


def control(fault=None, directed_tail=False):
    """Run the bench twice: once for the oracle on the trace, once with the SVA instantiated."""
    with tempfile.TemporaryDirectory() as plain, tempfile.TemporaryDirectory() as with_sva:
        code, text = run_bench(plain, fault, directed_tail=directed_tail)
        result = judge_trace(text)
        result["sim_returncode"] = code
        result['traceLogSha256'] = hashlib.sha256(text.encode('utf8')).hexdigest()
        sva_code, sva_text = run_bench(with_sva, fault, sva=True, directed_tail=directed_tail)
        failed, env = split_sva_failures(sva_text)
        result["sva_failed"] = bool(failed) or sva_code != 0
        result["sva_first_failure"] = failed[0] if failed else None
        result["sva_env_violations"] = len(env)
        result["sva_returncode"] = sva_code
        result['svaLogSha256'] = hashlib.sha256(sva_text.encode('utf8')).hexdigest()
        result['fault'] = fault[0] if fault else None
    return result


@unittest.skipUnless(shutil.which("verilator"), "Verilator is required for the RTL run")
class NocCreditRtlOracleTest(unittest.TestCase):
    def test_stalled_tail_with_other_vc_return(self):
        with tempfile.TemporaryDirectory() as workdir:
            code, text = run_bench(workdir, directed_tail=True)
        self.assertEqual(code, 0, text[-2000:])
        trace, done = parse_trace(text)
        self.assertEqual(done["cycles"], "20")
        self.assertTrue(any(r["rst_n"] and r["out_valid"] and not r["out_ready"]
                            and r["out_type"] == orc.TAIL and r["out_vc"] == 0
                            and r["credit_return"] == [0, 1] for r in trace))
        accepted = [(r["out_vc"], r["out_type"], r["out_data"]) for r in trace
                    if r["rst_n"] and r["out_valid"] and r["out_ready"]]
        self.assertEqual(accepted, [(1, orc.SINGLE, 10), (0, orc.HEAD, 20),
                                    (0, orc.TAIL, 21), (1, orc.SINGLE, 30)])
        self.assertEqual(orc.check(trace).errors, [])
        normal = control(directed_tail=True)
        fault = control(FAULTS["tail_released_on_other_vc_return"], directed_tail=True)
        self.assertEqual(classify(normal, "normal"), "PASS", normal)
        self.assertEqual(classify(fault, "fault"), "DETECTED", fault)
        self.assertGreater(fault["oracle_errors"], 0, fault)

    def test_credit_gate_and_vc_accounting_control(self):
        normal = control()
        fault = control(FAULTS['send_charged_to_both_vcs'])
        with tempfile.TemporaryDirectory() as directory:
            log_dir = os.environ.get('NOC_CREDIT_LOG_DIR') or directory
            normal_path, fault_path = write_logs(log_dir, normal, {'send_charged_to_both_vcs': fault})
            self.assertNotEqual(normal_path, fault_path)
            self.assertEqual(classify(normal, 'normal'), 'PASS', normal)
            self.assertEqual(classify(fault, 'fault'), 'DETECTED', fault)

    def test_invalid_return_environment_control(self):
        # This separate negative run disables only the return assumptions. DUT
        # assertions remain active and the oracle must report the violation.
        with tempfile.TemporaryDirectory() as plain, tempfile.TemporaryDirectory() as with_sva:
            code, text = run_bench(plain, bad_return=True)
            result = judge_trace(text)
            sva_code, sva_text = run_bench(with_sva, sva=True, bad_return=True)
        self.assertEqual(code, 0, text[-2000:])
        self.assertEqual(result["env_violations"], 1, result)
        self.assertEqual(result["oracle_errors"], 0, result)
        self.assertEqual(result["done"]["bad_returns"], "1")
        self.assertEqual(classify(dict(result, sva_failed=False), "normal"), "INVALID")
        failed, env = split_sva_failures(sva_text)
        self.assertEqual(sva_code, 0, sva_text[-2000:])
        self.assertEqual(failed + env, [])

    def test_orphan_packet_environment_control(self):
        with tempfile.TemporaryDirectory() as workdir:
            code, text = run_bench(workdir, packet_negative=True)
        self.assertEqual(code, 0, text[-2000:])
        trace, done = parse_trace(text)
        oracle = orc.check(trace)
        self.assertEqual([entry[2] for entry in oracle.packet_env_violations], [orc.BODY, orc.TAIL])
        self.assertEqual(oracle.errors, [])
        self.assertGreater(oracle.accepted, 0)  # valid single after reset
        self.assertEqual(classify(dict(judge_trace(text), sva_failed=False), "normal"), "INVALID")
        self.assertEqual(done["cycles"], "25")

    def test_normal_and_fault_controls_with_oracle_and_sva(self):
        log_dir = os.environ.get("NOC_CREDIT_LOG_DIR") or tempfile.mkdtemp(prefix="noc_credit_logs_")
        normal = control()
        faults = {name: control(fault) for name, fault in FAULTS.items()}
        normal_log, fault_log = write_logs(log_dir, normal, faults)
        print("logs:", normal_log, fault_log)
        self.assertEqual(classify(normal, "normal"), "PASS", normal)
        self.assertEqual(normal["sim_returncode"], 0)
        self.assertEqual(normal["done"]["bad_returns"], "0")
        self.assertEqual(normal["env_violations"], 0)
        self.assertEqual(normal["sva_env_violations"], 0, normal)
        self.assertGreater(normal["accepted"], 400)
        for name, result in faults.items():
            with self.subTest(name):
                self.assertEqual(classify(result, "fault"), "DETECTED", result)
                if result["first_oracle_error"]:
                    self.assertIn(result["first_oracle_error"][1], INTENDED[name], result)


if __name__ == "__main__":
    unittest.main()
