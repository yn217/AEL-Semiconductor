"""Independent L2 MSHR oracle derived only from examples/l2_mshr/specs/l2_mshr.md.

State: line -> entry record (waiter FIFO, command-sent flag, phase). No CAM or
priority-encoder structure of the RTL is reused. Expected acceptance is computed from the
pre state; the ledger is updated with the expected result, never with what the DUT reported.
status is pass/fail; environment violations are a separate axis.
"""
N_ENTRIES = 4
WAITERS = 2


def line_of(addr):
    return addr >> 6


def bank_of(line):
    return line & 1


UNOBSERVED = object()


class Oracle:
    def __init__(self, case_id=""):
        self.case_id = case_id
        self.entries = {}
        self.results = []
        self.held = {"mem": None, "resp": None}
        self.after_reset = False

    def reset(self):
        self.entries = {}
        self.held = {"mem": None, "resp": None}

    def _res(self, cycle, checkpoint, refs, expected, actual, env=False, kind=None):
        if actual is UNOBSERVED:
            status, reason, actual = "unknown", "not observed in trace", None
        else:
            status = "pass" if expected == actual else "fail"
            reason = "" if status == "pass" else f"expected {expected!r}, actual {actual!r}"
        self.results.append({"caseId": self.case_id, "cycle": cycle, "checkpointId": checkpoint,
                             "requirementRefs": refs, "expected": expected, "actual": actual,
                             "status": status, "reason": reason, "eventRef": f"trace:{cycle}",
                             "environmentViolation": env, "violationKind": kind})

    def _outputs(self, cycle, ev):
        """Optional mem_out (entry, line, ready) and resp_out (id, tag, ready) of the sample."""
        mem, resp = ev["mem_out"], ev["resp_out"]
        if self.after_reset:
            self._res(cycle, "reset_quiet", ["REQ-MSHR-007"], True, mem is None and resp is None)
        self.after_reset = False
        for key, checkpoint, refs, out in (("mem", "mem_hold", ["REQ-MSHR-004"], mem),
                                           ("resp", "resp_hold", ["REQ-MSHR-005"], resp)):
            if self.held[key] is not None:
                self._res(cycle, checkpoint, refs, self.held[key], out[:2] if out else None)
            self.held[key] = out[:2] if out and not out[2] else None

    def step(self, cycle, ev):
        """ev: rst_n, req (id, addr)|None, req_ready, mem_hs line|None, refill line|None,
        refill_violation, resp_hs (id, line)|None, and optionally mem_out / resp_out (see _outputs)."""
        if not ev["rst_n"]:
            self.reset()
            self.after_reset = True
            return
        if "mem_out" in ev:
            self._outputs(cycle, ev)
        else:
            for key, checkpoint, refs in (("mem", "mem_hold", ["REQ-MSHR-004"]),
                                          ("resp", "resp_hold", ["REQ-MSHR-005"])):
                if self.held[key] is not None:
                    self._res(cycle, checkpoint, refs, self.held[key], UNOBSERVED)
        pre = {k: dict(v, waiters=list(v["waiters"])) for k, v in self.entries.items()}
        # Check offered payloads even under backpressure, before any edge updates.
        mem_out, resp_out = ev.get("mem_out"), ev.get("resp_out")
        if mem_out is not None:
            entry = pre.get(mem_out[1])
            eligible = entry is not None and entry["phase"] == "WAIT_REFILL" and not entry["sent"]
            self._res(cycle, "mem_offer", ["REQ-MSHR-004"], True, eligible)
        if resp_out is not None:
            rid, line, _ready = resp_out
            entry = pre.get(line)
            eligible = (entry is not None and entry["phase"] == "RESPOND"
                        and entry["next"] < len(entry["waiters"]) and entry["waiters"][entry["next"]] == rid)
            self._res(cycle, "resp_offer", ["REQ-MSHR-005"], True, eligible)
        action = None
        if ev.get("req"):
            ln = line_of(ev["req"][1])
            if ln in pre:
                if pre[ln]["phase"] == "WAIT_REFILL" and len(pre[ln]["waiters"]) < WAITERS:
                    action = "merge"
            elif len(pre) < N_ENTRIES:
                action = "alloc"
            self._res(cycle, "req_ready", ["REQ-MSHR-001", "REQ-MSHR-002", "REQ-MSHR-003"],
                      action is not None, bool(ev["req_ready"]))
        if ev.get("mem_hs") is not None:
            ln = ev["mem_hs"]
            ok = ln in pre and pre[ln]["phase"] == "WAIT_REFILL" and not pre[ln]["sent"]
            self._res(cycle, "mem_cmd_once", ["REQ-MSHR-004"], True, ok)
            if "mem_bank" in ev:
                self._res(cycle, "mem_bank", ["REQ-MSHR-001", "REQ-MSHR-004"], bank_of(ln), ev["mem_bank"])
        refill_ok = False
        if ev.get("refill") is not None:
            ln = ev["refill"]
            refill_ok = ln in pre and pre[ln]["phase"] == "WAIT_REFILL" and pre[ln]["sent"]
            if not refill_ok:
                kind = "duplicate_refill" if ln in pre and pre[ln]["phase"] == "RESPOND" else "unknown_entry"
                self._res(cycle, "refill_violation", ["REQ-MSHR-004"], True,
                          bool(ev.get("refill_violation")), env=True, kind=kind)
        freed = None
        if ev.get("resp_hs") is not None:
            rid, ln = ev["resp_hs"]
            e = pre.get(ln)
            ok = (e is not None and e["phase"] == "RESPOND" and e["next"] < len(e["waiters"])
                  and e["waiters"][e["next"]] == rid)
            self._res(cycle, "resp_fifo", ["REQ-MSHR-005"], True, ok)
            if ok:
                self.entries[ln]["next"] += 1
                if self.entries[ln]["next"] == len(e["waiters"]):
                    freed = ln
        if ev.get("mem_hs") is not None and ev["mem_hs"] in self.entries:
            self.entries[ev["mem_hs"]]["sent"] = True
        if action == "alloc":
            self.entries[line_of(ev["req"][1])] = {"phase": "WAIT_REFILL", "waiters": [ev["req"][0]],
                                                   "sent": False, "next": 0}
        elif action == "merge":
            self.entries[line_of(ev["req"][1])]["waiters"].append(ev["req"][0])
        if refill_ok:
            self.entries[ev["refill"]]["phase"] = "RESPOND"
        if freed is not None:
            del self.entries[freed]

    def failures(self):
        return [r for r in self.results if r["status"] == "fail"]
