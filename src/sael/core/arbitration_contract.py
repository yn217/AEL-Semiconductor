"""Arbitration analysis rules (docs/43 §9.2). CANDIDATE contract: §9 is an unadopted extension proposal, so this is a
library with no schema/OpenAPI type. The Core decides; the UI must only display these results.

Tri-state: True / False / None (None = unknown, evidence missing). Nothing is inferred: an unspecified policy or
event yields `unknown`, never a guessed priority. A finite trace never proves absence of starvation.
"""

import re

RR_UPDATE = ("present", "accept", "complete")
OWNER_GONE = ("release", "hold")
RR_CONVENTIONS = ("inclusive-wrap", "exclusive-wrap")


def _tri(value, name):
    if value is not None and type(value) is not bool:
        raise ValueError(f"{name} must be True, False or None")
    return value


def eligible(request, permit):
    """eligible = request AND permit; False dominates unknown."""
    request, permit = _tri(request, "request"), _tri(permit, "permit")
    if request is False or permit is False:
        return False
    return None if request is None or permit is None else True


def grant_status(presented, accepted):
    """Grant presentation and acceptance are distinct; acceptance without presentation is inconsistent."""
    presented, accepted = _tri(presented, "presented"), _tri(accepted, "accepted")
    if accepted is True and presented is False:
        return "inconsistent"
    if accepted is True and presented is None:
        return "unknown"
    if accepted is True:
        return "accepted"
    if presented is False:
        return "not_presented"
    if presented is True and accepted is False:
        return "presented_not_accepted"
    return "unknown"


def rr_select(eligibles, pointer, convention=None):
    """Round robin. 'inclusive-wrap' scans from `pointer`, 'exclusive-wrap' from `pointer`+1, both modulo n.
    An undeclared convention or pointer yields unknown. An unknown entry met before the first True makes the
    winner unknown; unknown after it cannot change it. Returns dict(status, winner, order)."""
    n = len(eligibles)
    if n == 0:
        raise ValueError("no requesters")
    if pointer is not None and (type(pointer) is not int or not 0 <= pointer < n):
        raise ValueError("pointer must be an int in range or None")
    if convention is not None and convention not in RR_CONVENTIONS:
        raise ValueError("convention must be one of %s or None" % (RR_CONVENTIONS,))
    if pointer is None or convention is None:
        return dict(status="unknown", winner=None, order=None, reason="pointer or scan start convention unknown")
    start = pointer if convention == "inclusive-wrap" else pointer + 1
    order = [(start + i) % n for i in range(n)]
    for index in order:
        value = _tri(eligibles[index], "eligible")
        if value is True:
            return dict(status="selected", winner=index, order=order)
        if value is None:
            return dict(status="unknown", winner=None, order=order, reason=f"requester {index} eligibility unknown")
    return dict(status="none", winner=None, order=order)


def pointer_next(update_event, winner, n, pointer, present=None, accept=None, complete=None, wrap_declared=False):
    """Pointer after the cycle; next = winner+1, applied only at the declared event. Wrap to 0 after the last
    requester needs wrap_declared=True, otherwise unknown. Returns dict(status, pointer)."""
    if update_event not in RR_UPDATE:
        return dict(status="unknown", pointer=None, reason="update event unspecified")
    event = _tri(dict(present=present, accept=accept, complete=complete)[update_event], update_event)
    if event is None:
        return dict(status="unknown", pointer=None, reason=f"{update_event} event unknown")
    if not event:
        return dict(status="held", pointer=pointer)
    if type(winner) is not int or not 0 <= winner < n:
        raise ValueError("winner out of range")
    if winner + 1 == n and not wrap_declared:
        return dict(status="unknown", pointer=None, reason="wrap-around after last requester unspecified")
    return dict(status="updated", pointer=(winner + 1) % n)


def stall_hold(hold_required, presented, accepted, higher_priority_arrives):
    """While a grant is presented but not accepted, must it stay? Only when the spec declares it."""
    _tri(hold_required, "hold_required")
    _tri(higher_priority_arrives, "higher_priority_arrives")
    if grant_status(presented, accepted) != "presented_not_accepted":
        return dict(status="not_applicable")
    if hold_required is None:
        return dict(status="unknown", reason="hold-during-stall not specified")
    if hold_required or higher_priority_arrives is False:
        return dict(status="hold")
    if higher_priority_arrives is None:
        return dict(status="unknown", reason="higher-priority arrival unknown")
    return dict(status="may_change")


def lock_state(locked, start_seen, end_seen, owner_present, owner_gone_rule):
    """Lock lifecycle. owner_gone_rule is 'release'/'hold'/None (unspecified)."""
    for name, value in (("locked", locked), ("start_seen", start_seen), ("end_seen", end_seen),
                        ("owner_present", owner_present)):
        _tri(value, name)
    if owner_gone_rule is not None and owner_gone_rule not in OWNER_GONE:
        raise ValueError("owner_gone_rule must be 'release', 'hold' or None")
    if end_seen is True and start_seen is False:
        return dict(status="inconsistent", reason="lock end without start")
    if locked is False and start_seen is True:
        if end_seen is True:
            return dict(status="unknown", reason="simultaneous lock start and end ordering unspecified")
        if end_seen is None or owner_present is None:
            return dict(status="unknown", reason="lock start or owner not established")
        if owner_present is False:
            return dict(status="inconsistent", reason="lock start without an owner")
        return dict(status="locked")
    if locked is True and end_seen is True:
        return dict(status="released")
    if locked is True and owner_present is False:
        if owner_gone_rule is None:
            return dict(status="unknown", reason="owner vanished; rule unspecified")
        return dict(status="released" if owner_gone_rule == "release" else "held_without_owner")
    if locked is True:
        if owner_present is True:
            return dict(status="locked")
        return dict(status="unknown", reason="owner presence unknown")
    if locked is False:
        return dict(status="unlocked")
    return dict(status="unknown")


def fairness_verdict(bound, required, confirmed, observed_max_wait=None):
    """Fairness holds only under stated assumptions (e.g. continuous request, downstream progress).
    A finite observation can refute a declared bound but never prove freedom from starvation."""
    if not isinstance(required, (list, tuple)) or not isinstance(confirmed, (list, tuple, set)):
        raise ValueError("assumptions must be lists")
    for name, value in (("bound", bound), ("observed_max_wait", observed_max_wait)):
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError(f"{name} must be a non-negative int or None")
    missing = [a for a in required if a not in confirmed]
    if not required or missing:
        return dict(status="unknown", missing=missing,
                    reason="assumptions missing" if missing else "no assumptions declared")
    if bound is None:
        return dict(status="unknown", missing=[], reason="no bound declared; a finite trace cannot prove it")
    if observed_max_wait is not None and observed_max_wait > bound:
        return dict(status="violated", missing=[])
    return dict(status="not_refuted_in_trace", missing=[], reason="finite trace; not a proof")


def _absent(value):
    if isinstance(value, dict):
        return value.get("state") != "specified"
    return value is None or value == "" or value == UNKNOWN or value == []


def judge_fairness(fairness, finite_run_only=False):
    """docs/43 9.1 Fairness {bound, unit, assumptions, scope}. Never 'proven': at best the declared
    assumptions are taken as given ('assumed_holds'), and a finite run only 'not_refuted_in_trace'."""
    if not isinstance(fairness, dict):
        raise ValueError("fairness must be a dict")
    missing = [k for k in ("bound", "unit", "scope", "assumptions") if _absent(fairness.get(k))]
    if missing:
        return dict(status="unknown", missing=missing, reason="fairness fields or assumptions missing")
    return dict(status="not_refuted_in_trace" if finite_run_only else "assumed_holds", missing=[],
                reason="holds only under the declared assumptions; not a proof")


def classify(item):
    """Distinguish undefined / unjudged / not_applicable (43-AT-03); nothing is merged into pass or fail."""
    if item.get("applicable") is False:
        return dict(status="not_applicable")
    if item.get("defined") is False:
        return dict(status="undefined")
    if item.get("defined") is True and item.get("evaluated") is True:
        return dict(status="judged")
    return dict(status="unjudged")


def current_status(evidence, profile, snapshot):
    """Old evidence is never reported as current (43-AT-05); evidence without profile/snapshot is unknown."""
    if evidence.get("profile") is None or evidence.get("snapshot") is None:
        return "unknown"
    if (evidence["profile"], evidence["snapshot"]) != (profile, snapshot):
        return "stale"
    return evidence.get("status", "unknown")


# --- Trace check against the TENTATIVE fixture rules of docs/43 9.2/9.5 (not product rules; not adopted).
TENTATIVE_BASIS = {
    "ARB-D01": "tentative: search starts at pointer+1 with wrap; first eligible requester is presented",
    "ARB-D02": "tentative: pointer (last accepted requester) changes only at acceptance, not at presentation",
    "ARB-D03": "tentative: a presented grant is held until accepted even when other requests arrive",
    "ARB-D04": "tentative: owner holds the lock until last=1; next grant is presented the cycle after release",
}
_SPEC_PATH = "docs/43-arbitration-contract.md"
_RTL_PATH = "examples/axi_write_arbiter/rtl/axi_write_arbiter.sv"


def _expected_trace(n, pointer, inputs):
    held, owner, out = None, None, []
    for c in inputs:
        released = owner is not None and bool(c.get("last"))
        carried = held is not None
        if owner is None and held is None and c["req"]:
            for k in range(1, n + 1):
                i = (pointer + k) % n
                if c["req"] >> i & 1:
                    held = i
                    break
        out.append({"grant": held, "pointer": pointer, "owner": owner, "carried": carried})
        if held is not None and c["ready"] and owner is None:
            pointer, owner, held = held, held, None
        if released:
            owner = None
    return out


def check_trace(config, inputs, observed):
    """Compare an observed per-cycle trace (grant/pointer/owner) with the tentative rules. Keys absent from
    `observed` are reported as unjudged, never as pass."""
    n, pointer = config.get("requesters"), config.get("pointer")
    if type(n) is not int or n < 1 or type(pointer) is not int or not 0 <= pointer < n:
        raise ValueError("config needs requesters >= 1 and pointer in range")
    if len(inputs) != len(observed):
        raise ValueError("inputs and observed must have the same number of cycles")
    expected = _expected_trace(n, pointer, inputs)
    findings, unjudged = [], []
    for cycle, (exp, obs) in enumerate(zip(expected, observed)):
        for key in ("grant", "pointer", "owner"):
            if key not in obs:
                unjudged.append({"cycle": cycle, "key": key})
            elif obs[key] != exp[key]:
                if key == "pointer":
                    rule = "ARB-D02"
                elif key == "owner" or (exp["grant"] is None and exp["owner"] is not None):
                    rule = "ARB-D04"
                elif exp["carried"]:
                    rule = "ARB-D03"
                else:
                    rule = "ARB-D01"
                finding = {"rule": rule, "cycle": cycle, "key": key, "expected": exp[key],
                           "observed": obs[key], "basis": TENTATIVE_BASIS[rule]}
                findings.append(dict(finding, **locate(finding, config.get("navigation"),
                                                     config.get("snapshot"), config.get("profile"))))
    return {"findings": findings, "unjudged": unjudged, "tentative": True}


def locate(finding, navigation=None, snapshot=None, profile=None):
    """Resolve optional scoped pattern links. RTL anchors remain rule-level only.

    Multiple patterns are returned separately for user selection.
    """
    rule = finding["rule"]
    if rule not in TENTATIVE_BASIS:
        raise ValueError("unknown rule")
    patterns = []
    if (navigation and snapshot and profile and navigation.get("snapshot") == snapshot
            and navigation.get("profile") == profile):
        patterns = list(navigation.get("patternForward", {}).get(rule, []))
    return {"spec_anchor": f"{_SPEC_PATH}#{rule}", "rtl_anchor": f"{_RTL_PATH}#{rule}",
            "pattern_anchor": patterns[0] if len(patterns) == 1 else None, "pattern_anchors": patterns}


def locate_from_anchor(anchor, navigation=None, snapshot=None, profile=None):
    """Reverse navigation: anchor -> rule. Unknown anchors return None."""
    path, _, rule = str(anchor).partition("#")
    if path in (_SPEC_PATH, _RTL_PATH) and rule in TENTATIVE_BASIS:
        return {"rule": rule, "anchor": anchor}
    if (navigation and snapshot and profile and navigation.get("snapshot") == snapshot
            and navigation.get("profile") == profile):
        rules = navigation.get("patternReverse", {}).get(anchor, [])
        if len(rules) == 1 and rules[0] in TENTATIVE_BASIS:
            return {"rule": rules[0], "anchor": anchor}
    return None


# --- Arbitration contract view (docs/43 9.4): requester table, grant/accept timeline, pointer update.
# Derived from spec text; unstated rules are returned as "unknown".
UNKNOWN = "unknown"
IDLE_RULE = "request and state==IDLE"


def _req_body(spec, req_id):
    m = re.search(r"^### %s\b[^\n]*\n(.*?)(?=^#{1,3} |\Z)" % re.escape(req_id), spec, re.S | re.M)
    return m.group(1).strip() if m else None


_NEGATION = ("ない", "ません", "しな", "以外", "除く", "未定", "対象外", "TBD")


def _states(body, phrase):
    """True only when the sentence containing `phrase` states it without negation or exception."""
    if body is None or phrase not in body:
        return False
    for sentence in re.split(r"[。\n]", body):
        if phrase in sentence:
            return not any(word in sentence for word in _NEGATION)
    return False


def build_contract(spec_text, snapshot, profile):
    """Core-side contract: requester conditions, pointer update rule and unknowns."""
    arb = _req_body(spec_text, "REQ-AWA-001")
    fair = _req_body(spec_text, "REQ-AWA-006")
    reset = _req_body(spec_text, "REQ-AWA-007")
    n = re.search(r"(\d+)\s*(?:initiator|requester)", spec_text)
    count = int(n.group(1)) if n and _states(spec_text, n.group(0)) else None
    requesters = [] if count is None else [{"id": "initiator%d" % i, "index": i} for i in range(count)]
    unknowns = []
    if count is None:
        unknowns.append("requester count")
    # Lock, owner-gone handling, the RR start point and the wrap-around after the last requester are not stated.
    unknowns += ["lock rule", "owner vanish handling", "round robin start point on simultaneous request",
                 "pointer wrap-around after last requester"]
    fairness = {"bound": UNKNOWN, "unit": UNKNOWN, "scope": UNKNOWN}
    if fair and "規定しない" in fair:
        fairness["bound"] = "none-specified"
    return {
        "snapshot": snapshot, "profile": profile, "requesters": requesters,
        "eligibility": None if arb is None else {
            "rule": IDLE_RULE if _states(arb, "IDLE時のみ") else UNKNOWN, "anchor": "REQ-AWA-001",
            "text": (arb.splitlines() or [""])[0]},
        "pointerUpdate": None if fair is None else {
            "event": "transaction-complete" if _states(fair, "transaction完了時") else UNKNOWN,
            "formula": "pointerPost = owner + 1" if _states(fair, "完了ownerの次") else UNKNOWN,
            "wrap": UNKNOWN,
            "anchor": "REQ-AWA-006",
            "text": (fair.splitlines() or [""])[0]},
        "pointerReset": 0 if _states(reset, "pointer=0") else UNKNOWN,
        "states": sorted(set(re.findall(r"(?<![A-Za-z0-9_])[A-Z][A-Z_]*[A-Z](?![A-Za-z0-9_])", spec_text))),
        "fairness": fairness, "unknowns": unknowns,
    }


def requester_table(contract, requests, state):
    """Per-requester eligibility. Selection among several is unknown (start point unstated)."""
    n = len(contract["requesters"])
    if len(requests) != n:
        raise ValueError("request vector length %d != requester count %d" % (len(requests), n))
    rule = (contract["eligibility"] or {}).get("rule", UNKNOWN)

    def elig(q):
        request = bool(q) if type(q) is bool or type(q) is int and q in (0, 1) else None
        permit = (state == 'IDLE' if rule == IDLE_RULE and state in contract['states'] else None)
        return eligible(request, permit)

    rows = [{"requester": r["id"], "request": bool(q) if type(q) is bool or type(q) is int and q in (0, 1) else None,
             "eligible": elig(q)}
            for r, q in zip(contract["requesters"], requests)]
    eligible_ids = [r["requester"] for r in rows if r["eligible"] is not False]
    if any(r["eligible"] is None for r in rows):
        sel = UNKNOWN
    elif len(eligible_ids) == 1:
        sel = eligible_ids[0]
    elif not eligible_ids:
        sel = None
    else:
        sel = UNKNOWN
    return {"rows": rows, "selected": sel}


def _pointer_after_complete(contract, owner, n):
    rule = contract["pointerUpdate"]
    if rule is None or UNKNOWN in (rule["event"], rule["formula"]) or not n:
        return UNKNOWN
    if owner + 1 >= n:
        return UNKNOWN
    return owner + 1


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
        if n and kind in ("grant_present", "accept", "complete") and not (type(req) is int and 0 <= req < n):
            issues.append({"cycle": cyc, "issue": "requester %r outside the requester table" % (req,)})
            pointer = UNKNOWN
        elif kind == "reset":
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
            else:
                pointer = _pointer_after_complete(contract, owner, n)
                owner = None
        else:
            issues.append({"cycle": cyc, "issue": "unknown event kind %r" % kind})
        out.append({"cycle": cyc, "kind": kind, "requester": req, "pointerPre": pre,
                    "pointerPost": pointer, "owner": owner, "presented": presented})
    return {"status": "stale" if stale else "current", "events": out, "issues": issues}


def view(spec_text, snapshot, profile, requests=None, state=None, events=None):
    """Read-only payload for the common Viewer: requester table, grant/accept timeline, pointer update rule.
    Judgements stay in the Core; fields that the spec does not state are reported as unknown."""
    contract = build_contract(spec_text, snapshot, profile)
    fairness = judge_fairness(contract["fairness"] | {"assumptions": []})
    return {
        "contract": contract,
        "fairnessJudgment": fairness,
        "requesterTable": None if requests is None else requester_table(contract, requests, state),
        "timeline": timeline(contract, events or [], snapshot, profile),
    }
