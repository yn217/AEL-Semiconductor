"""Combination candidates for the power contract (docs/47 section 9.3).

Candidates are registered for review, not verdicts. Missing basis stays
`unknown`; `not_applicable` needs an explicit, anchored exclusion; nothing
is filled in from generic power-sequencing conventions.
"""
from decision_table import _unique

STATE_KINDS = ("on", "off", "retention", "transition")
CATEGORIES = ("state", "request_x_power_down", "wake_x_reset", "save_x_write",
              "restore_x_accept", "isolation_x_boundary_output")
MAX_CANDIDATES = 100000


def _candidate(domain, category, key, refs, status, **extra):
    return dict(id=f"PWRX:{domain}:{category}:{key}", domainId=domain, category=category,
                refs=refs, status=status, obligationRefs=[], **extra)


def _exclusions(contract):
    result = {}
    for item in contract.get("exclusions", []):
        if not str(item.get("reason", "")).strip() or not item.get("anchorRefs"):
            raise ValueError("Exclusion requires a reason and source anchors")
        if item["category"] not in CATEGORIES:
            raise ValueError("Unknown exclusion category")
        result[(item["domainId"], item["category"])] = item
    return result


def _known(value):
    """A fact recorded as {"status": "unknown"} is treated as absent."""
    if isinstance(value, dict) and value.get("status") == "unknown":
        return None
    return value


def _operand(domain, name):
    """Return (values, problem). Absent is undefined; an empty list is not a basis."""
    ops = domain.get("operations", {})
    if name not in ops or _known(ops[name]) is None:
        return None, f"undefined:{name}"
    if not ops[name]:
        return None, f"empty:{name}"
    return list(ops[name]), None


def _no_refs(domain_id, category, refs, name, exclusions):
    if refs is not None and (domain_id, category) in exclusions:
        exc = exclusions[(domain_id, category)]
        return _candidate(domain_id, category, "all", [], "not_applicable",
                          reason=exc["reason"], anchorRefs=exc["anchorRefs"])
    return _candidate(domain_id, category, "all", [], "unknown",
                      missing=[("empty:" if refs is not None else "undefined:") + name])


def _pairs(domain_id, category, left, right, exclusions):
    problems = [p for p in (left[1], right[1]) if p]
    if problems:
        exc = exclusions.get((domain_id, category))
        if exc and all(p.startswith("empty:") for p in problems):
            return [_candidate(domain_id, category, "all", [], "not_applicable",
                               reason=exc["reason"], anchorRefs=exc["anchorRefs"])]
        return [_candidate(domain_id, category, "all", [], "unknown", missing=problems)]
    if len(left[0]) * len(right[0]) > MAX_CANDIDATES:
        raise ValueError("Candidate limit exceeded; narrow the exploration scope")
    return [_candidate(domain_id, category, f"{a}|{b}", [a, b], "unexplored")
            for a in left[0] for b in right[0]]


def enumerate_candidates(contract):
    domains = _unique(contract["domains"], "domain")
    states = _unique(contract.get("states", []), "state")
    transitions = _unique(contract.get("transitions", []), "transition")
    isolations = _unique(contract.get("isolations", []), "isolation")
    retentions = _unique(contract.get("retentions", []), "retention")
    exclusions = _exclusions(contract)
    for state in states.values():
        kind = _known(state.get("kind"))
        if kind is not None and kind not in STATE_KINDS:
            raise ValueError("Unknown power state kind")
    for tr in transitions.values():
        if tr["from"] not in states or tr["to"] not in states:
            raise ValueError("Transition references an unknown state")
    out = []
    for did, domain in sorted(domains.items()):
        state_refs = domain.get("stateRefs")
        if not state_refs:
            out.append(_no_refs(did, "state", state_refs, "stateRefs", exclusions))
        for ref in state_refs or []:
            if ref not in states:
                raise ValueError("Domain references an unknown state")
            kind = _known(states[ref].get("kind"))
            if kind is None:
                out.append(_candidate(did, "state", ref, [ref], "unknown", missing=["undefined:kind"]))
            else:
                out.append(_candidate(did, "state", ref, [ref], "unexplored", kind=kind))
        down = []
        for tid in domain.get("transitionRefs", []):
            if tid not in transitions:
                raise ValueError("Domain references an unknown transition")
            out.append(_candidate(did, "state", tid, [tid], "unexplored", kind="transition"))
            if states[transitions[tid]["to"]].get("kind") in ("off", "retention"):
                down.append(tid)
        out += _pairs(did, "request_x_power_down", _operand(domain, "requests"),
                      (down, None) if down else (None, "undefined:power_down_transition"), exclusions)
        out += _pairs(did, "wake_x_reset", _operand(domain, "wake"), _operand(domain, "reset"), exclusions)
        if any(r not in retentions for r in domain.get("retentionRefs", [])):
            raise ValueError("Domain references an unknown retention")
        owned = [retentions[r] for r in domain.get("retentionRefs", [])]
        for category, event, operand in (("save_x_write", "saveEvent", "write"),
                                         ("restore_x_accept", "restoreEvent", "accept")):
            right = _operand(domain, operand)
            if not owned:
                out += _pairs(did, category, (None, "undefined:" + event), right, exclusions)
                continue
            for r in owned:
                value = _known(r.get(event))
                if value is None:
                    out.append(_candidate(did, category, r["id"], [r["id"]], "unknown",
                                          missing=[f"undefined:{event}"]))
                    continue
                for cand in _pairs(did, category, ([value], None), right, exclusions):
                    out.append(dict(cand, id=cand["id"].replace(f":{category}:", f":{category}:{r['id']}:", 1),
                                    refs=[r["id"]] + cand["refs"]))
        isolation_refs = domain.get("isolationRefs")
        if not isolation_refs:
            out.append(_no_refs(did, "isolation_x_boundary_output", isolation_refs, "isolationRefs", exclusions))
        for iid in isolation_refs or []:
            if iid not in isolations:
                raise ValueError("Domain references an unknown isolation")
            outputs = isolations[iid].get("outputRefs")
            if outputs:
                out += [_candidate(did, "isolation_x_boundary_output", f"{iid}|{o}", [iid, o], "unexplored")
                        for o in outputs]
            else:
                out.append(_candidate(did, "isolation_x_boundary_output", iid, [iid], "unknown",
                                      missing=["undefined:outputRefs"]))
        if len(out) > MAX_CANDIDATES:
            raise ValueError("Candidate limit exceeded; narrow the exploration scope")
    return out


def register(contract, obligation_ids=(), links=None):
    """Attach exploration state and explicit obligation links to candidates."""
    known, links = set(obligation_ids), links or {}
    candidates = _unique(enumerate_candidates(contract), "candidate")
    for cid, refs in links.items():
        if cid not in candidates:
            raise ValueError(f"Link targets unknown candidate: {cid}")
        if any(ref not in known for ref in refs):
            raise ValueError(f"Link targets unknown obligation: {cid}")
    for cid, cand in candidates.items():
        cand["obligationRefs"] = sorted(links.get(cid, []))
        record = contract.get("explored", {}).get(cid)
        if record and cand["status"] == "unexplored":
            current = (record.get("snapshot") == contract["snapshot"]
                       and record.get("profile") == contract["profile"])
            cand["status"] = "explored" if current else "stale"
        if cand["status"] in ("unexplored", "explored", "stale") and not cand["obligationRefs"]:
            cand["unmappedObligation"] = True
    counts = {}
    for cand in candidates.values():
        counts[cand["status"]] = counts.get(cand["status"], 0) + 1
    return dict(snapshot=contract["snapshot"], profile=contract["profile"],
                candidates=sorted(candidates.values(), key=lambda c: c["id"]), counts=counts,
                complete=all(c["status"] in ("explored", "not_applicable") for c in candidates.values()))
