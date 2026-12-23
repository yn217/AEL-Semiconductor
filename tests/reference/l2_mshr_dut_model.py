"""Behavioural stand-in for the L2 MSHR DUT with switchable faults (no RTL simulator here).

Entry-array style model, structurally unlike the oracle. It is NOT the RTL: these faults only
show that the oracle kills them. RTL fault runs stay in test_l2_mshr_rtl.py.
"""
from l2_mshr_oracle import N_ENTRIES, WAITERS, line_of, bank_of


class Dut:
    def __init__(self, fault=None):
        self.fault = fault
        self.ent = [None] * N_ENTRIES

    def step(self, ev):
        f = self.fault
        out = {"req_ready": False, "mem_hs": None, "resp_hs": None, "refill_violation": False}
        if not ev["rst_n"]:
            self.ent = [None] * N_ENTRIES
            return out
        pre = [dict(e, w=list(e["w"])) if e else None for e in self.ent]
        act = None
        if ev.get("req"):
            ln = line_of(ev["req"][1])
            if f == "bank_match":
                match = lambda e: e and bank_of(e["line"]) == bank_of(ln)
            else:
                match = lambda e: e and e["line"] == ln
            hit = next((i for i, e in enumerate(pre) if match(e)), None)
            free = next((i for i, e in enumerate(pre) if e is None), None)
            if hit is not None:
                phase_ok = pre[hit]["phase"] == "WAIT_REFILL" or f == "merge_respond"
                if phase_ok and len(pre[hit]["w"]) < WAITERS:
                    act = ("merge", hit)
                elif f == "waiter_full_alloc" and free is not None:
                    act = ("alloc", free)
            elif free is not None:
                act = ("alloc", free)
            out["req_ready"] = act is not None
        for i, e in enumerate(pre):
            if e and e["phase"] == "WAIT_REFILL" and (not e["sent"] or f == "resend"):
                if ev["mem_ready"]:
                    out["mem_hs"] = e["line"]
                    self.ent[i]["sent"] = True
                break
        if ev.get("refill") is not None:
            tgt = next((i for i, e in enumerate(pre) if e and e["line"] == ev["refill"]), None)
            if tgt is not None and pre[tgt]["phase"] == "WAIT_REFILL" and pre[tgt]["sent"]:
                self.ent[tgt]["phase"] = "RESPOND"
            elif f != "violation_unflagged":
                out["refill_violation"] = True
        for i, e in enumerate(pre):
            if e and e["phase"] == "RESPOND":
                if ev["resp_ready"]:
                    idx = e["idx"]
                    rid = e["w"][-1] if f == "wrong_id" else e["w"][idx]
                    out["resp_hs"] = (rid, e["line"])
                    self.ent[i]["idx"] += 1
                    if idx + 1 == len(e["w"]) or f == "early_free":
                        self.ent[i] = None
                break
        if act:
            kind, i = act
            rid, addr = ev["req"]
            if kind == "alloc":
                self.ent[i] = {"line": line_of(addr), "phase": "WAIT_REFILL", "w": [rid],
                               "sent": False, "idx": 0}
            elif not (f == "merge_lost" and ev.get("refill") == pre[i]["line"]):
                self.ent[i]["w"].append(rid)
        return out
