"""Independent async FIFO oracle (REM-036), derived from specs/async_fifo.md only.

The oracle consumes edge-sampled traces and never reads RTL internals. A trace
event is a dict sampled just before the clock edge it describes:
  {"t": int, "d": "x", "level": 0|1}                       common reset (arst_n)
  {"t": t, "d": "w", "en", "data", "ready", "full", "accept", "gray"}
  {"t": t, "d": "r", "en", "ready", "empty", "accept", "valid", "rdata", "gray"}
Events at the same t are judged against one shared pre-state (REQ-AF-005).
Status per finding: pass / fail / unknown / not_run. Environment violations are unknown
with environmentViolation set (never PASS by omission).

REFERENCE_DUT below is a spec-derived behavioural model used only to produce
traces for the normal control and the fault controls. It is NOT the RTL; the
RTL was not simulated here (Verilator is unavailable).
"""
import hashlib
import sys
from collections import deque
from pathlib import Path

DEPTH = 8
DATA_WIDTH = 32
MOD = 2 * DEPTH
ORACLE_VERSION = "async-fifo-oracle/1"
PROFILE_ID = "async_fifo_depth8"
STATUS_RANK = {"pass": 0, "not_run": 1, "unknown": 2, "fail": 3}
CONTRACT_OBSERVATION = "docs/ip-independent-oracle-contract.md#2"
SPEC_PATH = Path(__file__).resolve().parents[2] / "examples/async_fifo/specs/async_fifo.md"
SPEC_DIGEST = hashlib.sha256(SPEC_PATH.read_bytes()).hexdigest()


def gray(b):
    return b ^ (b >> 1)


class Oracle:
    def __init__(self, case_id="", source_digest="", fixture_id="", assumptions=()):
        self.queue = deque()
        self.nw = self.nr = 0           # accepted counts since last reset
        self.in_reset = False
        self.resp = None                # expected (valid, data) for next read edge
        self.last_rdata = None
        self.header = {"fixtureId": fixture_id, "sourceDigest": source_digest, "profileId": PROFILE_ID,
                       "oracleVersion": ORACLE_VERSION, "caseId": case_id,
                       "initialState": "unobserved", "assumptions": list(assumptions)}
        self.findings = []              # OracleResult dicts that are not pass
        self.results = []               # one OracleResult per checkpoint (event tick)
        self.index = None               # trace index of the sample being judged
        self.domain = None              # "w" or "r" while judging one domain's edge
        self.checked = {"FW": 0, "FR": 0, "reset": 0, "max_occupancy": 0,
                        "empty_read_attempts": 0, "wraps": 0, "reset_with_data": 0,
                        "full_write_attempts": 0}

    def _add(self, status, req, reason, t, expected=None, actual=None, environment=False):
        self.findings.append({**self.header, "checkpointId": f"t={t}", "requirementRefs": [req],
                              "expected": expected, "actual": actual, "status": status,
                              "environmentViolation": environment,
                              "reason": reason, "eventRef": {"index": self.index, "domain": self.domain}})

    def _env(self, req, reason, t):
        self._add("unknown", req, reason, t, environment=True)

    def _checkpoint(self, index, t, start):
        found = self.findings[start:]
        status = max((f["status"] for f in found), key=STATUS_RANK.get, default="pass")
        self.results.append({**self.header, "checkpointId": f"t={t}",
                             "requirementRefs": sorted({r for f in found for r in f["requirementRefs"]}),
                             "expected": None, "actual": None, "status": status,
                             "environmentViolation": any(f["environmentViolation"] for f in found),
                             "reason": "; ".join(f["reason"] for f in found) or "all checks passed",
                             "eventRef": {"index": index, "domain": None}})

    def run(self, events):
        # A malformed or reordered trace cannot establish queue ordering.
        previous = None
        fields = {"x": ("level",), "w": ("en", "ready", "full", "accept"),
                  "r": ("en", "ready", "empty", "accept", "valid")}
        for idx, event in enumerate(events):
            self.index = idx
            if not isinstance(event, dict) or event.get("d") not in fields or type(event.get("t")) is not int or event["t"] < 0:
                self._add("unknown", "REQ-AF-005", "invalid trace event", None)
                return self.findings
            d, t = event["d"], event["t"]
            numeric = ("data", "gray") if d == "w" else ("rdata", "gray") if d == "r" else ()
            if (previous is not None and t < previous or
                    any(type(event.get(k)) is not int or event[k] not in (0, 1) for k in fields[d]) or
                    any(type(event.get(k)) is not int or not 0 <= event[k] <
                        (MOD if k == "gray" else 1 << DATA_WIDTH) for k in numeric) or
                    ("probe" in event and (type(event["probe"]) is not int or event["probe"] not in (0, 1))) or
                    (d in ('w', 'r') and (type(event.get("peerReady")) is not int or event["peerReady"] not in (0, 1)))):
                self._add("unknown", "REQ-AF-005", "invalid or unordered trace sample", t)
                return self.findings
            previous = t
        self.index, self.domain = 0, None
        if not events:
            self._add("unknown", CONTRACT_OBSERVATION, "no events observed", None)
        elif events[0]["d"] == "x" and events[0]["level"] == 0:
            self.header["initialState"] = "reset_prefix"
        else:
            self._add("unknown", "REQ-AF-006", "initial reset not observed", events[0]["t"])
        i = 0
        while i < len(events):
            j = i
            while j < len(events) and events[j]["t"] == events[i]["t"]:
                j += 1
            group = events[i:j]
            start = len(self.findings)
            self.index, self.domain = i, None
            if any(sum(e["d"] == d for e in group) > 1 for d in ("w", "r", "x")):
                self._env("REQ-AF-005", "duplicate domain edge at the same tick", group[0]["t"])
            else:
                resets = [e for e in group if e["d"] == "x"]
                if resets and len(group) > 1:
                    self._env("REQ-AF-006", "reset and edge at the same tick is not defined", group[0]["t"])
                for e in resets:
                    self._reset(e)
                if not resets:
                    self._edges(group)
            self._checkpoint(i, group[0]["t"], start)
            i = j
        if self.resp is not None and self.resp[0]:
            self.domain = 'r'
            self._add('unknown', 'REQ-AF-005', 'final accepted read response not observed', events[-1]['t'])
            self.domain = None
        return self.findings

    def _reset(self, e):
        self.in_reset = e["level"] == 0
        if self.in_reset:
            if self.queue:
                self.checked["reset_with_data"] += 1
            self.queue.clear()
            self.nw = self.nr = 0
            self.resp = (0, None)
            self.last_rdata = None
            self.checked["reset"] += 1

    def _edges(self, group):
        t = group[0]["t"]
        pre_len = len(self.queue)
        pre_head = self.queue[0] if self.queue else None
        pre_nw, pre_nr = self.nw, self.nr
        w = next((e for e in group if e["d"] == "w"), None)
        r = next((e for e in group if e["d"] == "r"), None)
        both_ready = bool(w and r and w["ready"] and r["ready"])
        pops, pushes = 0, []
        if w:
            self.checked["FW"] += 1
            self.domain = "w"
            self._write(w, t, pre_len, pre_nw, both_ready)
            if w["ready"] and w["en"] and not w["full"]:
                pushes.append(w["data"])
        if r:
            self.checked["FR"] += 1
            self.domain = "r"
            expected_accept = bool(r["ready"] and r["en"] and not r["empty"])
            self._read(r, t, pre_len, pre_head, pre_nr, expected_accept)
            if expected_accept:
                pops = 1
        # shared-pre update: pop the pre head, push to the tail
        if pops and pre_len:
            self.queue.popleft()
            self.nr += 1
        elif pops:
            self.nr += 1
        for d in pushes:
            self.queue.append(d)
            self.nw += 1
            self.checked["wraps"] = max(self.checked["wraps"], self.nw // MOD)
        c = self.checked
        c["max_occupancy"] = max(c["max_occupancy"], len(self.queue))
        if r and r["en"] and r["ready"] and pre_len == 0:
            c["empty_read_attempts"] += 1
        if w and w["en"] and w["ready"] and pre_len >= DEPTH:
            c["full_write_attempts"] += 1

    def _write(self, e, t, pre_len, pre_nw, both_ready):
        if e["en"] and e.get("peerReady") == 0 and not e.get("probe"):
            self._env("REQ-AF-006", "wr_en before read domain ready", t)
        if self.in_reset and (e["ready"] or e["accept"]):
            self._add("fail", "REQ-AF-006", "write ready/accept during reset", t)
        if e["en"] and not e["ready"] and not e.get("probe"):
            self._env("REQ-AF-006", "wr_en before w_ready", t)
        local = e["ready"] and e["en"] and not e["full"]
        if e["accept"] != int(local):
            self._add("fail", "REQ-AF-001",
                      f"wr_accept={e['accept']} but ready&&en&&!full={int(local)}", t,
                      expected=int(local), actual=e["accept"])
        if e["accept"] and (pre_len >= DEPTH or not e["ready"]):
            self._add("fail", "REQ-AF-004", "overflow: write accepted with pre occupancy DEPTH"
                      if e["ready"] else "write accepted while not ready", t)
        if pre_len >= DEPTH and not e["full"] and e["ready"]:
            self._add("fail", "REQ-AF-004", "full flag low with occupancy DEPTH", t)
        if e["ready"] and e["gray"] != gray(pre_nw % MOD):
            self._add("fail", "REQ-AF-002",
                      f"write gray {e['gray']} != gray({pre_nw % MOD})", t,
                      expected=gray(pre_nw % MOD), actual=e["gray"])

    def _read(self, e, t, pre_len, pre_head, pre_nr, expected_accept):
        if e["en"] and e.get("peerReady") == 0 and not e.get("probe"):
            self._env("REQ-AF-006", "rd_en before write domain ready", t)
        if self.in_reset and (e["ready"] or e["accept"]):
            self._add("fail", "REQ-AF-006", "read ready/accept during reset", t)
        if not e["ready"] and e["valid"]:
            self._add("fail", "REQ-AF-006", "read valid before reset release", t)
        if e["en"] and not e["ready"] and not e.get("probe"):
            self._env("REQ-AF-006", "rd_en before r_ready", t)
        local = e["ready"] and e["en"] and not e["empty"]
        if e["accept"] != int(local):
            self._add("fail", "REQ-AF-001",
                      f"rd_accept={e['accept']} but ready&&en&&!empty={int(local)}", t,
                      expected=int(local), actual=e["accept"])
        if e["accept"] and (pre_len == 0 or not e["ready"]):
            self._add("fail", "REQ-AF-004", "underflow: read accepted with pre queue empty"
                      if e["ready"] else "read accepted while not ready", t)
        if pre_len == 0 and not e["empty"] and e["ready"]:
            self._add("fail", "REQ-AF-004", "empty flag low with empty queue", t)
        if e["ready"] and e["gray"] != gray(pre_nr % MOD):
            self._add("fail", "REQ-AF-002",
                      f"read gray {e['gray']} != gray({pre_nr % MOD})", t,
                      expected=gray(pre_nr % MOD), actual=e["gray"])
        # registered response of the previous read edge
        if self.resp is not None and e["ready"]:
            exp_valid, exp_data = self.resp
            if e["valid"] != exp_valid:
                self._add("fail", "REQ-AF-005", f"rd_valid={e['valid']} expected {exp_valid}", t,
                          expected=exp_valid, actual=e["valid"])
            elif exp_valid and e["rdata"] != exp_data:
                self._add("fail", "REQ-AF-005",
                          f"order/data: rd_data={e['rdata']} expected {exp_data}", t,
                          expected=exp_data, actual=e["rdata"])
            elif not exp_valid and self.last_rdata is not None and e["rdata"] != self.last_rdata:
                self._add("fail", "REQ-AF-005", "rd_data not held without accepted read", t)
            if e["valid"] == exp_valid and exp_valid:
                self.last_rdata = exp_data
        elif self.resp is None and e["ready"]:
            self._add("unknown", "REQ-AF-005", "response before any observed state", t)
        if e["ready"]:
            self.resp = (1, pre_head) if (expected_accept and pre_len) else (0, None)
        else:
            self.resp = (0, None)

    def verdict(self):
        if any(f["status"] == "fail" for f in self.findings):
            return "fail"
        if self.findings or not (self.checked["FW"] and self.checked["FR"]):
            return "unknown"
        return "pass"


def detects(finding, req, domain):
    return (finding["status"] == "fail" and finding["requirementRefs"] == [req]
            and finding["eventRef"]["domain"] == domain)


# ---------------- reference DUT (spec-derived behavioural model) ----------------
class RefDut:
    def __init__(self, fault=None):
        self.fault = fault
        self.arst_clear()

    def arst_clear(self):
        self.wbin = self.rbin = 0
        self.wgray = self.rgray = 0
        self.wq = [0, 0]
        self.rq = [0, 0]
        self.wrs = [0, 0]
        self.rrs = [0, 0]
        self.mem = [0] * DEPTH
        self.valid = 0
        self.rdata = 0

    def reset_assert(self):
        keep_mem = self.mem
        self.arst_clear()
        self.mem = keep_mem

    @property
    def w_ready(self):
        return self.wrs[1]

    @property
    def r_ready(self):
        return self.rrs[1]


def simulate(stim, fault=None):
    """stim: dict with wperiod, rperiod, woff, roff, horizon, wen(i), ren(i), resets=[(assert_t, release_t)]."""
    dut = RefDut(fault)
    events, edges = [], []
    # Continue clocks with traffic disabled to observe the last read response.
    drain_horizon = stim['horizon'] + 2 * max(stim['wperiod'], stim['rperiod'])
    for k in range(drain_horizon // stim["wperiod"] + 1):
        edges.append((stim["woff"] + k * stim["wperiod"], "w", k))
    for k in range(drain_horizon // stim["rperiod"] + 1):
        edges.append((stim["roff"] + k * stim["rperiod"], "r", k))
    for a, b in stim.get("resets", []):
        edges.append((a, "xa", 0))
        edges.append((b, "xd", 0))
    edges.sort(key=lambda e: (e[0], e[1]))
    in_reset = False
    env_go = False
    probe = stim.get("probe_early", False)
    i = 0
    while i < len(edges):
        j = i
        while j < len(edges) and edges[j][0] == edges[i][0]:
            j += 1
        grp = edges[i:j]
        t = grp[0][0]
        pre = dict(wbin=dut.wbin, rbin=dut.rbin, wgray=dut.wgray, rgray=dut.rgray,
                   wq=list(dut.wq), rq=list(dut.rq), wrs=list(dut.wrs), rrs=list(dut.rrs),
                   valid=dut.valid, rdata=dut.rdata)
        for _, kind, _k in grp:
            if kind == "xa":
                in_reset = True
                env_go = False
                events.append({"t": t, "d": "x", "level": 0})
                dut.reset_assert()
                if fault == "reset_keeps_pointers":
                    dut.wbin, dut.wgray = pre["wbin"], pre["wgray"]
                    dut.rbin, dut.rgray = pre["rbin"], pre["rgray"]
            elif kind == "xd":
                in_reset = False
                events.append({"t": t, "d": "x", "level": 1})
        if in_reset or any(g[1] in ("xa", "xd") for g in grp):
            i = j
            continue
        wacc = racc = 0
        for _, kind, k in grp:
            if kind == "w":
                en = t <= stim['horizon'] and stim["wen"](k, t) and (env_go or probe)
                ready = pre["wrs"][1]
                wq1 = pre["wq"][1]
                full = 0 if fault == "no_full" else int(
                    pre["wgray"] == (wq1 ^ 0b1100))
                acc = int(ready and en and not full) if fault != "write_ignores_ready" \
                    else int(en and not full)
                data = (t * 7 + k) & 0xFFFFFFFF
                events.append({"t": t, "d": "w", "en": int(en), "data": data, "ready": ready,
                               "peerReady": pre["rrs"][1], "full": full, "accept": acc, "gray": pre["wgray"],
                               "probe": int(probe and not env_go)})
                wacc = acc
                wdata = data
            elif kind == "r":
                en = t <= stim['horizon'] and stim["ren"](k, t) and (env_go or probe)
                ready = pre["rrs"][1]
                empty = 0 if fault == "no_empty" else int(pre["rgray"] == pre["rq"][1])
                acc = int(ready and en and not empty)
                events.append({"t": t, "d": "r", "en": int(en), "ready": ready, "empty": empty,
                               "peerReady": pre["wrs"][1], "accept": acc, "valid": pre["valid"], "rdata": pre["rdata"],
                               "gray": pre["rgray"], "probe": int(probe and not env_go)})
                racc = acc
        if pre["wrs"][1] and pre["rrs"][1]:
            env_go = True
        # state update from pre-state (same-tick edges see the same pre state)
        for _, kind, k in grp:
            if kind == "w":
                dut.wrs = [1, 1] if False else [pre["wrs"][0] and 1 or 1, pre["wrs"][0]] \
                    if False else [1, pre["wrs"][0]]
                dut.wq = [pre["rgray"] if False else dut.rgray, pre["wq"][0]]
                if wacc:
                    dut.mem[pre["wbin"] % DEPTH] = wdata
                    dut.wbin = (pre["wbin"] + 1) % MOD
                    dut.wgray = dut.wbin if fault == "binary_gray" else gray(dut.wbin)
            elif kind == "r":
                dut.rrs = [1, pre["rrs"][0]]
                dut.rq = [pre["wgray"], pre["rq"][0]]
                dut.valid = racc
                if racc:
                    idx = pre["rbin"] % DEPTH
                    if fault == "lifo":
                        idx = (pre["wbin"] - 1) % DEPTH
                    dut.rdata = dut.mem[idx] if fault != "corrupt_data" else dut.mem[idx] ^ 1
                    dut.rbin = (pre["rbin"] + 1) % MOD
                    dut.rgray = gray(dut.rbin)
                elif fault == "valid_stuck":
                    dut.valid = pre["valid"]
        i = j
    return events


def _always(v):
    return lambda k, t: v


def scenarios():
    def burst(lo, hi):
        return lambda k, t: lo <= k < hi

    base = dict(woff=1, roff=2, horizon=900, resets=[(0.5, 10.5)])
    return {
        "VP-AF-01 write fast, read slow": dict(base, wperiod=5, rperiod=13,
                                              wen=_always(1), ren=_always(1)),
        "VP-AF-02 read fast, write slow": dict(base, wperiod=13, rperiod=5,
                                              wen=_always(1), ren=_always(1)),
        "VP-AF-03 non-integer ratio, wrap": dict(base, wperiod=7, rperiod=11,
                                                wen=lambda k, t: k % 3 != 0,
                                                ren=lambda k, t: k % 4 != 1),
        "VP-AF-04 read stop, full, resume": dict(base, wperiod=5, rperiod=9,
                                                wen=_always(1), ren=lambda k, t: not 5 <= k < 60),
        "VP-AF-05 write stop, empty, resume": dict(base, wperiod=9, rperiod=5,
                                                  wen=lambda k, t: not 5 <= k < 60,
                                                  ren=_always(1)),
        "VP-AF-06 reset mid-fill, skewed release": dict(
            base, wperiod=6, rperiod=17, wen=_always(1), ren=lambda k, t: k % 5 == 0 or t > 400,
            resets=[(0.5, 20.5), (160.5, 200.5)], probe_early=True),
    }


def _norm(stim):
    s = dict(stim)
    s["resets"] = [(int(a * 2), int(b * 2)) for a, b in s.get("resets", [])]
    for key in ("woff", "roff", "wperiod", "rperiod", "horizon"):
        s[key] *= 2
    return s


FAULTS = {  # fault -> (requirement, domain) the fault must be detected as
    "no_full": ("REQ-AF-004", "w"),
    "no_empty": ("REQ-AF-004", "r"),
    "binary_gray": ("REQ-AF-002", "w"),
    "lifo": ("REQ-AF-005", "r"),
    "corrupt_data": ("REQ-AF-005", "r"),
    "valid_stuck": ("REQ-AF-005", "r"),
    "write_ignores_ready": ("REQ-AF-001", "w"),
    "reset_keeps_pointers": ("REQ-AF-002", "w"),
}


def evaluate(events, case_id="", source_digest="", fixture_id="", assumptions=()):
    o = Oracle(case_id, source_digest, fixture_id, assumptions)
    o.run(events)
    return o


def main(outdir):
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    normal, faults = [], []
    ok = True
    for name, stim in scenarios().items():
        o = evaluate(simulate(_norm(stim)), name, SPEC_DIGEST)
        verdict = o.verdict()
        normal.append(f"{name}: verdict={verdict} FW={o.checked['FW']} FR={o.checked['FR']} "
                      f"findings={len(o.findings)} {[f['reason'] for f in o.findings[:2]]}")
        # An unknown or one-sided trace is not a successful normal control.
        ok &= verdict == "pass"
    (out / "normal_control.log").write_text("\n".join(normal) + "\n", encoding="utf8")
    for fault, (req, domain) in FAULTS.items():
        killed = []
        for name, stim in scenarios().items():
            o = evaluate(simulate(_norm(stim), fault), f"{name} / {fault}", SPEC_DIGEST)
            hit = [f for f in o.findings if detects(f, req, domain)]
            if hit:
                killed.append(f"{name} -> {hit[0]['reason']}")
        faults.append(f"{fault} expects {req} at {domain}: {'KILLED' if killed else 'SURVIVED'} "
                      f"by {len(killed)} scenario(s)")
        faults.extend("    " + k for k in killed[:2])
        ok &= bool(killed)
    (out / "fault_control.log").write_text("\n".join(faults) + "\n", encoding="utf8")
    print("\n".join(normal + faults))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "async_fifo_oracle_logs"))
