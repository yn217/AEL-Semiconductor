"""Cache coherency / memory ordering analysis rules (docs/52 §9.2). CANDIDATE contract: docs/52 §9 is an unadopted
extension proposal, so this is a library with no schema/OpenAPI type.

Nothing is completed from MESI or any other protocol: states, permissions, transitions, invariants and allowed
outcomes exist only when the model declares them. Missing evidence yields "unknown"; a declared-but-unlisted case is
"undefined"; neither is ever reported as pass. Line coherence and multi-line memory ordering are separate analyses.
"""

PERMISSIONS = ("none", "read", "write")
INVARIANT_KINDS = ("single_writer", "single_owner", "dirty_requires_owner")
PASS, VIOLATION, UNKNOWN, UNDEFINED = "pass", "violation", "unknown", "undefined"


def _label(item):
    return {k: item[k] for k in ("id", "anchorRef", "span") if k in item}


def _present(value):
    return value is not None and value != ""


def _known(value):
    return _present(value) and value != "unknown"


def check_model(model):
    """Structural findings. A state without a declared permission is unknown, never inferred from its name."""
    findings = []
    if not _known(model.get("protocolRef")):
        findings.append(dict(code="PROTOCOL_UNKNOWN"))
    lb = model.get("lineBytes")
    if lb in (None, "unknown"):
        findings.append(dict(code="LINE_BYTES_UNKNOWN", status=UNKNOWN))
    elif type(lb) is not int or lb <= 0:
        findings.append(dict(code="BAD_LINE_BYTES", lineBytes=lb))
    if not _known(model.get("orderingModelRef")):
        findings.append(dict(code="ORDERING_MODEL_UNKNOWN"))
    seen = set()
    for state in model.get("stateRefs", []):
        if isinstance(state, str):
            state = dict(id=state)
        sid = state.get("id")
        if sid in seen:
            findings.append(dict(code="DUPLICATE_STATE", **_label(state)))
        seen.add(sid)
        if state.get("permission") in (None, "unknown"):
            findings.append(dict(code="PERMISSION_UNKNOWN", **_label(state)))
        elif state["permission"] not in PERMISSIONS:
            findings.append(dict(code="BAD_PERMISSION", **_label(state), permission=state["permission"]))
    for inv in model.get("invariants", []):
        if inv.get("kind") not in INVARIANT_KINDS:
            findings.append(dict(code="UNKNOWN_INVARIANT_KIND", **_label(inv), kind=inv.get("kind")))
    return findings


def _perm(model, state_ref):
    for state in model.get("stateRefs", []):
        if isinstance(state, str):
            continue  # An ID alone does not establish a permission.
        if state.get("id") == state_ref:
            return state.get("permission")
    return None


def _one(inv, status, **extra):
    return dict(invariant=inv.get("id"), kind=inv.get("kind"), status=status, **extra)


def _scope(record):
    return (record.get("snapshotId"), record.get("profileId"))


def _mixed(model, records):
    """Records from several snapshot/profile versions, or differing from the model's, cannot be judged together."""
    scopes = {_scope(r) for r in records}
    return len(scopes) > 1 or (bool(scopes) and model.get("snapshotId") is not None
                               and scopes != {_scope(model)})


def check_invariants(model, line_states):
    """Check each invariant separately per line. Only adopted invariants are judged; others stay unknown."""
    results = []
    lines = {}
    for ls in line_states:
        lines.setdefault(ls.get("lineRef"), []).append(ls)
    mixed = _mixed(model, line_states)
    for inv in model.get("invariants", []):
        if not _known(model.get("protocolRef")):
            results.append(_one(inv, UNKNOWN, reason="protocol not declared"))
        elif inv.get("adopted") is not True:
            results.append(_one(inv, UNKNOWN, reason="not adopted"))
        elif inv.get("kind") not in INVARIANT_KINDS:
            results.append(_one(inv, UNKNOWN, reason="unsupported kind"))
        elif not lines:
            results.append(_one(inv, UNKNOWN, reason="no line state"))
        elif mixed:
            results.append(_one(inv, UNKNOWN, reason="snapshot/profile mixed or differs from model"))
        else:
            for line, rows in sorted(lines.items(), key=lambda kv: str(kv[0])):
                if not _known(line):
                    results.append(_one(inv, UNKNOWN, lineRef=line, reason="lineRef missing"))
                else:
                    results.append(_check_line(model, inv, line, rows))
    return results


def _missing_agents(model, rows):
    declared = model.get("agentRefs")
    if (not isinstance(declared, list) or not declared
            or any(not isinstance(a, str) or not _known(a) for a in declared)
            or len(set(declared)) != len(declared)):
        return True
    return set(declared) != {r.get("agentRef") for r in rows}


def _check_line(model, inv, line, rows):
    kind = inv["kind"]
    if kind == "single_writer":
        perms = [_perm(model, r.get("stateRef")) for r in rows]
        writers = sorted({r.get("agentRef") for r, p in zip(rows, perms) if p == "write" and r.get("agentRef")})
        if len(writers) >= 2:
            return _one(inv, VIOLATION, lineRef=line, agents=writers)
        if any(p not in PERMISSIONS for p in perms) or any(not r.get("agentRef") for r in rows):
            return _one(inv, UNKNOWN, lineRef=line, reason="permission unknown")
        if _missing_agents(model, rows):
            return _one(inv, UNKNOWN, lineRef=line, reason="agent line state missing")
        return _one(inv, PASS, lineRef=line)
    if kind == "single_owner":
        if any("owner" not in r or r["owner"] == "unknown" for r in rows):
            return _one(inv, UNKNOWN, lineRef=line, reason="owner unknown")
        owners = sorted({r["owner"] for r in rows if r["owner"] is not None}, key=str)
        if len(owners) >= 2:
            return _one(inv, VIOLATION, lineRef=line, agents=owners)
        if _missing_agents(model, rows):
            return _one(inv, UNKNOWN, lineRef=line, reason="agent line state missing")
        return _one(inv, PASS, lineRef=line)
    if kind == "dirty_requires_owner":
        if any(r.get("dirty") is True and "owner" in r and r["owner"] is None for r in rows):
            return _one(inv, VIOLATION, lineRef=line, reason="dirty line has no owner")
        if any(type(r.get("dirty")) is not bool or "owner" not in r or r["owner"] == "unknown" for r in rows):
            return _one(inv, UNKNOWN, lineRef=line, reason="dirty or owner unknown")
        if _missing_agents(model, rows):
            return _one(inv, UNKNOWN, lineRef=line, reason="agent line state missing")
        return _one(inv, PASS, lineRef=line)
    return _one(inv, UNKNOWN, lineRef=line, reason="invariant meaning not specified by docs/52")


def check_operation(model, op, state_ref=None):
    """Transition / snoop response / data source. Absent transition is undefined, absent source is unknown."""
    findings = []
    label = dict(kind=op.get("kind"), lineRef=op.get("lineRef"), phase=op.get("phase"))
    if not _known(op.get("lineRef")):
        findings.append(dict(code="LINE_REF_MISSING", status=UNKNOWN, **label))
    if state_ref is not None:
        match = [t for t in model.get("transitions", [])
                 if t.get("from") == state_ref and t.get("on") == op.get("kind") and t.get("phase") == op.get("phase")]
        if not match:
            findings.append(dict(code="TRANSITION_UNDEFINED", status=UNDEFINED, state=state_ref, **label))
        elif len({t.get("to") for t in match}) > 1:
            findings.append(dict(code="TRANSITION_AMBIGUOUS", status=UNKNOWN, state=state_ref, **label))
    if op.get("kind") in ("snoop", "refill", "evict") and op.get("dataSourceRule") in (None, "unknown"):
        findings.append(dict(code="DATA_SOURCE_UNKNOWN", status=UNKNOWN, **label))
    if op.get("permissionEffects") in (None, "unknown"):
        findings.append(dict(code="PERMISSION_EFFECT_UNKNOWN", status=UNKNOWN, **label))
    return findings


def check_line_declarations(model, line_states):
    """Transient states and sharers must be declared by the model; nothing is inferred from a protocol's usual names."""
    findings = []
    declared_transient = model.get("transientStates")
    agents = model.get("agentRefs")
    for ls in line_states:
        label = dict(lineRef=ls.get("lineRef"), agentRef=ls.get("agentRef"))
        transient = ls.get("transientRefs")
        if transient is None or transient == "unknown":
            findings.append(dict(code="TRANSIENT_UNKNOWN", status=UNKNOWN, **label))
        elif transient:
            if declared_transient in (None, "unknown"):
                findings.append(dict(code="TRANSIENT_NOT_DECLARED_BY_MODEL", status=UNKNOWN, **label))
            else:
                bad = [t for t in transient if t not in declared_transient]
                if bad:
                    findings.append(dict(code="TRANSIENT_UNDEFINED", status=UNDEFINED, refs=bad, **label))
        sharers = ls.get("sharers")
        if sharers is None or sharers == "unknown":
            findings.append(dict(code="SHARERS_UNKNOWN", status=UNKNOWN, **label))
        elif sharers:
            if agents is None:
                findings.append(dict(code="SHARER_AGENTS_NOT_DECLARED", status=UNKNOWN, **label))
            else:
                bad = [s for s in sharers if s not in agents]
                if bad:
                    findings.append(dict(code="SHARER_UNDEFINED", status=UNDEFINED, refs=bad, **label))
    return findings


def check_snoop_response(model, op):
    """A snoop response must be one the model declares; an undeclared model or missing response is unknown."""
    if op.get("kind") != "snoop":
        return []
    label = dict(kind="snoop", lineRef=op.get("lineRef"), phase=op.get("phase"))
    declared = model.get("snoopResponses")
    resp = op.get("snoopResponse")
    if declared in (None, "unknown"):
        return [dict(code="SNOOP_RESPONSES_NOT_DECLARED", status=UNKNOWN, **label)]
    if resp in (None, "unknown"):
        return [dict(code="SNOOP_RESPONSE_UNKNOWN", status=UNKNOWN, **label)]
    if resp not in declared:
        return [dict(code="SNOOP_RESPONSE_UNDEFINED", status=UNDEFINED, response=resp, **label)]
    return []


def same_line_conflicts(ops):
    """Line coherence scope: only operations naming the same lineRef conflict; different lines never do."""
    conflicts, unknown, unknown_requester = [], [], []
    for i, a in enumerate(ops):
        if not _known(a.get("lineRef")):
            unknown.append(i)
            continue
        for j in range(i + 1, len(ops)):
            b = ops[j]
            if not _known(b.get("lineRef")):
                if "write" in (a.get("kind"), b.get("kind")):
                    unknown.append(j)
                continue
            if a["lineRef"] != b["lineRef"] or "write" not in (a.get("kind"), b.get("kind")):
                continue
            if not _present(a.get("requesterRef")) or not _present(b.get("requesterRef")):
                unknown_requester.append((i, j))
            elif a["requesterRef"] != b["requesterRef"]:
                conflicts.append((i, j))
    return dict(conflicts=conflicts, unknownLine=unknown, unknownRequester=unknown_requester)


def check_barrier(barrier):
    findings = []
    label = _label(barrier)
    if barrier.get("kind") in (None, "unknown"):
        findings.append(dict(code="BARRIER_KIND_UNKNOWN", status=UNKNOWN, **label))
    if barrier.get("targets") in (None, [], "unknown"):
        findings.append(dict(code="BARRIER_TARGET_UNKNOWN", status=UNKNOWN, **label))
    if barrier.get("observationOrder") in (None, "unknown"):
        findings.append(dict(code="BARRIER_OBSERVATION_UNKNOWN", status=UNKNOWN, **label))
    return findings


def judge_outcome(litmus, outcome):
    """Memory ordering scope. An outcome in neither list is unknown; the memory model never fills it in."""
    allowed_values, forbidden_values = litmus.get("allowedOutcomes", []), litmus.get("forbiddenOutcomes", [])
    allowed = isinstance(allowed_values, list) and outcome in allowed_values
    forbidden = isinstance(forbidden_values, list) and outcome in forbidden_values
    if allowed and forbidden:
        return dict(status=UNDEFINED, reason="listed as both allowed and forbidden")
    if not isinstance(allowed_values, list) or not isinstance(forbidden_values, list):
        return dict(status=UNKNOWN, reason="outcome rules incomplete")
    if forbidden:
        return dict(status=VIOLATION)
    if allowed:
        return dict(status=PASS)
    return dict(status=UNKNOWN, reason="outcome not described by spec")


def analyze(model, line_states=(), operations=(), litmus=None, outcomes=()):
    """Separate line-coherence and memory-ordering results; neither feeds the other."""
    line_states, operations = list(line_states), list(operations)
    if _mixed(model, operations):
        conflicts = dict(conflicts=[], unknownLine=[], unknownRequester=[],
                         unknownScope=list(range(len(operations))))
    else:
        conflicts = dict(same_line_conflicts(operations), unknownScope=[])
    line = dict(model=check_model(model), invariants=check_invariants(model, line_states),
                operations=[f for op in operations for f in check_operation(model, op, op.get("stateRef"))],
                conflicts=conflicts,
                declarations=check_line_declarations(model, line_states)
                + [f for op in operations for f in check_snoop_response(model, op)])
    if litmus is None:
        ordering = dict(status=UNKNOWN, barriers=[], outcomes=[])
    elif any(litmus.get(k) not in (None, model.get(k)) for k in ("snapshotId", "profileId")):
        ordering = dict(status=UNKNOWN, barriers=[], outcomes=[], reason="litmus snapshot/profile differs from model")
    else:
        barriers = [f for b in litmus.get("barriers", []) for f in check_barrier(b)]
        judged = [dict(outcome=o, **judge_outcome(litmus, o)) for o in outcomes]
        if barriers:
            for item in judged:
                if item["status"] == PASS:
                    item.update(status=UNKNOWN, reason="barrier observation rules incomplete")
        statuses = [item["status"] for item in judged]
        if VIOLATION in statuses:
            status = VIOLATION
        elif barriers or not statuses or any(s != PASS for s in statuses):
            status = UNKNOWN
        else:
            status = PASS
        ordering = dict(status=status, barriers=barriers, outcomes=judged)
    return dict(lineCoherence=line, memoryOrdering=ordering)


def analyze_candidate(doc):
    """Judge a validated 9.1 candidate per model; records of other models are not judged against it."""
    models = []
    for model in doc.get("models", []):
        agents = set(model["agentRefs"])
        lines = [r for r in doc.get("lineStates", []) if r["agentRef"] in agents]
        ops = [r for r in doc.get("operations", []) if r["requesterRef"] in agents]
        models.append(dict(modelId=model["id"], analysis=analyze(model, lines, ops)))
    litmus = [dict(litmusId=lit["id"], barriers=[f for b in lit["barriers"] for f in check_barrier(b)])
              for lit in doc.get("litmus", [])]
    return dict(models=models, litmus=litmus)
