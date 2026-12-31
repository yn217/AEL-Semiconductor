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


class _CandidateBuffer(list):
    def append(self, candidate):
        if len(self) >= MAX_CANDIDATES:
            raise ValueError("Candidate limit exceeded; narrow the exploration scope")
        super().append(candidate)

    def __iadd__(self, candidates):
        if len(self) + len(candidates) > MAX_CANDIDATES:
            raise ValueError("Candidate limit exceeded; narrow the exploration scope")
        self.extend(candidates)
        return self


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
        if item.get("snapshot", contract["snapshot"]) != contract["snapshot"] or \
                item.get("profile", contract["profile"]) != contract["profile"]:
            continue
        result[(item["domainId"], item["category"])] = item
    return result


def _known(value):
    """A fact recorded as {"status": "unknown"} is treated as absent."""
    if isinstance(value, dict) and value.get("status") == "unknown":
        return None
    return value


def _text_list(value, label):
    value = _known(value)
    if value is not None and not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
        raise ValueError(f"Invalid {label}")


def _check_domain(domain):
    for field in ("stateRefs", "transitionRefs", "retentionRefs", "isolationRefs"):
        _text_list(domain.get(field), field)
    ops = domain.get("operations", {})
    if not isinstance(ops, dict):
        raise ValueError("Invalid operations")
    for name, value in ops.items():
        _text_list(value, f"operation {name}")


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
        for end in ("from", "to"):
            ref = _known(tr.get(end))
            if ref is not None and (not isinstance(ref, str) or ref not in states):
                raise ValueError("Transition references an unknown state")
    for iso in isolations.values():
        _text_list(iso.get("outputRefs"), "outputRefs")
    out = _CandidateBuffer()
    for did, domain in sorted(domains.items()):
        _check_domain(domain)
        state_refs = _known(domain.get("stateRefs"))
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
        transition_refs = _known(domain.get("transitionRefs"))
        down, unresolved = [], []
        if transition_refs is None:
            out.append(_candidate(did, "state", "transitions", [], "unknown", kind="transition",
                                  missing=["undefined:transitionRefs"]))
        for tid in transition_refs or []:
            if tid not in transitions:
                raise ValueError("Domain references an unknown transition")
            tr = transitions[tid]
            source, target = _known(tr.get("from")), _known(tr.get("to"))
            if source is None or target is None:
                out.append(_candidate(did, "state", tid, [tid], "unknown", kind="transition",
                                      missing=[f"undefined:{'from' if source is None else 'to'}"]))
                unresolved.append(tid)
                continue
            out.append(_candidate(did, "state", tid, [tid], "unexplored", kind="transition"))
            if source == target:
                continue  # A self-transition does not establish power down.
            source_kind = _known(states[source].get("kind"))
            target_kind = _known(states[target].get("kind"))
            if target_kind == "on":
                continue
            if source_kind is None or target_kind in (None, "transition"):
                unresolved.append(tid)
            elif source_kind == "on" and target_kind in ("off", "retention"):
                down.append(tid)
            elif target_kind in ("off", "retention") and source_kind != "on":
                unresolved.append(tid)  # Relative supply ordering is not stated by these kinds.
        if unresolved:
            down_operand = (None, "unresolved:power_down_transition:" + ",".join(unresolved))
        elif down:
            down_operand = (down, None)
        else:
            down_operand = (None, "undefined:power_down_transition")
        out += _pairs(did, "request_x_power_down", _operand(domain, "requests"), down_operand, exclusions)
        out += _pairs(did, "wake_x_reset", _operand(domain, "wake"), _operand(domain, "reset"), exclusions)
        retention_refs = _known(domain.get("retentionRefs")) or []
        if any(r not in retentions for r in retention_refs):
            raise ValueError("Domain references an unknown retention")
        owned = [retentions[r] for r in retention_refs]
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
        isolation_refs = _known(domain.get("isolationRefs"))
        if not isolation_refs:
            out.append(_no_refs(did, "isolation_x_boundary_output", isolation_refs, "isolationRefs", exclusions))
        for iid in isolation_refs or []:
            if iid not in isolations:
                raise ValueError("Domain references an unknown isolation")
            outputs = _known(isolations[iid].get("outputRefs"))
            category = "isolation_x_boundary_output"
            if outputs:
                out += [_candidate(did, category, f"{iid}|{o}", [iid, o], "unexplored") for o in outputs]
            elif outputs == [] and (did, category) in exclusions:
                exc = exclusions[(did, category)]
                out.append(_candidate(did, category, iid, [iid], "not_applicable",
                                      reason=exc["reason"], anchorRefs=exc["anchorRefs"]))
            else:
                out.append(_candidate(did, category, iid, [iid], "unknown",
                                      missing=["undefined:outputRefs" if outputs is None else "empty:outputRefs"]))
        if len(out) > MAX_CANDIDATES:
            raise ValueError("Candidate limit exceeded; narrow the exploration scope")
    return out


def _axes(cand):
    """Judge each axis separately; reachability and expectation have no source in this module, so they stay unknown."""
    status = cand["status"]
    applicability = {"not_applicable": "not_applicable", "unknown": "unknown"}.get(status, "applicable")
    return dict(applicability=applicability, reachability="unknown", expectation="unknown",
                obligation="mapped" if cand["obligationRefs"] else "unmapped", execution="none")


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
            current = (isinstance(record, dict) and isinstance(record.get("evidenceRef"), str)
                       and bool(record["evidenceRef"].strip())
                       and record.get("snapshot") == contract["snapshot"]
                       and record.get("profile") == contract["profile"])
            if current:
                cand["status"] = "explored"
            elif isinstance(record, dict) and (record.get("snapshot"), record.get("profile")) != (
                    contract["snapshot"], contract["profile"]):
                cand["status"] = "stale"
        if cand["status"] in ("unexplored", "explored", "stale") and not cand["obligationRefs"]:
            cand["unmappedObligation"] = True
    counts = {}
    for cand in candidates.values():
        cand["axes"] = _axes(cand)
        counts[cand["status"]] = counts.get(cand["status"], 0) + 1
    return dict(snapshot=contract["snapshot"], profile=contract["profile"],
                candidates=sorted(candidates.values(), key=lambda c: c["id"]), counts=counts,
                complete=all(c["status"] in ("explored", "not_applicable") for c in candidates.values()))
