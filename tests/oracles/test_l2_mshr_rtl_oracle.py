"""L2 MSHR (REM-049, #211): RTL simulation trace -> independent oracle, SVA run, separate control logs.

tests/l2_mshr_trace_tb.sv holds no expected values. It prints the port values of every clock edge,
which this file turns into the events of tests/reference/l2_mshr_oracle.py (written from
specs/l2_mshr.md, reads no RTL). From ports only: a request is (id, addr) while req_valid is high, a
memory command or refill counts at its handshake, the line of a refill comes from the last command
accepted for that entry, and the line of a response comes from the tag the memory model put in the
refill data. The SVA module (examples/l2_mshr/verif/l2_mshr_sva.sv) runs in a second simulation.

The normal control (must PASS, the injected unknown refill counted as an environment violation, not
a failure) and the RTL fault controls of tests/test_l2_mshr_rtl.py (must be detected) are written to
normal_control.log and fault_control.log in L2_MSHR_LOG_DIR (default: a temp directory).
Parser and log tests run without a simulator; the RTL runs need Verilator and are skipped without it.
"""
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests/reference"))
from l2_mshr_oracle import Oracle, bank_of  # noqa: E402
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[2] / "tests"))
from rtl.test_l2_mshr_rtl import FAULTS, MODULES, RTL_DIR  # noqa: E402

TB = ROOT / "tests/l2_mshr_trace_tb.sv"
SVA = ROOT / "examples/l2_mshr/verif/l2_mshr_sva.sv"
TOP = "l2_mshr_trace_tb"
SCENARIOS = ("mix", "full", "merge", "cmdstall", "respstall", "reset", "violation")
SEEDS = (1, 2)
FIELDS = 19
ASSERTION = re.compile(r"Assertion failed in \S*\.(\w+):")

# These changes affect only temporary RTL copies. Each must reach the named
# independent checkpoint, even if an unrelated assertion also fires.
BOUNDARY_FAULTS = {
    "wrong bank": (("l2_mshr.sv", "assign mem_bank = bank[mem_entry];",
                    "assign mem_bank = ~bank[mem_entry];"), {"mem_bank"}),
    "wrong response ID": (("l2_mshr.sv", "assign resp_id = waiter[resp_entry][resp_waiter];",
                           "assign resp_id = waiter[resp_entry][resp_waiter] ^ ID_W'(1);"), {"resp_fifo"}),
    "free on refill": (("l2_mshr_table.sv", "if (free && free_entry == E_W'(e)) st[e] <= 2'd0;",
                        "if ((free && free_entry == E_W'(e)) || (refill && refill_entry == E_W'(e))) st[e] <= 2'd0;"),
                       {"req_ready", "resp_fifo"}),
    "merge requires free": (("l2_mshr_req_ctrl.sv", "wire can_merge = hit &&",
                             "wire can_merge = free_any && hit &&"), {"req_ready"}),
    "allocate when waiter full": ((FAULTS["allocate a second entry when waiters are full"][:3]), {"req_ready"}),
}


INTENDED = {
    "bank taken as line match": {"req_ready"},
    "merge into RESPOND": {"req_ready"},
    "allocate a second entry when waiters are full": {"req_ready"},
    "merge lost on the refill edge": {"resp_fifo"},
    "command sent again": {"mem_cmd_once"},
    "command selection not held": {"mem_hold"},
    "unknown refill not flagged": {"refill_violation"},
    "entry released with a waiter left": {"resp_fifo"},
    "response selection not held": {"resp_hold"},
    "entry state kept across reset": {"resp_fifo", "reset_quiet"},
}
BASELINE_SHA256 = "0dc137e55c988a1a6f12810b72e16c97f07c6815992f6bdfe354be0dab411b96"


def source_digest(fault=None):
    digest = hashlib.sha256()
    for name in MODULES:
        text = (RTL_DIR / name).read_text(encoding="utf8")
        if fault and fault[0] == name:
            text = text.replace(fault[1], fault[2])
        digest.update(name.encode() + b"\0" + text.encode("utf8") + b"\0")
    return digest.hexdigest()


def mutation_record(name, fault):
    path, old, new = fault[:3]
    text = (RTL_DIR / path).read_text(encoding="utf8")
    return dict(name=name, file=path, line=text[:text.index(old)].count("\n") + 1,
                baseline_sha256=source_digest(), mutated_sha256=source_digest(fault),
                intended_checkpoints=sorted(INTENDED[name]))


def parse_trace(text):
    """Turn the bench's "TR" lines into oracle events; other lines are ignored."""
    events, entry_line = [], {}
    for line in text.splitlines():
        if not line.startswith("TR "):
            continue
        parts = line.split()[1:]
        if len(parts) != FIELDS:
            raise ValueError("malformed trace line: " + line)
        (rst_n, req_valid, req_ready, req_id, req_addr, mem_valid, mem_ready, mem_entry, mem_line,
         refill_valid, refill_ready, refill_entry, _refill_tag, refill_violation,
         resp_valid, resp_ready, resp_id, resp_tag, mem_bank) = parts
        if rst_n == "0":
            entry_line.clear()
            events.append(dict(rst_n=0))
            continue
        ev = dict(rst_n=1, req_ready=req_ready == "1", refill_violation=refill_violation == "1",
                  req=(int(req_id), int(req_addr, 16)) if req_valid == "1" else None,
                  mem_hs=None, refill=None, resp_hs=None,
                  mem_out=(int(mem_entry), int(mem_line, 16), mem_ready == "1") if mem_valid == "1" else None,
                  resp_out=(int(resp_id), int(resp_tag, 16), resp_ready == "1") if resp_valid == "1" else None)
        if mem_valid == "1" and mem_ready == "1":
            ev["mem_hs"] = int(mem_line, 16)
            ev["mem_bank"] = int(mem_bank)
        if refill_valid == "1" and refill_ready == "1":
            # An entry with no accepted command maps to a line no request can name, so the oracle sees an
            # unknown refill; a second refill of the same entry keeps its line and is a duplicate.
            ev["refill"] = entry_line.get(int(refill_entry), -1 - int(refill_entry))
        if resp_valid == "1" and resp_ready == "1":
            ev["resp_hs"] = (int(resp_id), int(resp_tag, 16))
        if ev["mem_hs"] is not None:
            entry_line[int(mem_entry)] = ev["mem_hs"]
        events.append(ev)
    return events


CONDITIONS = ("same_bank_other_line_alloc", "other_bank_other_line_alloc", "same_line_merge",
              "multi_waiter_response", "refill_with_other_pending", "request_id_reused")


def judge(text, case_id=""):
    oracle = Oracle(case_id)
    events = parse_trace(text)
    merges = 0
    banks = {b: dict(requests=0, merges=0, commands=0, responses=0) for b in (0, 1)}
    conditions = dict.fromkeys(CONDITIONS, 0)
    accepted_ids = set()
    for cycle, ev in enumerate(events):
        if ev.get("req") and ev["req_ready"]:
            rid, line = ev["req"][0], ev["req"][1] >> 6
            bank = bank_of(line)
            banks[bank]["requests"] += 1
            if line in oracle.entries:
                merges += 1
                banks[bank]["merges"] += 1
                conditions["same_line_merge"] += 1
            else:
                others = [bank_of(entry) for entry in oracle.entries]
                conditions["same_bank_other_line_alloc"] += bank in others
                conditions["other_bank_other_line_alloc"] += (1 - bank) in others
            conditions["request_id_reused"] += rid in accepted_ids
            accepted_ids.add(rid)
        if ev.get("mem_hs") is not None:
            banks[bank_of(ev["mem_hs"])]["commands"] += 1
        if ev.get("refill") is not None and ev["refill"] in oracle.entries:
            conditions["refill_with_other_pending"] += any(
                other != ev["refill"] and entry["phase"] == "WAIT_REFILL"
                for other, entry in oracle.entries.items())
        if ev.get("resp_hs"):
            banks[bank_of(ev["resp_hs"][1])]["responses"] += 1
            entry = oracle.entries.get(ev["resp_hs"][1])
            conditions["multi_waiter_response"] += entry is not None and len(entry["waiters"]) > 1
        oracle.step(cycle, ev)
    failures = oracle.failures()
    env = [r for r in oracle.results if r["environmentViolation"]]
    return dict(edges=len(events), checks=len(oracle.results), banks=banks, conditions=conditions,
                holds=sum(r["checkpointId"] in ("mem_hold", "resp_hold", "reset_quiet") for r in oracle.results),
                requests=sum(1 for ev in events if ev.get("req") and ev["req_ready"]),
                responses=sum(1 for ev in events if ev.get("resp_hs")), merges=merges,
                stalls=sum(1 for r in oracle.results if r["checkpointId"] == "req_ready" and not r["expected"]),
                oracle_errors=len(failures), failed_checkpoints=sorted({r["checkpointId"] for r in failures}),
                first_oracle_error=failures[0] if failures else None,
                env_violations=len(env), env_unflagged=sum(r["status"] == "fail" for r in env),
                violation_kinds=sorted({r["violationKind"] for r in env}),
                ended="END" in text)


def build(workdir, fault=None, sva=False):
    workdir = Path(workdir)
    sources = []
    for name in MODULES:
        text = (RTL_DIR / name).read_text(encoding="utf8")
        if fault and fault[0] == name:
            if text.count(fault[1]) != 1:
                raise AssertionError("fixture changed; review the fault " + fault[1])
            text = text.replace(fault[1], fault[2])
        (workdir / name).write_text(text, encoding="utf8")
        sources.append(str(workdir / name))
    args = ["verilator", "--binary", "--timing", "--top-module", TOP, "--Mdir", str(workdir / "obj_dir"),
            "-o", "sim"]
    if sva:
        args += ["--assert", "+define+L2_SVA", str(SVA)]
    done = subprocess.run(args + sources + [str(TB)], capture_output=True, text=True, cwd=workdir)
    if done.returncode:
        raise AssertionError("Verilator build failed:\n" + done.stdout + done.stderr)
    return workdir / "obj_dir/sim"


def control(fault=None, scenarios=SCENARIOS, seeds=SEEDS):
    """Every scenario and seed: the oracle reads one simulation, the SVA runs in a second."""
    result = dict(runs={}, oracle_errors=0, env_violations=0, env_unflagged=0, sva_failures=[])
    with tempfile.TemporaryDirectory() as plain, tempfile.TemporaryDirectory() as with_sva:
        sim, sva_sim = build(plain, fault), build(with_sva, fault, sva=True)
        for scn in scenarios:
            for seed in seeds:
                key = f"{scn}/{seed}"
                run = subprocess.run([str(sim), f"+SCN={scn}", f"+SEED={seed}"], capture_output=True,
                                     text=True, timeout=300)
                verdict = judge(run.stdout + run.stderr, key)
                sva = subprocess.run([str(sva_sim), f"+SCN={scn}", f"+SEED={seed}",
                                      "+verilator+error+limit+1000"],
                                     capture_output=True, text=True, timeout=300)
                failed = ASSERTION.findall(sva.stdout + sva.stderr)
                verdict.update(sim_returncode=run.returncode, sva_returncode=sva.returncode,
                               sva_failed=sorted(set(failed)))
                result["runs"][key] = verdict
                result["oracle_errors"] += verdict["oracle_errors"]
                result["env_violations"] += verdict["env_violations"]
                result["env_unflagged"] += verdict["env_unflagged"]
                result["sva_failures"] += [key + ": " + name for name in verdict["sva_failed"]]
                if not verdict["ended"] or run.returncode or (sva.returncode and not failed):
                    result.setdefault("errors", []).append(key)
    return result


def classify(result, kind):
    """normal: PASS only if neither the oracle nor the SVA complains. fault: DETECTED if either does."""
    if not result.get('runs'):
        return 'INVALID'
    flagged = result["oracle_errors"] > 0 or result["env_unflagged"] > 0 or bool(result["sva_failures"])
    if kind == "normal":
        return "FAIL" if flagged or result.get("errors") else "PASS"
    if result.get("errors"):
        return "INVALID"
    return "DETECTED" if flagged else "MISSED"


def normal_split(result):
    """Conformance of the non-violation scenarios, and detection of the injected unknown refill."""
    runs = result.get("runs", {})
    conform = [r for k, r in runs.items() if not k.startswith("violation/")]
    injected = [r for k, r in runs.items() if k.startswith("violation/")]
    conforming = bool(conform) and all(not r["oracle_errors"] and not r["env_unflagged"] and not r["sva_failed"] and r["ended"]
                     and not r["sim_returncode"] and not r["sva_returncode"] for r in conform)
    detected = bool(injected) and all(r["env_violations"] > 0 and not r["env_unflagged"] for r in injected)
    return dict(conformance="PASS" if conforming else "FAIL",
                violation_detection="DETECTED" if detected else "MISSED")


def write_logs(log_dir, normal, faults):
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "normal_control.log").write_text(
        json.dumps(dict(kind="normal", verdict=classify(normal, "normal"), **normal_split(normal),
                        result=normal), indent=2, default=str) + "\n", encoding="utf8")
    entries = {n: dict(verdict=classify(r, "fault"), result=r) for n, r in faults.items()}
    (log_dir / "fault_control.log").write_text(
        json.dumps(dict(kind="fault", entries=entries), indent=2, default=str) + "\n", encoding="utf8")
    return log_dir / "normal_control.log", log_dir / "fault_control.log"


def tr(rst_n=1, req=None, ready=0, mem=None, refill=None, viol=0, resp=None, mem_ready=None, resp_ready=None):
    """One bench line for the parser tests; the output ready defaults to the valid."""
    req_valid, req_id, req_addr = (1, *req) if req else (0, 0, 0)
    mem_v, mem_e, mem_l = (1, *mem) if mem else (0, 0, 0)
    ref_v, ref_e = (1, refill) if refill is not None else (0, 0)
    resp_v, resp_id, resp_tag = (1, *resp) if resp else (0, 0, 0)
    mem_rdy = mem_v if mem_ready is None else mem_ready
    resp_rdy = resp_v if resp_ready is None else resp_ready
    return (f"TR {rst_n} {req_valid} {ready} {req_id} {req_addr:x} {mem_v} {mem_rdy} {mem_e} {mem_l:x} "
            f"{ref_v} 1 {ref_e} 0 {viol} {resp_v} {resp_rdy} {resp_id} {resp_tag:x} {mem_l % 2}")


class TraceParserAndLogTest(unittest.TestCase):
    def test_empty_execution_cannot_pass_or_detect_a_fault(self):
        empty = dict(runs={}, oracle_errors=0, env_unflagged=0, sva_failures=[])
        self.assertEqual(classify(empty, 'normal'), 'INVALID')
        self.assertEqual(classify(empty, 'fault'), 'INVALID')
        self.assertEqual(normal_split(empty), dict(conformance='FAIL', violation_detection='MISSED'))

    def test_stalled_response_must_offer_current_waiter(self):
        oracle = Oracle('offer-check')
        def edge(cycle, **values):
            event = dict(rst_n=1, req=None, req_ready=False, mem_out=None, resp_out=None)
            event.update(values)
            oracle.step(cycle, event)
        edge(0, req=(7, 0x400), req_ready=True)
        edge(1, mem_out=(0, 0x10, True), mem_hs=0x10)
        edge(2, refill=0x10)
        edge(3, resp_out=(7, 0x10, False))
        self.assertEqual(oracle.failures(), [])
        edge(4, resp_out=(8, 0x10, False))
        self.assertIn('resp_offer', [r['checkpointId'] for r in oracle.failures()])

    def test_conforming_trace_passes(self):
        text = "\n".join([tr(req=(3, 0x100 << 6), ready=1), tr(mem=(2, 0x100)), tr(refill=2),
                          tr(resp=(3, 0x100)), "END"])
        result = judge(text)
        self.assertEqual(result["oracle_errors"], 0, result)
        self.assertEqual((result["requests"], result["responses"], result["env_violations"]), (1, 1, 0))

    def test_refill_without_command_is_an_environment_violation(self):
        flagged = judge("\n".join([tr(refill=1, viol=1), "END"]))
        self.assertEqual((flagged["env_violations"], flagged["env_unflagged"]), (1, 0))
        self.assertEqual(classify(dict(flagged, sva_failures=[]), "normal"), "PASS")
        silent = judge("\n".join([tr(refill=1, viol=0), "END"]))
        self.assertEqual(silent["env_unflagged"], 1)
        self.assertEqual(classify(dict(silent, sva_failures=[]), "fault"), "DETECTED")

    def test_flagged_second_refill_is_a_duplicate_and_keeps_the_response(self):
        text = "\n".join([tr(req=(3, 0x100 << 6), ready=1), tr(mem=(2, 0x100)), tr(refill=2),
                          tr(refill=2, viol=1), tr(resp=(3, 0x100)), "END"])
        result = judge(text)
        self.assertEqual((result["env_violations"], result["env_unflagged"], result["oracle_errors"]), (1, 0, 0))
        self.assertEqual(result["violation_kinds"], ["duplicate_refill"])

    def test_unflagged_second_refill_is_an_unflagged_violation(self):
        text = "\n".join([tr(req=(3, 0x100 << 6), ready=1), tr(mem=(2, 0x100)), tr(refill=2),
                          tr(refill=2, viol=0), "END"])
        self.assertEqual(judge(text)["env_unflagged"], 1)

    def test_request_and_response_conditions_are_counted(self):
        text = "\n".join([tr(req=(3, 0x100 << 6), ready=1), tr(req=(4, 0x101 << 6), ready=1),
                          tr(req=(5, 0x102 << 6), ready=1), tr(req=(7, 0x100 << 6), ready=1),
                          tr(mem=(2, 0x100)), tr(mem=(4, 0x101)), tr(mem=(6, 0x102)),
                          tr(refill=2), tr(refill=4), tr(refill=6), tr(resp=(3, 0x100)), tr(resp=(7, 0x100)),
                          tr(resp=(4, 0x101)), tr(resp=(5, 0x102)), "END"])
        result = judge(text, "conditions")
        self.assertEqual(result["oracle_errors"], 0, result)
        self.assertEqual(result["conditions"], {
            "same_bank_other_line_alloc": 1, "other_bank_other_line_alloc": 2, "same_line_merge": 1,
            "multi_waiter_response": 2, "refill_with_other_pending": 2, "request_id_reused": 0})

    def test_normal_log_splits_conformance_from_violation_detection(self):
        clean = dict(oracle_errors=0, env_violations=0, env_unflagged=0, sva_failed=[], ended=True,
                     sim_returncode=0, sva_returncode=0)
        injected = dict(clean, env_violations=1)
        detected = normal_split(dict(runs={"mix/1": clean, "violation/1": injected}))
        self.assertEqual(detected, dict(conformance="PASS", violation_detection="DETECTED"))
        missed = normal_split(dict(runs={"mix/1": clean, "violation/1": clean}))
        self.assertEqual(missed, dict(conformance="PASS", violation_detection="MISSED"))
        broken = normal_split(dict(runs={"mix/1": dict(clean, oracle_errors=1), "violation/1": injected}))
        self.assertEqual(broken["conformance"], "FAIL")

    def test_wrong_response_id_and_wrong_ready_fail(self):
        text = "\n".join([tr(req=(3, 0x100 << 6), ready=1), tr(mem=(2, 0x100)), tr(refill=2),
                          tr(resp=(4, 0x100)), "END"])
        self.assertEqual(judge(text)["oracle_errors"], 1)
        full = [tr(req=(i, (0x100 + i) << 6), ready=1) for i in range(4)]
        self.assertEqual(judge("\n".join(full + [tr(req=(9, 0x200 << 6), ready=1), "END"]))["oracle_errors"], 1)

    def test_malformed_line_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_trace("TR 1 0 0\n")

    def test_held_command_and_response_are_kept_until_accepted(self):
        text = "\n".join([tr(req=(3, 0x100 << 6), ready=1), tr(mem=(2, 0x100), mem_ready=0),
                          tr(mem=(2, 0x100), mem_ready=1), tr(refill=2), tr(resp=(3, 0x100), resp_ready=0),
                          tr(resp=(3, 0x100), resp_ready=1), "END"])
        result = judge(text)
        self.assertEqual((result["oracle_errors"], result["holds"]), (0, 2), result)

    def test_changed_held_command_and_response_fail(self):
        command = "\n".join([tr(req=(3, 0x100 << 6), ready=1), tr(mem=(2, 0x100), mem_ready=0),
                             tr(mem=(5, 0x100), mem_ready=1), "END"])
        self.assertEqual(judge(command)["failed_checkpoints"], ["mem_hold"])
        response = "\n".join([tr(req=(3, 0x100 << 6), ready=1), tr(mem=(2, 0x100)), tr(refill=2),
                              tr(resp=(3, 0x100), resp_ready=0), tr(resp=(4, 0x100), resp_ready=1), "END"])
        self.assertIn("resp_hold", judge(response)["failed_checkpoints"])

    def test_outputs_after_reset_must_be_quiet(self):
        quiet = judge("\n".join([tr(rst_n=0), tr(), "END"]))
        self.assertEqual((quiet["oracle_errors"], quiet["holds"]), (0, 1))
        valid = judge("\n".join([tr(rst_n=0), tr(mem=(0, 0x100), mem_ready=0), "END"]))
        self.assertEqual(valid["failed_checkpoints"], ["reset_quiet"])

    def test_logs_are_separate(self):
        ok = dict(oracle_errors=0, env_unflagged=0, sva_failures=[], env_violations=2)
        bad = dict(ok, oracle_errors=3)
        with tempfile.TemporaryDirectory() as tmp:
            normal_log, fault_log = write_logs(tmp, ok, {"a": bad, "b": ok})
            self.assertNotEqual(normal_log, fault_log)
            normal = json.loads(normal_log.read_text(encoding="utf8"))
            fault = json.loads(fault_log.read_text(encoding="utf8"))
            self.assertEqual(normal["verdict"], "PASS")
            self.assertNotIn("entries", normal)
            self.assertEqual({k: v["verdict"] for k, v in fault["entries"].items()},
                             {"a": "DETECTED", "b": "MISSED"})

    def test_unobserved_checkpoint_is_unknown_not_failure(self):
        oracle = Oracle("case")
        oracle.step(0, dict(rst_n=1, req=(3, 0x100 << 6), req_ready=True, mem_hs=None, refill=None,
                            resp_hs=None, mem_out=(2, 0x100, False), resp_out=None))
        oracle.step(1, dict(rst_n=1, req=None, req_ready=False, mem_hs=None, refill=None, resp_hs=None))
        unknown = [r for r in oracle.results if r["status"] == "unknown"]
        self.assertEqual([(r["checkpointId"], r["caseId"], r["eventRef"]) for r in unknown],
                         [("mem_hold", "case", "trace:1")])
        self.assertEqual(oracle.failures(), [])

    def test_bank_counts_separate_each_bank(self):
        text = "\n".join([tr(req=(3, 0x100 << 6), ready=1), tr(req=(4, 0x101 << 6), ready=1),
                          tr(req=(5, 0x100 << 6), ready=1), tr(mem=(2, 0x100)), tr(mem=(3, 0x101)),
                          tr(refill=2), tr(refill=3), tr(resp=(3, 0x100)), tr(resp=(5, 0x100)),
                          tr(resp=(4, 0x101)), "END"])
        result = judge(text, "banks")
        self.assertEqual(result["banks"], {0: dict(requests=2, merges=1, commands=1, responses=2),
                                           1: dict(requests=1, merges=0, commands=1, responses=1)})
        self.assertEqual(result["oracle_errors"], 0, result)

    def test_baseline_rtl_and_mutations_are_pinned(self):
        self.assertEqual(source_digest(), BASELINE_SHA256)
        for name, (path, old, new, _message) in FAULTS.items():
            with self.subTest(name):
                record = mutation_record(name, (path, old, new))
                self.assertGreater(record["line"], 0)
                self.assertNotEqual(record["mutated_sha256"], record["baseline_sha256"])
                self.assertTrue(record["intended_checkpoints"])


@unittest.skipUnless(shutil.which("verilator"), "Verilator is required for the RTL run")
class L2MshrRtlOracleTest(unittest.TestCase):
    def test_boundary_controls_reach_independent_checkpoints(self):
        log_dir = os.environ.get("L2_MSHR_LOG_DIR") or tempfile.mkdtemp(prefix="l2_mshr_boundary_")
        def run(fault=None):
            return control(fault, scenarios=("full", "merge", "respstall"), seeds=(1,))
        normal = run()
        faults = {name: run(fault) for name, (fault, _) in BOUNDARY_FAULTS.items()}
        normal_log, fault_log = write_logs(log_dir, normal, faults)
        print("logs:", normal_log, fault_log)
        self.assertEqual(classify(normal, "normal"), "PASS")
        self.assertTrue(any(r["merges"] for r in normal["runs"].values()))
        self.assertTrue(any(r["stalls"] for r in normal["runs"].values()))
        for name, (_, expected) in BOUNDARY_FAULTS.items():
            with self.subTest(name):
                result = faults[name]
                self.assertEqual(classify(result, "fault"), "DETECTED", result.get("errors"))
                checkpoints = {cp for run in result["runs"].values() for cp in run["failed_checkpoints"]}
                self.assertTrue(checkpoints & expected, (name, checkpoints))

    def test_normal_and_fault_controls_with_oracle_and_sva(self):
        log_dir = os.environ.get("L2_MSHR_LOG_DIR") or tempfile.mkdtemp(prefix="l2_mshr_logs_")
        normal = control()
        faults = {name: control((path, old, new)) for name, (path, old, new, _msg) in FAULTS.items()}
        for name, (path, old, new, _msg) in FAULTS.items():
            faults[name]["mutation"] = mutation_record(name, (path, old, new))
        normal_log, fault_log = write_logs(log_dir, normal, faults)
        print("logs:", normal_log, fault_log)
        self.assertEqual(classify(normal, "normal"), "PASS", json.dumps(normal, indent=1, default=str)[:4000])
        # Only the violation scenario injects an unknown refill, once per seed.
        self.assertEqual(normal["env_violations"], len(SEEDS))
        for key, run in normal["runs"].items():
            with self.subTest(key):
                self.assertTrue(run["ended"])
                self.assertGreater(run["requests"], 20)
                self.assertGreater(run["responses"], 20)
        for scn in ("full", "merge"):
            with self.subTest(scn):   # stall on full table / waiter exhaustion, and merges, are reached
                self.assertGreater(sum(normal["runs"][f"{scn}/{s}"]["stalls"] for s in SEEDS), 0)
                self.assertGreater(sum(normal["runs"][f"{scn}/{s}"]["merges"] for s in SEEDS), 0)
        for name, result in faults.items():
            with self.subTest(name):
                self.assertEqual(classify(result, "fault"), "DETECTED",
                                 json.dumps(result, indent=1, default=str)[:3000])
                checkpoints = {cp for run in result["runs"].values() for cp in run["failed_checkpoints"]}
                self.assertTrue(checkpoints & INTENDED[name], checkpoints)


if __name__ == "__main__":
    unittest.main()
