"""Independent port-level oracle for the NoC credit fixture (L38, REM-050).

The oracle reads only the port trace printed by
examples/noc_credit/verif/noc_credit_trace_tb.sv and the spec
(examples/noc_credit/specs/noc_credit.md). It does not read RTL internals
(FIFO pointers, arbiter pending/pointer registers, owner register, credit
counters). Its ledger (spec section 5) keeps:
  - per (input, VC) the flits accepted on the input ports, in order;
  - per VC its own credit count: C after reset, pre - sent + returned;
  - the packet owner, from accepted head/tail flits;
  - the handshake history (last completed source, held output).
Every flit carries unique data, so an output flit is matched to the queue
whose head it is; nothing is inferred from the RTL's source numbering.

A credit return with no flit outstanding on that VC (credit already C and no
send on the edge) is an environment violation (VP-NOC-11). The DUT must flag
it on credit_violation; recovery is TBD, so the oracle stops judging that VC's
credit until the next reset and never reports the case as pass.

Usage:
  python tests/noc_credit_oracle.py --out DIR            # normal control + faults
  python tests/noc_credit_oracle.py --out DIR --normal-only
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RTL_DIR = ROOT / "examples/noc_credit/rtl"
RTL_FILES = ("noc_input_fifo.sv", "noc_vc_arbiter.sv", "noc_packet_owner.sv", "noc_credit_counter.sv",
             "noc_output_mux.sv", "noc_credit.sv")
TB = ROOT / "examples/noc_credit/verif/noc_credit_trace_tb.sv"
SVA = ROOT / "examples/noc_credit/verif/noc_credit_port_sva.sv"
SPEC = ROOT / "examples/noc_credit/specs/noc_credit.md"
ORACLE_VERSION = "noc-credit-port-oracle/1"
C = 4
HEAD, BODY, TAIL, SINGLE = 0, 1, 2, 3
SCENARIOS = {
    "mix": ["REQ-NOC-002", "REQ-NOC-003", "REQ-NOC-006"],
    "starve": ["REQ-NOC-002", "REQ-NOC-004"],      # VP-NOC-02/03/04/05/07
    "ready": ["REQ-NOC-003", "REQ-NOC-006"],       # VP-NOC-06/08
    "gaps": ["REQ-NOC-004"],                       # VP-NOC-07
    "single": ["REQ-NOC-005", "REQ-NOC-003"],      # VP-NOC-09/10
    "reset": ["REQ-NOC-001", "REQ-NOC-006"],       # VP-NOC-01
}
VIOLATION_SCENARIO = "violation"                   # VP-NOC-11
CHECKPOINT_REFS = {
    "credit_gate": ["REQ-NOC-002", "REQ-NOC-003"],
    "start_with_head": ["REQ-NOC-003"],
    "flit_order": ["REQ-NOC-006"],
    "packet_lock": ["REQ-NOC-004"],
    "output_hold": ["REQ-NOC-002", "REQ-NOC-006"],
    "progress": ["REQ-NOC-003", "REQ-NOC-004"],
    "round_robin": ["REQ-NOC-005"],
    "violation_flag": ["REQ-NOC-002"],
    "reset_quiet": ["REQ-NOC-001"],
    "drained": ["REQ-NOC-006", "REQ-NOC-007"],
}
FIELDS = ("cycle rst in_valid in_ready in_vc in_type0 in_type1 in_data0 in_data1 "
          "out_valid out_ready out_vc out_type out_data credit_return credit_violation").split()

# RTL mutants: (file, old text, new text, checkpoints expected to detect it).
FAULTS = {
    "credit not checked": (
        "noc_credit.sv", "&& credit[s % 2] != '0;", ";", {"credit_gate"}),
    "same-edge return used for sending": (
        "noc_credit.sv", "&& credit[s % 2] != '0;",
        "&& (credit[s % 2] != '0 || credit_return[s % 2]);", {"credit_gate"}),
    "owner follows presentation, not acceptance": (
        "noc_credit.sv", ".clk, .rst_n, .accept, .accept_type",
        ".clk, .rst_n, .accept(out_valid), .accept_type", {"packet_lock", "output_hold", "flit_order"}),
    "presented choice not held": (
        "noc_vc_arbiter.sv", "pend_valid <= 1'b1;", "pend_valid <= 1'b0;", {"output_hold"}),
    "round robin not advanced": (
        "noc_vc_arbiter.sv", "if (packet_done) rr <= done_src + 2'd1;",
        "if (packet_done) rr <= 2'd0;", {"round_robin"}),
    "send charged to both VCs": (
        "noc_credit.sv", ".sent(accept && out_vc == 1'(v))", ".sent(accept)", {"progress"}),
    "return credited to the other VC": (
        "noc_credit.sv", ".returned(credit_return[v])", ".returned(credit_return[1 - v])",
        {"credit_gate", "progress", "violation_flag"}),
    "owner released before the tail": (
        "noc_packet_owner.sv", "end else if (accept_type == 2'd2) begin",
        "end else if (accept_type == 2'd2 || accept_type == 2'd1) begin", {"packet_lock", "start_with_head"}),
    "return at full credit not flagged": (
        "noc_credit_counter.sv", "assign violation = rst_n && (underflow || overflow);",
        "assign violation = rst_n && underflow;", {"violation_flag"}),
    "pop on presentation": (
        "noc_credit.sv", "assign pop[s] = accept && cur_src == 2'(s);",
        "assign pop[s] = out_valid && cur_src == 2'(s);", {"flit_order", "output_hold"}),
}


def bits2(text):
    return [int(text[1]), int(text[0])]


def parse(text):
    rows = []
    for number, line in enumerate(text.splitlines(), 1):
        parts = line.split()
        if not parts or parts[0] != "E":
            continue
        row = dict(zip(FIELDS, parts[1:]))
        row["line"] = number
        for key in ("in_valid", "in_ready", "in_vc", "credit_return", "credit_violation"):
            row[key] = bits2(row[key])
        for key in ("cycle", "rst", "in_type0", "in_type1", "out_valid", "out_ready", "out_vc", "out_type"):
            row[key] = int(row[key])
        rows.append(row)
    return rows


def judge(case_id, rows):
    failures, violations = [], []
    counts = {name: 0 for name in CHECKPOINT_REFS}
    facts = dict(flits=0, packets=0, credit_zero_stalls=0, zero_with_return=0, same_vc_send_return=0,
                 cross_vc_send_return=0, contention_stalls=0, owner_waits_with_others=0,
                 tail_stalls=0, singles=0, resets_with_traffic=0, resets=0, max_credit_used=0)

    def check(checkpoint, ok, row, expected, actual):
        counts[checkpoint] += 1
        if not ok:
            failures.append(dict(caseId=case_id, checkpointId=checkpoint,
                                 requirementRefs=CHECKPOINT_REFS[checkpoint], expected=expected,
                                 actual=actual, status="fail",
                                 eventRef="trace line %d cycle %d" % (row["line"], row["cycle"])))

    def fresh():
        return ({(i, v): deque() for i in range(2) for v in range(2)}, [C, C], None, [True, True])

    queues, credit, owner, credit_known = fresh()
    held = None            # (out_vc, out_type, out_data) shown with out_ready=0 on the previous edge
    last_done = None       # source of the last completed packet
    prev_rst = 0
    for row in rows:
        if not row["rst"]:
            check("reset_quiet", row["in_ready"] == [0, 0] and not row["out_valid"]
                  and row["credit_violation"] == [0, 0], row, "all 0",
                  [row["in_ready"], row["out_valid"], row["credit_violation"]])
            if prev_rst:
                facts["resets"] += 1
                if any(queues.values()) or owner or credit != [C, C]:
                    facts["resets_with_traffic"] += 1
            queues, credit, owner, credit_known = fresh()
            held, last_done, prev_rst = None, None, 0
            continue
        prev_rst = 1
        # Sources that may start a packet now: head/single at the queue head, pre credit > 0.
        eligible = [s for s, q in queues.items() if q and q[0][0] in (HEAD, SINGLE)
                    and credit[s[1]] > 0]
        src = None
        if row["out_valid"]:
            flit = (row["out_type"], row["out_data"])
            matches = [s for s, q in queues.items() if q and q[0] == flit]
            check("flit_order", len(matches) == 1 and matches[0][1] == row["out_vc"], row,
                  "head of one input VC queue", flit)
            src = matches[0] if len(matches) == 1 else None
            if credit_known[row["out_vc"]]:
                check("credit_gate", credit[row["out_vc"]] > 0, row, ">0", credit[row["out_vc"]])
            if owner is not None:
                check("packet_lock", src == owner, row, owner, src)
            else:
                check("start_with_head", row["out_type"] in (HEAD, SINGLE), row, "head or single",
                      row["out_type"])
                if src is not None and src == last_done and any(s != src for s in eligible) and held is None:
                    check("round_robin", False, row, "another eligible source", src)
                else:
                    counts["round_robin"] += 1
            if held is not None:
                check("output_hold", (row["out_vc"], row["out_type"], row["out_data"]) == held, row,
                      held, (row["out_vc"], row["out_type"], row["out_data"]))
            if not row["out_ready"] and len(eligible) > 1:
                facts["contention_stalls"] += 1
            if not row["out_ready"] and row["out_type"] == TAIL:
                facts["tail_stalls"] += 1
        else:
            if held is not None:
                check("output_hold", False, row, held, "withdrawn")
            # Work is offered when it can be: the owner's next flit, or an eligible head.
            if owner is not None:
                can = queues[owner] and credit[owner[1]] > 0 and credit_known[owner[1]]
                if not queues[owner] and any(s != owner for s in eligible):
                    facts["owner_waits_with_others"] += 1
            else:
                can = bool([s for s in eligible if credit_known[s[1]]])
            check("progress", not can, row, 0 if not can else 1, row["out_valid"])
            for v in range(2):
                if credit[v] == 0 and any(q and s[1] == v and (owner in (None, s))
                                          for s, q in queues.items()):
                    facts["credit_zero_stalls"] += 1
                    if row["credit_return"][v]:
                        facts["zero_with_return"] += 1
        # Credit ledger and violation flag (section 4).
        accept = row["out_valid"] and row["out_ready"]
        for v in range(2):
            sent = int(accept and row["out_vc"] == v)
            ret = row["credit_return"][v]
            overflow = credit_known[v] and ret and not sent and credit[v] == C
            if overflow:
                violations.append(dict(caseId=case_id, kind="return_at_full_credit", vc=v,
                                       status="environment_violation",
                                       eventRef="trace line %d cycle %d" % (row["line"], row["cycle"])))
            if credit_known[v]:
                check("violation_flag", row["credit_violation"][v] == int(overflow), row, int(overflow),
                      row["credit_violation"][v])
            if overflow:
                credit_known[v] = False      # recovery TBD: stop judging this VC's credit
            elif credit_known[v]:
                credit[v] += ret - sent
            if sent and ret:
                facts["same_vc_send_return"] += 1
            if sent and row["credit_return"][1 - v]:
                facts["cross_vc_send_return"] += 1
        facts["max_credit_used"] = max(facts["max_credit_used"], C - min(credit))
        # Ledger update after the edge.
        held = ((row["out_vc"], row["out_type"], row["out_data"])
                if row["out_valid"] and not row["out_ready"] else None)
        if accept and src is not None:
            queues[src].popleft()
            facts["flits"] += 1
            if row["out_type"] == HEAD:
                owner = src
            elif row["out_type"] in (TAIL, SINGLE):
                owner = None if row["out_type"] == TAIL else owner
                last_done = src
                facts["packets"] += 1
                facts["singles"] += row["out_type"] == SINGLE
        for i in range(2):
            if row["in_valid"][i] and row["in_ready"][i]:
                queues[(i, row["in_vc"][i])].append((row["in_type%d" % i], row["in_data%d" % i]))
    if rows:
        check("drained", not any(queues.values()) and owner is None, rows[-1], "empty, no owner",
              [sum(map(len, queues.values())), owner])
    facts["checkpoints"] = counts
    return failures, violations, facts


def rtl_texts():
    return {name: (RTL_DIR / name).read_text(encoding="utf8") for name in RTL_FILES}


def build(texts, workdir):
    paths = []
    for name in RTL_FILES:
        path = Path(workdir) / name
        path.write_text(texts[name], encoding="utf8")
        paths.append(str(path))
    proc = subprocess.run(
        ["verilator", "--binary", "--timing", "--assert", "--top-module", "noc_credit_trace_tb",
         "--Mdir", str(Path(workdir) / "obj"), "-o", "sim", *paths, str(SVA), str(TB)],
        capture_output=True, text=True, cwd=workdir)
    return proc.returncode == 0, proc.stdout + proc.stderr


def run_case(workdir, scenario, seed):
    proc = subprocess.run([str(Path(workdir) / "obj/sim"), "+SCN=" + scenario, "+SEED=%d" % seed],
                          capture_output=True, text=True, cwd=workdir, timeout=120)
    if proc.returncode or "END" not in proc.stdout:
        raise RuntimeError("simulation failed for %s:\n%s%s" % (scenario, proc.stdout[-2000:], proc.stderr))
    return proc.stdout


def case_record(scenario, seed, trace):
    case_id = "%s-s%d" % (scenario, seed)
    failures, violations, facts = judge(case_id, parse(trace))
    sva = sorted({l.split()[1] for l in trace.splitlines() if l.startswith("SVA_FAIL")})
    status = "fail" if failures or sva else "environment_violation" if violations else "pass"
    return dict(caseId=case_id, scenario=scenario, seed=seed,
                requirementRefs=SCENARIOS.get(scenario, ["REQ-NOC-002"]),
                traceDigest=hashlib.sha256(trace.encode()).hexdigest(), status=status,
                failures=failures[:50], failureCount=len(failures), environmentViolations=violations,
                svaFailures=sva, facts=facts)


def run_variant(texts, scenarios, seeds=(1, 7)):
    with tempfile.TemporaryDirectory(prefix="sael-noc-oracle-") as workdir:
        ok, log = build(texts, workdir)
        if not ok:
            return None, log
        return [case_record(s, seed, run_case(workdir, s, seed)) for s in scenarios for seed in seeds], log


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
    records, log = run_variant(texts, list(SCENARIOS) + [VIOLATION_SCENARIO])
    if records is None:
        print(log, file=sys.stderr)
        return 2
    with (out / "normal.jsonl").open("w", encoding="utf8") as stream:
        stream.write(json.dumps(header("normal_control", texts)) + "\n")
        for record in records:
            stream.write(json.dumps(record) + "\n")
    normal = [r for r in records if r["scenario"] != VIOLATION_SCENARIO]
    violation = [r for r in records if r["scenario"] == VIOLATION_SCENARIO]
    normal_ok = (all(r["status"] == "pass" for r in normal)
                 and all(r["status"] == "environment_violation" for r in violation))
    print("normal control: %s (%d cases, %d environment-violation cases)"
          % ("PASS" if normal_ok else "FAIL", len(normal), len(violation)))
    if not normal_ok or args.normal_only:
        return 0 if normal_ok else 1
    summary = []
    with (out / "faults.jsonl").open("w", encoding="utf8") as stream:
        for name, (path, old, new, intended) in FAULTS.items():
            if texts[path].count(old) != 1:
                raise SystemExit("fixture changed; review fault %r" % name)
            mutant = dict(texts, **{path: texts[path].replace(old, new)})
            fault_records, log = run_variant(mutant, list(SCENARIOS) + [VIOLATION_SCENARIO])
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
            print("fault %-44s %s %s | SVA %s" % (name, "KILLED" if entry["killed"] else "SURVIVED",
                                                 ",".join(entry.get("detectedCheckpoints", [])),
                                                 ",".join(entry.get("svaFailures", [])) or "-"))
    return 0 if all(e["killed"] for e in summary) else 1


if __name__ == "__main__":
    sys.exit(main())
