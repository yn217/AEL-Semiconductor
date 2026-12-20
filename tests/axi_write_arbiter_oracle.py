"""Independent port-level oracle for the AXI write arbiter fixture (L32, REM-037).

The oracle reads only the port trace printed by
examples/axi_write_arbiter/verif/axi_write_arbiter_trace_tb.sv and the spec
(examples/axi_write_arbiter/specs/axi_write_arbiter.md). It does not read RTL
internals (state, owner, counter, pointer registers). Its ledger keeps, from
external handshakes only: the owner, the accepted AW payload, whether the
target AW handshake happened, accepted W beats, and the B destination
(spec section 4). The round-robin pointer is the spec's (REQ-AWA-006): 0 after
reset, the completed owner's other initiator after each B handshake.

LEN/LAST and BID mismatches are environment violations (REQ-AWA-004/005,
VP-AWA-10). Their recovery is TBD, so the oracle records them on a separate
axis, stops judging that transaction, and never reports the case as pass.

Usage:
  python tests/axi_write_arbiter_oracle.py --out DIR            # normal control + faults
  python tests/axi_write_arbiter_oracle.py --out DIR --normal-only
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
RTL = ROOT / "examples/axi_write_arbiter/rtl/axi_write_arbiter.sv"
TB = ROOT / "examples/axi_write_arbiter/verif/axi_write_arbiter_trace_tb.sv"
SVA = ROOT / "examples/axi_write_arbiter/verif/axi_write_arbiter_port_sva.sv"
SPEC = ROOT / "examples/axi_write_arbiter/specs/axi_write_arbiter.md"
ORACLE_VERSION = "axi-write-arbiter-port-oracle/1"
SCENARIOS = {
    "both": ["REQ-AWA-001", "REQ-AWA-006"],        # VP-AWA-01, 07
    "stall": ["REQ-AWA-002"],                      # VP-AWA-02
    "early": ["REQ-AWA-003"],                      # VP-AWA-03
    "wlast": ["REQ-AWA-003", "REQ-AWA-004"],       # VP-AWA-04, 05
    "bstall": ["REQ-AWA-005"],                     # VP-AWA-06
    "maxlen": ["REQ-AWA-004"],                     # VP-AWA-09
    "reset": ["REQ-AWA-007"],                      # VP-AWA-08
}
VIOLATION_SCENARIO = "violation"                   # VP-AWA-10
CHECKPOINT_REFS = {
    "aw_arbitration": ["REQ-AWA-001", "REQ-AWA-006"],
    "aw_only_when_idle": ["REQ-AWA-001", "REQ-AWA-005"],
    "aw_hold": ["REQ-AWA-002"],
    "no_w_before_aw": ["REQ-AWA-003"],
    "w_routing": ["REQ-AWA-003"],
    "w_owner_only": ["REQ-AWA-003"],
    "beat_release": ["REQ-AWA-004"],
    "b_routing": ["REQ-AWA-005"],
    "b_only_in_resp": ["REQ-AWA-005"],
    "reset_holds_off": ["REQ-AWA-007"],
}
FIELDS = ("cycle rst awv awr awid0 awid1 awaddr0 awaddr1 awlen0 awlen1 awsize0 awsize1 awburst0 awburst1 "
          "wv wr wdata0 wdata1 wstrb0 wstrb1 wlast bv br sbid sbresp "
          "mawv mawr mawid mawaddr mawlen mawsize mawburst mwv mwr mwdata mwstrb mwlast "
          "mbv mbr mbid mbresp").split()

# RTL mutants: (old text, new text, checkpoints expected to detect it).
FAULTS = {
    "round robin not advanced": (
        "rr_ptr <= ~owner;", "rr_ptr <= rr_ptr;", {"aw_arbitration"}),
    "wrong owner recorded": (
        "owner <= grant;", "owner <= ~grant;", {"w_routing", "w_owner_only", "b_routing"}),
    "pending payload follows input": (
        "assign m_awaddr = aw_addr;", "assign m_awaddr = s_awaddr[owner];", {"aw_hold"}),
    "W passed before target AW": (
        "wire w_open = rst_n && (state == WRITE);",
        "wire w_open = rst_n && (state == WRITE || state == AW_PENDING);", {"no_w_before_aw"}),
    "release on WLAST presented": (
        "wire w_final = w_hs && (beats == aw_len);",
        "wire w_final = (w_hs && (beats == aw_len)) || (w_open && m_wlast);", {"beat_release", "w_routing", "b_only_in_resp"}),
    "W ready to both initiators": (
        "if (w_open) s_wready[owner] = m_wready;",
        "if (w_open) s_wready = {2{m_wready}};", {"w_owner_only"}),
    "new AW during response": (
        "grant_valid = rst_n && (state == IDLE) && (s_awvalid != 2'b00);",
        "grant_valid = rst_n && (state == IDLE || state == RESP) && (s_awvalid != 2'b00);",
        {"aw_only_when_idle"}),
    "B to both initiators": (
        "if (b_open) s_bvalid[owner] = m_bvalid;",
        "if (b_open) s_bvalid = {2{m_bvalid}};", {"b_routing"}),
    "handshake during reset": (
        "assign m_awvalid = rst_n && (state == AW_PENDING);",
        "assign m_awvalid = (state == AW_PENDING);", {"reset_holds_off"}),
}


def bits2(text):
    """'10' prints index 1 first."""
    return [int(text[1]), int(text[0])]


def parse(text):
    rows = []
    for number, line in enumerate(text.splitlines(), 1):
        parts = line.split()
        if not parts or parts[0] != "E":
            continue
        row = dict(zip(FIELDS, parts[1:]))
        row["line"] = number
        for key in ("awv", "awr", "wv", "wr", "wlast", "bv", "br"):
            row[key] = bits2(row[key])
        for key in ("cycle", "rst", "mawv", "mawr", "mwv", "mwr", "mwlast", "mbv", "mbr"):
            row[key] = int(row[key])
        for key in ("awlen0", "awlen1", "mawlen"):
            row[key] = int(row[key], 16)
        rows.append(row)
    return rows


def judge(case_id, rows):
    """Return (failures, violations, facts)."""
    failures, violations = [], []
    counts = {name: 0 for name in CHECKPOINT_REFS}
    facts = dict(transactions=0, grants=[0, 0], both_requesting_grants=0, aw_stall_cycles=0,
                 early_w_cycles=0, wlast_stall_cycles=0, b_stall_cycles=0, max_len=0,
                 resets=0, reset_in_phase={}, other_w_during_write=0)

    def check(checkpoint, ok, row, expected, actual):
        counts[checkpoint] += 1
        if not ok:
            failures.append(dict(caseId=case_id, checkpointId=checkpoint,
                                 requirementRefs=CHECKPOINT_REFS[checkpoint], expected=expected,
                                 actual=actual, status="fail",
                                 eventRef="trace line %d cycle %d" % (row["line"], row["cycle"])))

    rr = 0
    txn = None      # dict(owner, payload, phase, beats, len, id, judged)
    prev_rst = 0
    for row in rows:
        if not row["rst"]:
            outs = dict(awready=row["awr"], wready=row["wr"], bvalid=row["bv"], mawvalid=row["mawv"],
                        mwvalid=row["mwv"], mbready=row["mbr"])
            check("reset_holds_off", row["awr"] == [0, 0] and row["wr"] == [0, 0] and row["bv"] == [0, 0]
                  and not row["mawv"] and not row["mwv"] and not row["mbr"], row, "all 0", outs)
            if prev_rst:
                facts["resets"] += 1
                phase = txn["phase"] if txn else "idle"
                facts["reset_in_phase"][phase] = facts["reset_in_phase"].get(phase, 0) + 1
            rr, txn = 0, None
            prev_rst = 0
            continue
        prev_rst = 1
        judged = txn is None or txn["judged"]
        phase = txn["phase"] if txn else "idle"
        # AW input side (REQ-AWA-001): grant only when no transaction is open.
        if phase == "idle":
            if any(row["awv"]):
                grant = rr if row["awv"][rr] else 1 - rr
                expected = [int(i == grant) for i in range(2)]
            else:
                grant, expected = None, [0, 0]
            check("aw_arbitration", row["awr"] == expected, row, expected, row["awr"])
        else:
            check("aw_only_when_idle", row["awr"] == [0, 0], row, [0, 0], row["awr"])
        # Target AW (REQ-AWA-002).
        if phase == "aw_pending":
            held = [row["mawid"], row["mawaddr"], row["mawlen"], row["mawsize"], row["mawburst"]]
            check("aw_hold", row["mawv"] == 1 and held == txn["payload"], row,
                  [1] + txn["payload"], [row["mawv"]] + held)
            if row["mawv"] and not row["mawr"]:
                facts["aw_stall_cycles"] += 1
            if any(row["wv"]):
                facts["early_w_cycles"] += 1
        else:
            check("aw_hold", row["mawv"] == 0, row, 0, row["mawv"])
        # W side (REQ-AWA-003/004).
        if phase == "write" and judged:
            o = txn["owner"]
            w_owner = [row["wv"][o], row["wdata%d" % o], row["wstrb%d" % o], row["wlast"][o]]
            check("w_routing", [row["mwv"], row["mwdata"], row["mwstrb"], row["mwlast"]] == w_owner
                  if row["mwv"] or row["wv"][o] else row["mwv"] == 0, row, w_owner,
                  [row["mwv"], row["mwdata"], row["mwstrb"], row["mwlast"]])
            expected = [0, 0]
            expected[o] = row["mwr"]
            check("w_owner_only", row["wr"] == expected, row, expected, row["wr"])
            if row["wv"][1 - o]:
                facts["other_w_during_write"] += 1
            # REQ-AWA-004: WLAST presented (accepted or not) does not close the W path early.
            if row["wv"][o] and row["wlast"][o]:
                check("beat_release", row["mwv"] == 1 and row["mbr"] == 0 and row["bv"] == [0, 0], row,
                      [1, 0, [0, 0]], [row["mwv"], row["mbr"], row["bv"]])
            if row["mwv"] and row["mwlast"] and not row["mwr"]:
                facts["wlast_stall_cycles"] += 1
        elif phase != "write":
            check("no_w_before_aw", row["mwv"] == 0 and row["wr"] == [0, 0], row,
                  [0, [0, 0]], [row["mwv"], row["wr"]])
        # B side (REQ-AWA-005).
        if phase == "resp" and judged:
            o = txn["owner"]
            expected_bv = [0, 0]
            expected_bv[o] = row["mbv"]
            ok = (row["bv"] == expected_bv and row["mbr"] == row["br"][o]
                  and (not row["mbv"] or (row["sbid"], row["sbresp"]) == (row["mbid"], row["mbresp"])))
            check("b_routing", ok, row, [expected_bv, row["br"][o], row["mbid"], row["mbresp"]],
                  [row["bv"], row["mbr"], row["sbid"], row["sbresp"]])
            if row["mbv"] and row["mbid"] != txn["id"]:
                violations.append(dict(caseId=case_id, kind="bad_bid", status="environment_violation",
                                       expected=txn["id"], actual=row["mbid"],
                                       eventRef="trace line %d cycle %d" % (row["line"], row["cycle"])))
                txn["judged"] = False
            if row["mbv"] and not row["mbr"]:
                facts["b_stall_cycles"] += 1
        elif phase != "resp":
            check("b_only_in_resp", row["bv"] == [0, 0] and row["mbr"] == 0, row,
                  [[0, 0], 0], [row["bv"], row["mbr"]])

        # Update the ledger from this edge's handshakes.
        if phase == "idle":
            accepted = [i for i in range(2) if row["awv"][i] and row["awr"][i]]
            if accepted:
                i = accepted[0]
                if all(row["awv"]):
                    facts["both_requesting_grants"] += 1
                facts["grants"][i] += 1
                payload = [row["awid%d" % i], row["awaddr%d" % i], row["awlen%d" % i],
                           row["awsize%d" % i], row["awburst%d" % i]]
                txn = dict(owner=i, payload=payload, phase="aw_pending", beats=0,
                           len=row["awlen%d" % i], id=row["awid%d" % i], judged=True)
                facts["max_len"] = max(facts["max_len"], txn["len"])
        elif phase == "aw_pending":
            if row["mawv"] and row["mawr"]:
                txn["phase"] = "write"
        elif phase == "write":
            if row["mwv"] and row["mwr"]:
                last_expected = int(txn["beats"] == txn["len"])
                if row["mwlast"] != last_expected and txn["judged"]:
                    violations.append(dict(caseId=case_id, kind="bad_last", status="environment_violation",
                                           expected=last_expected, actual=row["mwlast"],
                                           eventRef="trace line %d cycle %d" % (row["line"], row["cycle"])))
                    txn["judged"] = False
                txn["beats"] += 1
                if txn["beats"] == txn["len"] + 1:
                    txn["phase"] = "resp"
        elif phase == "resp":
            if row["mbv"] and row["mbr"]:
                facts["transactions"] += 1
                rr = 1 - txn["owner"]
                txn = None
    facts["checkpoints"] = counts
    return failures, violations, facts


def build(rtl_text, workdir):
    rtl = Path(workdir) / "axi_write_arbiter.sv"
    rtl.write_text(rtl_text, encoding="utf8")
    proc = subprocess.run(
        ["verilator", "--binary", "--timing", "--assert", "--top-module", "axi_write_arbiter_trace_tb",
         "--Mdir", str(Path(workdir) / "obj"), "-o", "sim", str(rtl), str(SVA), str(TB)],
        capture_output=True, text=True, cwd=workdir)
    return proc.returncode == 0, proc.stdout + proc.stderr


def run_case(workdir, scenario, seed):
    proc = subprocess.run([str(Path(workdir) / "obj/sim"), "+SCN=" + scenario, "+SEED=%d" % seed],
                          capture_output=True, text=True, cwd=workdir, timeout=120)
    if proc.returncode or "END" not in proc.stdout:
        raise RuntimeError("simulation failed for %s:\n%s%s" % (scenario, proc.stdout, proc.stderr))
    return proc.stdout


def case_record(scenario, seed, trace):
    case_id = "%s-s%d" % (scenario, seed)
    failures, violations, facts = judge(case_id, parse(trace))
    sva = sorted({line.split()[1] for line in trace.splitlines() if line.startswith("SVA_FAIL")})
    if failures or sva:
        status = "fail"
    elif violations:
        status = "environment_violation"
    else:
        status = "pass"
    return dict(caseId=case_id, scenario=scenario, seed=seed,
                requirementRefs=SCENARIOS.get(scenario, ["REQ-AWA-004", "REQ-AWA-005"]),
                traceDigest=hashlib.sha256(trace.encode()).hexdigest(), status=status,
                failures=failures, environmentViolations=violations[:20],
                environmentViolationCount=len(violations), svaFailures=sva, facts=facts)


def run_variant(rtl_text, scenarios, seeds=(1, 7)):
    with tempfile.TemporaryDirectory(prefix="sael-axi-oracle-") as workdir:
        ok, log = build(rtl_text, workdir)
        if not ok:
            return None, log
        return [case_record(s, seed, run_case(workdir, s, seed)) for s in scenarios for seed in seeds], log


def digest(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def header(kind, rtl_text):
    return dict(record="run", kind=kind, oracleVersion=ORACLE_VERSION, rtlDigest=digest(rtl_text),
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
    text = RTL.read_text(encoding="utf8")
    records, log = run_variant(text, list(SCENARIOS) + [VIOLATION_SCENARIO])
    if records is None:
        print(log, file=sys.stderr)
        return 2
    with (out / "normal.jsonl").open("w", encoding="utf8") as stream:
        stream.write(json.dumps(header("normal_control", text)) + "\n")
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
        for name, (old, new, intended) in FAULTS.items():
            if text.count(old) != 1:
                raise SystemExit("fixture changed; review fault %r" % name)
            mutant = text.replace(old, new)
            fault_records, log = run_variant(mutant, list(SCENARIOS))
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
