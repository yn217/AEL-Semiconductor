"""Independent port-level oracle for the L2 MSHR fixture (L35, REM-049).

The oracle reads only the port trace printed by
examples/l2_mshr/verif/l2_mshr_trace_tb.sv and the spec
(examples/l2_mshr/specs/l2_mshr.md). It does not read RTL internals (entry
state, CAM match, priority encoders, waiter registers). Its ledger is keyed by
line address, as spec section 5 asks: a line -> waiter FIFO map, the
command-sent flag, the entry tag first seen on the memory command port (tags
are part of the interface), the refill data and a response ledger.

Request decisions use the pre state of the edge and the section 4 condition
table: merge into a WAIT_REFILL line with a free waiter slot, otherwise stall
when the line is present; allocate only with a pre-FREE entry. Which entry is
chosen (the "lowest FREE" evaluation choice) and which RESPOND line answers
first are left to the RTL; the oracle only requires consistency with what the
ports show.

Usage:
  python tests/l2_mshr_oracle.py --out DIR            # normal control + faults
  python tests/l2_mshr_oracle.py --out DIR --normal-only
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RTL_DIR = ROOT / "examples/l2_mshr/rtl"
RTL_FILES = ("l2_mshr_req_ctrl.sv", "l2_mshr_table.sv", "l2_mshr_refill_ctrl.sv",
             "l2_mshr_resp_ctrl.sv", "l2_mshr.sv")
TB = ROOT / "examples/l2_mshr/verif/l2_mshr_trace_tb.sv"
SVA = ROOT / "examples/l2_mshr/verif/l2_mshr_port_sva.sv"
SPEC = ROOT / "examples/l2_mshr/specs/l2_mshr.md"
ORACLE_VERSION = "l2-mshr-port-oracle/1"
N, WAITERS, OFFSET_W = 4, 2, 6
SCENARIOS = {
    "mix": ["REQ-MSHR-002", "REQ-MSHR-003", "REQ-MSHR-005"],
    "full": ["REQ-MSHR-001", "REQ-MSHR-002", "REQ-MSHR-006"],      # VP-MSHR-01/04/08
    "merge": ["REQ-MSHR-003", "REQ-MSHR-006"],                     # VP-MSHR-02/03/06/09
    "cmdstall": ["REQ-MSHR-004"],                                  # VP-MSHR-05
    "respstall": ["REQ-MSHR-005"],                                 # VP-MSHR-07
    "reset": ["REQ-MSHR-007"],                                     # VP-MSHR-10
    "violation": ["REQ-MSHR-004"],                                 # unknown refill
}
CHECKPOINT_REFS = {
    "condition_table": ["REQ-MSHR-002", "REQ-MSHR-003", "REQ-MSHR-006"],
    "unique_line": ["REQ-MSHR-001"],
    "cmd_target": ["REQ-MSHR-004"],
    "cmd_hold": ["REQ-MSHR-004"],
    "cmd_bank": ["REQ-MSHR-001"],
    "refill_flag": ["REQ-MSHR-004"],
    "resp_target": ["REQ-MSHR-005"],
    "resp_hold": ["REQ-MSHR-005"],
    "reset_quiet": ["REQ-MSHR-007"],
    "drained": ["REQ-MSHR-004", "REQ-MSHR-005"],
}
FIELDS = ("cycle rst req_valid req_ready req_id req_addr mem_valid mem_ready mem_entry mem_line mem_bank "
          "refill_valid refill_ready refill_entry refill_data refill_violation "
          "resp_valid resp_ready resp_id resp_data").split()

# RTL mutants: (file, old text, new text, checkpoints expected to detect it).
FAULTS = {
    "bank taken as line match": (
        "l2_mshr_req_ctrl.sv", "line[e] == req_line", "line[e][0] == req_line[0]", {"condition_table"}),
    "merge into RESPOND": (
        "l2_mshr_req_ctrl.sv", "st[hit_entry] == 2'd1", "st[hit_entry] != 2'd0", {"condition_table"}),
    "allocate a second entry when waiters are full": (
        "l2_mshr_req_ctrl.sv", "wire can_alloc = !hit && free_any;",
        "wire can_alloc = free_any && !can_merge;", {"condition_table", "unique_line"}),
    "merge lost on the refill edge": (
        "l2_mshr_table.sv", "if (merge && req_entry == E_W'(e)) begin",
        "if (merge && req_entry == E_W'(e) && !(refill && refill_entry == E_W'(e))) begin",
        {"resp_target", "drained"}),
    "entry freed one waiter early": (
        "l2_mshr_resp_ctrl.sv", "wire last = C_W'(idx) + C_W'(1) == nwait[cur];",
        "wire last = C_W'(idx) + C_W'(1) >= nwait[cur] - C_W'(1);", {"resp_target", "drained"}),
    "command sent again": (
        "l2_mshr_refill_ctrl.sv", " && !is_sent[e] && ", " && ", {"cmd_target"}),
    "command selection not held": (
        "l2_mshr_refill_ctrl.sv", "if (!cur_valid || sent) begin", "if (1'b1) begin", {"cmd_hold"}),
    "response selection not held": (
        "l2_mshr_resp_ctrl.sv", "end else if (!cur_valid || free) begin",
        "end else if (!cur_valid || free || !resp_ready) begin", {"resp_hold"}),
    "unknown refill not flagged": (
        "l2_mshr_refill_ctrl.sv", "assign refill_violation = refill_hs && !refill_ok;",
        "assign refill_violation = 1'b0;", {"refill_flag"}),
    "reset keeps entries": (
        "l2_mshr_table.sv", "      st <= '0;\n", "", {"resp_target", "condition_table", "cmd_target"}),
}


def parse(text):
    rows = []
    for number, line in enumerate(text.splitlines(), 1):
        parts = line.split()
        if not parts or parts[0] != "E":
            continue
        row = dict(zip(FIELDS, parts[1:]))
        row["line"] = number
        for key in ("cycle", "rst", "req_valid", "req_ready", "mem_valid", "mem_ready", "mem_entry",
                    "mem_bank", "refill_valid", "refill_ready", "refill_entry", "refill_violation",
                    "resp_valid", "resp_ready"):
            row[key] = int(row[key])
        row["req_line"] = int(row["req_addr"], 16) >> OFFSET_W
        row["mem_line"] = int(row["mem_line"], 16)
        rows.append(row)
    return rows


def judge(case_id, rows):
    failures = []
    counts = {name: 0 for name in CHECKPOINT_REFS}
    facts = dict(allocs=0, merges=0, full_stalls=0, waiter_full_stalls_with_free=0, respond_line_stalls=0,
                 same_bank_lines=0, cmd_stall_with_request=0, merge_on_refill_edge=0,
                 resp_stall_with_refill=0, free_and_request_same_edge=0, unknown_refills=0,
                 responses=0, resets_with_lines=0, resets=0)

    def check(checkpoint, ok, row, expected, actual):
        counts[checkpoint] += 1
        if not ok:
            failures.append(dict(caseId=case_id, checkpointId=checkpoint,
                                 requirementRefs=CHECKPOINT_REFS[checkpoint], expected=expected,
                                 actual=actual, status="fail",
                                 eventRef="trace line %d cycle %d" % (row["line"], row["cycle"])))

    lines = {}          # line -> dict(state, waiters, sent, tag, data)
    tags = {}           # entry tag -> line, from accepted commands
    last_cmd = last_resp = None
    for row in rows:
        if not row["rst"]:
            check("reset_quiet", not (row["req_ready"] or row["mem_valid"] or row["resp_valid"]), row,
                  [0, 0, 0], [row["req_ready"], row["mem_valid"], row["resp_valid"]])
            if last_cmd is not False:
                facts["resets"] += 1
                if lines:
                    facts["resets_with_lines"] += 1
            lines, tags, last_cmd, last_resp = {}, {}, False, None
            continue
        if last_cmd is False:
            last_cmd = None
        # --- request decision from the pre state (section 4) ---
        if row["req_valid"]:
            ln = row["req_line"]
            entry = lines.get(ln)
            if entry is None:
                expected = int(len(lines) < N)
                if not expected:
                    facts["full_stalls"] += 1
            elif entry["state"] == "wait":
                expected = int(len(entry["waiters"]) < WAITERS)
                if not expected and len(lines) < N:
                    facts["waiter_full_stalls_with_free"] += 1
            else:
                expected = 0
                facts["respond_line_stalls"] += 1
            check("condition_table", row["req_ready"] == expected, row, expected, row["req_ready"])
        # --- memory command ---
        if row["mem_valid"]:
            ln, tag = row["mem_line"], row["mem_entry"]
            entry = lines.get(ln)
            ok = entry is not None and entry["state"] == "wait" and not entry["sent"]
            check("cmd_target", ok, row, "unsent WAIT_REFILL line", hex(ln))
            check("cmd_bank", row["mem_bank"] == ln & 1, row, ln & 1, row["mem_bank"])
            if ok:
                other = [l for l, e in lines.items() if e["tag"] == tag and l != ln]
                check("unique_line", entry["tag"] in (None, tag) and not other, row,
                      entry["tag"], tag)
            if last_cmd is not None:
                check("cmd_hold", (tag, ln) == last_cmd, row, last_cmd, (tag, ln))
            if not row["mem_ready"] and row["req_valid"]:
                facts["cmd_stall_with_request"] += 1
        elif last_cmd is not None:
            check("cmd_hold", False, row, last_cmd, "withdrawn")
        # --- refill (the RTL is always ready out of reset) ---
        refill_line = None
        if row["refill_valid"] and row["refill_ready"]:
            ln = tags.get(row["refill_entry"])
            known = ln is not None and lines[ln]["state"] == "wait" and lines[ln]["sent"]
            check("refill_flag", row["refill_violation"] == int(not known), row,
                  int(not known), row["refill_violation"])
            if known:
                refill_line = ln
            else:
                facts["unknown_refills"] += 1
        else:
            check("refill_flag", row["refill_violation"] == 0, row, 0, row["refill_violation"])
        # --- response ---
        freed = None
        if row["resp_valid"]:
            owner = [l for l, e in lines.items() if e["state"] == "resp" and e["waiters"]
                     and e["waiters"][0] == row["resp_id"]]
            ok = bool(owner) and lines[owner[0]]["data"] == row["resp_data"]
            check("resp_target", ok, row, "head waiter of a RESPOND line with its refill data", row["resp_id"])
            if last_resp is not None:
                check("resp_hold", (row["resp_id"], row["resp_data"]) == last_resp, row, last_resp[0],
                      row["resp_id"])
            if not row["resp_ready"] and row["refill_valid"]:
                facts["resp_stall_with_refill"] += 1
            if ok and row["resp_ready"]:
                facts["responses"] += 1
                entry = lines[owner[0]]
                entry["waiters"].pop(0)
                if not entry["waiters"]:
                    freed = owner[0]
        elif last_resp is not None:
            check("resp_hold", False, row, last_resp[0], "withdrawn")
        # --- post-edge ledger update ---
        last_cmd = (row["mem_entry"], row["mem_line"]) if row["mem_valid"] and not row["mem_ready"] else None
        last_resp = ((row["resp_id"], row["resp_data"])
                     if row["resp_valid"] and not row["resp_ready"] else None)
        if row["req_valid"] and row["req_ready"]:
            ln = row["req_line"]
            if ln in lines:
                lines[ln]["waiters"].append(row["req_id"])
                facts["merges"] += 1
                if refill_line == ln:
                    facts["merge_on_refill_edge"] += 1
            else:
                if any((l & 1) == (ln & 1) for l in lines):
                    facts["same_bank_lines"] += 1
                lines[ln] = dict(state="wait", waiters=[row["req_id"]], sent=False, tag=None, data=None)
                facts["allocs"] += 1
        if row["mem_valid"] and row["mem_ready"] and row["mem_line"] in lines:
            entry = lines[row["mem_line"]]
            entry["sent"], entry["tag"] = True, row["mem_entry"]
            tags[row["mem_entry"]] = row["mem_line"]
        if refill_line is not None:
            lines[refill_line]["state"] = "resp"
            lines[refill_line]["data"] = row["refill_data"]
        if freed is not None:
            if row["req_valid"] and not row["req_ready"] and row["req_line"] not in lines:
                facts["free_and_request_same_edge"] += 1
            tag = lines[freed]["tag"]
            del lines[freed]
            if tags.get(tag) == freed:
                del tags[tag]
    if rows:
        check("drained", not lines, rows[-1], "no open line", sorted(hex(l) for l in lines))
    facts["checkpoints"] = counts
    return failures, facts


def rtl_texts():
    return {name: (RTL_DIR / name).read_text(encoding="utf8") for name in RTL_FILES}


def build(texts, workdir):
    paths = []
    for name in RTL_FILES:
        path = Path(workdir) / name
        path.write_text(texts[name], encoding="utf8")
        paths.append(str(path))
    proc = subprocess.run(
        ["verilator", "--binary", "--timing", "--assert", "--top-module", "l2_mshr_trace_tb",
         "--Mdir", str(Path(workdir) / "obj"), "-o", "sim", *paths, str(SVA), str(TB)],
        capture_output=True, text=True, cwd=workdir)
    return proc.returncode == 0, proc.stdout + proc.stderr


def run_case(workdir, scenario, seed):
    proc = subprocess.run([str(Path(workdir) / "obj/sim"), "+SCN=" + scenario, "+SEED=%d" % seed],
                          capture_output=True, text=True, cwd=workdir, timeout=120)
    if proc.returncode or "END" not in proc.stdout:
        raise RuntimeError("simulation failed for %s:\n%s%s" % (scenario, proc.stdout[-2000:], proc.stderr))
    return proc.stdout


def run_variant(texts, seeds=(1, 7)):
    with tempfile.TemporaryDirectory(prefix="sael-mshr-oracle-") as workdir:
        ok, log = build(texts, workdir)
        if not ok:
            return None, log
        records = []
        for scenario in SCENARIOS:
            for seed in seeds:
                trace = run_case(workdir, scenario, seed)
                case_id = "%s-s%d" % (scenario, seed)
                failures, facts = judge(case_id, parse(trace))
                sva = sorted({l.split()[1] for l in trace.splitlines() if l.startswith("SVA_FAIL")})
                records.append(dict(caseId=case_id, scenario=scenario, seed=seed,
                                    requirementRefs=SCENARIOS[scenario],
                                    traceDigest=hashlib.sha256(trace.encode()).hexdigest(),
                                    status="fail" if failures or sva else "pass",
                                    failures=failures[:50], failureCount=len(failures),
                                    svaFailures=sva, facts=facts))
        return records, log


def digest(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def header(kind, texts):
    return dict(record="run", kind=kind, oracleVersion=ORACLE_VERSION,
                rtlDigests={k: digest(v) for k, v in texts.items()},
                benchDigest=digest(TB.read_text(encoding="utf8")),
                svaDigest=digest(SVA.read_text(encoding="utf8")),
                specDigest=digest(SPEC.read_text(encoding="utf8")))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True)
    parser.add_argument("--normal-only", action="store_true")
    args = parser.parse_args(argv)
    if not shutil.which("verilator"):
        print("Verilator is required", file=sys.stderr)
        return 2
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    texts = rtl_texts()
    records, log = run_variant(texts)
    if records is None:
        print(log, file=sys.stderr)
        return 2
    with (out / "normal.jsonl").open("w", encoding="utf8") as stream:
        stream.write(json.dumps(header("normal_control", texts)) + "\n")
        for record in records:
            stream.write(json.dumps(record) + "\n")
    normal_ok = all(r["status"] == "pass" for r in records)
    print("normal control: %s (%d cases)" % ("PASS" if normal_ok else "FAIL", len(records)))
    if not normal_ok or args.normal_only:
        return 0 if normal_ok else 1
    summary = []
    with (out / "faults.jsonl").open("w", encoding="utf8") as stream:
        for name, (path, old, new, intended) in FAULTS.items():
            if texts[path].count(old) != 1:
                raise SystemExit("fixture changed; review fault %r" % name)
            mutant = dict(texts, **{path: texts[path].replace(old, new)})
            fault_records, log = run_variant(mutant)
            if fault_records is None:
                entry = dict(record="fault", fault=name, status="build_error", killed=False)
            else:
                hit = sorted({f["checkpointId"] for r in fault_records for f in r["failures"]})
                entry = dict(record="fault", fault=name, file=path, rtlDigest=digest(mutant[path]),
                             intendedCheckpoints=sorted(intended), detectedCheckpoints=hit,
                             killed=bool(set(hit) & intended),
                             svaFailures=sorted({s for r in fault_records for s in r["svaFailures"]}),
                             failingCases=[r["caseId"] for r in fault_records if r["status"] == "fail"])
            summary.append(entry)
            stream.write(json.dumps(entry) + "\n")
            print("fault %-46s %s %s | SVA %s" % (name, "KILLED" if entry["killed"] else "SURVIVED",
                                                 ",".join(entry.get("detectedCheckpoints", [])),
                                                 ",".join(entry.get("svaFailures", [])) or "-"))
    return 0 if all(e["killed"] for e in summary) else 1


if __name__ == "__main__":
    sys.exit(main())
