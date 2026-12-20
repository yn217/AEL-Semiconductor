"""Independent port-level oracle for the async FIFO evaluation fixture (L29, REM-036).

The oracle reads only the port trace printed by
examples/async_fifo/verif/async_fifo_trace_tb.sv and the spec
(examples/async_fifo/specs/async_fifo.md). It does not read RTL internals
(pointers, synchronizer stages, memory) and does not reuse the RTL's flag
formula. Expected acceptance, order and flags come from an external ledger of
accepted writes, accepted reads and resets.

Flag contract (spec 4, REQ-AF-004, "flag release cycle TBD"): a flag is judged
against a window, not an exact cycle. At a write edge with W writes accepted
before it, R_new reads accepted before it and R_old reads accepted before the
write edge LAG edges earlier:
  - W - R_new >= DEPTH  -> full must be 1 (safety)
  - W - R_old <  DEPTH  -> full must be 0 (no hold beyond the sync window)
Empty mirrors this on the read side. LAG = 3 covers the sender register and
two synchronizer stages of REQ-AF-002/003.

Simultaneous edges of both domains use the same pre state (spec 4).

Port-level SVA (examples/async_fifo/verif/async_fifo_port_sva.sv) runs in the
same simulation; its failures are logged per case next to, not inside, the
oracle checkpoints.

Usage:
  python tests/async_fifo_oracle.py --out DIR            # normal control + faults
  python tests/async_fifo_oracle.py --out DIR --normal-only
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
RTL = ROOT / "examples/async_fifo/rtl/async_fifo.sv"
TB = ROOT / "examples/async_fifo/verif/async_fifo_trace_tb.sv"
SVA = ROOT / "examples/async_fifo/verif/async_fifo_port_sva.sv"
SPEC = ROOT / "examples/async_fifo/specs/async_fifo.md"
DEPTH = 8
LAG = 3
ORACLE_VERSION = "async-fifo-port-oracle/1"
SCENARIOS = {
    "fw": ["REQ-AF-001", "REQ-AF-004", "REQ-AF-005"],     # VP-AF-01
    "fr": ["REQ-AF-001", "REQ-AF-004", "REQ-AF-005"],     # VP-AF-02
    "ratio": ["REQ-AF-002", "REQ-AF-005"],                 # VP-AF-03
    "rstop": ["REQ-AF-004", "REQ-AF-007"],                 # VP-AF-04
    "wstop": ["REQ-AF-004", "REQ-AF-007"],                 # VP-AF-05
    "reset": ["REQ-AF-006", "REQ-AF-005"],                 # VP-AF-06
    "same": ["REQ-AF-001", "REQ-AF-005"],                  # coincident edges
}
CHECKPOINT_REFS = {
    "local_accept_write": ["REQ-AF-001"], "local_accept_read": ["REQ-AF-001"],
    "overflow": ["REQ-AF-004", "REQ-AF-005"], "underflow": ["REQ-AF-004", "REQ-AF-005"],
    "full_safety": ["REQ-AF-004"], "full_release_window": ["REQ-AF-004"],
    "empty_safety": ["REQ-AF-004"], "empty_release_window": ["REQ-AF-004"],
    "response_valid": ["REQ-AF-005"], "response_order": ["REQ-AF-005"],
    "response_hold": ["REQ-AF-005"], "reset_clears": ["REQ-AF-006"],
}

# RTL mutants: (old text, new text, checkpoints expected to detect it).
FAULTS = {
    "full never asserted": (
        "assign full = (wgray == {~wq2_rgray[PTR_W-1:PTR_W-2], wq2_rgray[PTR_W-3:0]});",
        "assign full = 1'b0;", {"overflow", "full_safety"}),
    "empty never asserted": (
        "assign empty = (rgray == rq2_wgray);", "assign empty = 1'b0;", {"underflow", "empty_safety"}),
    "full off by one pointer bit": (
        "assign full = (wgray == {~wq2_rgray[PTR_W-1:PTR_W-2], wq2_rgray[PTR_W-3:0]});",
        "assign full = (wgray == {~wq2_rgray[PTR_W-1], wq2_rgray[PTR_W-2:0]});",
        {"full_safety", "full_release_window", "overflow"}),
    "read pointer moves on request": (
        "    end else if (rd_accept) begin\n      rbin <= rbin + 1'b1;",
        "    end else if (r_ready && rd_en) begin\n      rbin <= rbin + 1'b1;",
        {"response_order", "empty_safety", "empty_release_window"}),
    "read from next address": (
        "if (rd_accept) rd_data <= mem[rbin[ADDR_W-1:0]];",
        "if (rd_accept) rd_data <= mem[rbin[ADDR_W-1:0] + 1'b1];", {"response_order"}),
    "write pointer kept across reset": (
        "      wbin <= '0;\n      wgray <= '0;", "      wbin <= wbin;\n      wgray <= '0;",
        {"response_order"}),
    "write accepted before ready": (
        "assign wr_accept = w_ready && wr_en && !full;", "assign wr_accept = wr_en && !full;",
        {"local_accept_write"}),
    "valid stays set": (
        "      rd_valid <= rd_accept;", "      if (rd_accept) rd_valid <= 1'b1;", {"response_valid"}),
}


def parse(text):
    events = []
    for number, line in enumerate(text.splitlines(), 1):
        parts = line.split()
        if not parts or parts[0] not in ("W", "R", "A"):
            continue
        tick = int(parts[1])
        if parts[0] == "A":
            events.append(dict(kind="A", tick=tick, line=number, arst_n=int(parts[2])))
        elif parts[0] == "W":
            ready, en, data, full, acc = parts[2:7]
            events.append(dict(kind="W", tick=tick, line=number, ready=int(ready), en=int(en),
                               data=data, full=int(full), acc=int(acc)))
        else:
            ready, en, empty, acc, valid, data = parts[2:8]
            events.append(dict(kind="R", tick=tick, line=number, ready=int(ready), en=int(en),
                               empty=int(empty), acc=int(acc), valid=int(valid), data=data))
    return events


def judge(case_id, events):
    """Return (results, facts). results holds only failures; facts summarises coverage."""
    results = []
    counts = {name: 0 for name in CHECKPOINT_REFS}
    facts = dict(writes=0, reads=0, full_edges=0, empty_edges=0, same_tick_groups=0,
                 resets=0, env_requests_before_ready=0, max_occupancy=0)

    def check(checkpoint, ok, event, expected, actual, reason=""):
        counts[checkpoint] += 1
        if not ok:
            results.append(dict(caseId=case_id, checkpointId=checkpoint,
                                requirementRefs=CHECKPOINT_REFS[checkpoint], expected=expected,
                                actual=actual, status="fail", reason=reason,
                                eventRef="trace line %d tick %d" % (event["line"], event["tick"])))

    queue = deque()
    write_ticks, read_ticks = [], []          # accepted, since the last reset
    w_edges, r_edges = [], []                 # edge ticks while ready, since the last reset
    pending = None                            # value owed by the next read edge
    response_known = False                    # rd_data is defined (first accepted read seen)
    last_data = None
    w_ready = r_ready = 0

    def before(ticks, limit):
        return sum(1 for t in ticks if t < limit)

    groups = {}
    for event in events:
        groups.setdefault(event["tick"], []).append(event)
    for tick in sorted(groups):
        group = groups[tick]
        edges = [e for e in group if e["kind"] in "WR"]
        if len({e["kind"] for e in edges}) == 2:
            facts["same_tick_groups"] += 1
        for event in (e for e in group if e["kind"] == "A"):
            if event["arst_n"] == 0:
                facts["resets"] += 1
                queue.clear()
                write_ticks.clear(); read_ticks.clear(); w_edges.clear(); r_edges.clear()
                pending, response_known, last_data = None, False, None
        pre_len = len(queue)
        pops, pushes = [], []
        for event in edges:
            if event["kind"] == "W":
                w_ready = event["ready"]
                if event["en"] and not (w_ready and r_ready):
                    facts["env_requests_before_ready"] += 1
                expected = int(event["ready"] and event["en"] and not event["full"])
                check("local_accept_write", event["acc"] == expected, event, expected, event["acc"])
                if event["ready"]:
                    w = before(write_ticks, tick)
                    r_new = before(read_ticks, tick)
                    lag_tick = w_edges[-LAG] if len(w_edges) >= LAG else None
                    r_old = before(read_ticks, lag_tick) if lag_tick is not None else 0
                    if w - r_new >= DEPTH:
                        check("full_safety", event["full"] == 1, event, 1, event["full"],
                              "W-R_new=%d" % (w - r_new))
                    if w - r_old < DEPTH:
                        check("full_release_window", event["full"] == 0, event, 0, event["full"],
                              "W-R_old=%d" % (w - r_old))
                    facts["full_edges"] += event["full"]
                    w_edges.append(tick)
                if event["acc"]:
                    check("overflow", pre_len < DEPTH, event, "<%d entries" % DEPTH, pre_len)
                    pushes.append(event["data"])
                    write_ticks.append(tick)
                    facts["writes"] += 1
            else:
                r_ready = event["ready"]
                if event["en"] and not (w_ready and r_ready):
                    facts["env_requests_before_ready"] += 1
                expected = int(event["ready"] and event["en"] and not event["empty"])
                check("local_accept_read", event["acc"] == expected, event, expected, event["acc"])
                # The response registered at the previous read edge (REQ-AF-005).
                if event["ready"]:
                    check("response_valid", event["valid"] == int(pending is not None), event,
                          int(pending is not None), event["valid"])
                    if pending is not None:
                        check("response_order", event["data"] == pending, event, pending, event["data"])
                    elif response_known:
                        check("response_hold", event["data"] == last_data, event, last_data, event["data"])
                else:
                    check("reset_clears", event["valid"] == 0, event, 0, event["valid"])
                if pending is not None:
                    last_data, response_known = pending, True
                pending = None
                if event["ready"]:
                    rr = before(read_ticks, tick)
                    w_new = before(write_ticks, tick)
                    lag_tick = r_edges[-LAG] if len(r_edges) >= LAG else None
                    w_old = before(write_ticks, lag_tick) if lag_tick is not None else 0
                    if w_new == rr:
                        check("empty_safety", event["empty"] == 1, event, 1, event["empty"],
                              "W_new-R=0")
                    if w_old > rr:
                        check("empty_release_window", event["empty"] == 0, event, 0, event["empty"],
                              "W_old-R=%d" % (w_old - rr))
                    facts["empty_edges"] += event["empty"]
                    r_edges.append(tick)
                if event["acc"]:
                    ok = pre_len - len(pops) > 0
                    check("underflow", ok, event, ">0 entries", pre_len - len(pops))
                    pops.append(queue[len(pops)] if ok else None)
                    pending = pops[-1]
                    read_ticks.append(tick)
                    facts["reads"] += 1
        for _ in pops:
            if queue:
                queue.popleft()
        queue.extend(pushes)
        facts["max_occupancy"] = max(facts["max_occupancy"], len(queue))
    facts["checkpoints"] = counts
    return results, facts


def build(rtl_text, workdir):
    rtl = Path(workdir) / "async_fifo.sv"
    rtl.write_text(rtl_text, encoding="utf8")
    proc = subprocess.run(
        # The bench sets clock half-periods and the phase from plusargs; Verilator
        # 5.052 warns (ZERODLY) that such delays may be zero, 5.020 does not.
        ["verilator", "--binary", "--timing", "--assert", "-Wno-ZERODLY", "--top-module", "async_fifo_trace_tb",
         "--Mdir", str(Path(workdir) / "obj"), "-o", "sim", str(rtl), str(SVA), str(TB)],
        capture_output=True, text=True, cwd=workdir)
    return proc.returncode == 0, proc.stdout + proc.stderr


def run_case(workdir, scenario, seed):
    proc = subprocess.run([str(Path(workdir) / "obj/sim"), "+SCN=" + scenario, "+SEED=%d" % seed],
                          capture_output=True, text=True, cwd=workdir, timeout=120)
    if proc.returncode or "END" not in proc.stdout:
        raise RuntimeError("simulation failed for %s:\n%s%s" % (scenario, proc.stdout, proc.stderr))
    return proc.stdout


def run_variant(rtl_text, seeds=(1, 7)):
    """Run every scenario against one RTL text; return per-case records."""
    with tempfile.TemporaryDirectory(prefix="sael-af-oracle-") as workdir:
        ok, log = build(rtl_text, workdir)
        if not ok:
            return None, log
        records = []
        for scenario in SCENARIOS:
            for seed in seeds:
                trace = run_case(workdir, scenario, seed)
                case_id = "%s-s%d" % (scenario, seed)
                failures, facts = judge(case_id, parse(trace))
                # Port SVA results are kept apart from the oracle's own judgement.
                sva = sorted({line.split()[1] for line in trace.splitlines() if line.startswith("SVA_FAIL")})
                records.append(dict(caseId=case_id, scenario=scenario, seed=seed,
                                    requirementRefs=SCENARIOS[scenario],
                                    traceDigest=hashlib.sha256(trace.encode()).hexdigest(),
                                    status="fail" if failures or sva else "pass",
                                    failures=failures, svaFailures=sva, facts=facts))
        return records, log


def digest(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def header(kind, rtl_text):
    return dict(record="run", kind=kind, oracleVersion=ORACLE_VERSION, depth=DEPTH, lag=LAG,
                rtlDigest=digest(rtl_text), benchDigest=digest(TB.read_text(encoding="utf8")),
                specDigest=digest(SPEC.read_text(encoding="utf8")),
                svaDigest=digest(SVA.read_text(encoding="utf8")))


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
    text = RTL.read_text(encoding="utf8")
    records, log = run_variant(text)
    if records is None:
        print(log, file=sys.stderr)
        return 2
    with (out / "normal.jsonl").open("w", encoding="utf8") as stream:
        stream.write(json.dumps(header("normal_control", text)) + "\n")
        for record in records:
            stream.write(json.dumps(record) + "\n")
    normal_ok = all(r["status"] == "pass" for r in records)
    print("normal control: %s (%d cases)" % ("PASS" if normal_ok else "FAIL", len(records)))
    if not normal_ok or args.normal_only:
        return 0 if normal_ok else 1
    summary = []
    with (out / "faults.jsonl").open("w", encoding="utf8") as stream:
        for name, (old, new, intended) in FAULTS.items():
            if text.count(old) != 1:
                raise SystemExit("fixture changed; review fault %r" % name)
            mutant = text.replace(old, new)
            fault_records, log = run_variant(mutant)
            if fault_records is None:
                entry = dict(record="fault", fault=name, status="build_error", killed=False)
            else:
                hit = sorted({f["checkpointId"] for r in fault_records for f in r["failures"]})
                entry = dict(record="fault", fault=name, rtlDigest=digest(mutant),
                             intendedCheckpoints=sorted(intended), detectedCheckpoints=hit,
                             killed=bool(set(hit) & intended),
                             svaFailures=sorted({s for r in fault_records for s in r["svaFailures"]}),
                             failingCases=[r["caseId"] for r in fault_records if r["status"] == "fail"])
            summary.append(entry)
            stream.write(json.dumps(entry) + "\n")
            print("fault %-32s %s %s | SVA %s" % (name, "KILLED" if entry["killed"] else "SURVIVED",
                                                 ",".join(entry.get("detectedCheckpoints", [])),
                                                 ",".join(entry.get("svaFailures", [])) or "-"))
    return 0 if all(e["killed"] for e in summary) else 1


if __name__ == "__main__":
    sys.exit(main())
