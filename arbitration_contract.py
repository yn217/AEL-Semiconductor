"""Arbitration contract view (docs/43 9.4): requester table, grant/accept timeline, pointer update.

Everything is derived from the spec text; rules the spec does not state are
returned as "unknown" and never filled in from the RTL.
"""
import re

UNKNOWN = "unknown"


def _req_body(spec, req_id):
    m = re.search(r"^### %s\b[^\n]*\n(.*?)(?=^#{1,3} |\Z)" % re.escape(req_id), spec, re.S | re.M)
    return m.group(1).strip() if m else None


def build_contract(spec_text, snapshot, profile):
    """Core-side contract: requester conditions, pointer update rule and unknowns."""
    arb = _req_body(spec_text, "REQ-AWA-001")
    fair = _req_body(spec_text, "REQ-AWA-006")
    reset = _req_body(spec_text, "REQ-AWA-007")
    n = re.search(r"(\d+)\s*initiator", spec_text)
    count = int(n.group(1)) if n else None
    requesters = [] if count is None else [{"id": "initiator%d" % i, "index": i} for i in range(count)]
    unknowns = []
    if count is None:
        unknowns.append("requester count")
    # Lock, owner-gone handling and an explicit RR start point are not stated.
    unknowns += ["lock rule", "owner vanish handling", "round robin start point on simultaneous request"]
    fairness = {"bound": UNKNOWN, "unit": UNKNOWN, "scope": "assumption-bound"}
    if fair and "規定しない" in fair:
        fairness["bound"] = "none-specified"
    return {
        "snapshot": snapshot, "profile": profile, "requesters": requesters,
        "eligibility": None if arb is None else {
            "rule": "request and state==IDLE", "anchor": "REQ-AWA-001", "text": arb.splitlines()[0]},
        "pointerUpdate": None if fair is None else {
            "event": "transaction-complete", "formula": "pointerPost = (owner + 1) mod N",
            "anchor": "REQ-AWA-006"},
        "pointerReset": 0 if reset and "pointer=0" in reset else UNKNOWN,
        "fairness": fairness, "unknowns": unknowns,
    }


def requester_table(contract, requests, state):
    """Per-requester eligibility. Selection among several is unknown (start point unstated)."""
    n = len(contract["requesters"])
    if len(requests) != n:
        raise ValueError("request vector length %d != requester count %d" % (len(requests), n))
    rows = [{"requester": r["id"], "request": bool(q), "eligible": bool(q) and state == "IDLE"}
            for r, q in zip(contract["requesters"], requests)]
    eligible = [r["requester"] for r in rows if r["eligible"]]
    if len(eligible) == 1:
        sel = eligible[0]
    elif not eligible:
        sel = None
    else:
        sel = UNKNOWN
    return {"rows": rows, "selected": sel}


def timeline(contract, events, snapshot=None, profile=None):
    """Grant presentation / acceptance / pointer history; presentation != acceptance."""
    stale = (snapshot is not None and snapshot != contract["snapshot"]) or \
            (profile is not None and profile != contract["profile"])
    n = len(contract["requesters"])
    pointer = contract["pointerReset"]
    owner = None
    presented = None
    out, issues = [], []
    for e in events:
        kind, req, cyc = e["kind"], e.get("requester"), e["cycle"]
        pre = pointer
        if kind == "reset":
            pointer, owner, presented = contract["pointerReset"], None, None
        elif kind == "grant_present":
            if owner is not None:
                issues.append({"cycle": cyc, "issue": "grant presented while owner held"})
            presented = req
        elif kind == "accept":
            if presented != req:
                issues.append({"cycle": cyc, "issue": "accept without matching grant presentation"})
            else:
                owner, presented = req, None
        elif kind == "complete":
            if owner is None or owner != req:
                issues.append({"cycle": cyc, "issue": "complete by non-owner"})
            elif contract["pointerUpdate"] and pointer != UNKNOWN and n:
                pointer = (owner + 1) % n
                owner = None
        else:
            issues.append({"cycle": cyc, "issue": "unknown event kind %r" % kind})
        out.append({"cycle": cyc, "kind": kind, "requester": req, "pointerPre": pre,
                    "pointerPost": pointer, "owner": owner})
    return {"status": "stale" if stale else "current", "events": out, "issues": issues}
