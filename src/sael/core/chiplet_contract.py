"""Chiplet/Die link analysis rules (docs/53 §9.2). CANDIDATE contract: docs/53 §9 is an unadopted extension proposal, so
this is a library with no schema/OpenAPI type; the UI must show these results, not recompute them.

Nothing is inferred: a missing fact is `unknown` (never 0 or "match"), link-active and accept-allowed are separate,
BER/physical timing are `external`, and no commercial standard conformance is ever reported.
Lane convention (explicit here, not from the spec): endpoint["laneMap"][i] = peer lane index that local lane i drives.
"""

EVENTS = ("one_side_reset", "lane_degrade", "retry", "retrain")
POLICIES = ("drop", "replay", "complete")
EXTERNAL = ("ber", "physical_timing")


def _finding(code, severity, **extra):
    return dict(code=code, severity=severity, **extra)


def _int(value):
    return type(value) is int and value > 0


def compare_endpoints(link):
    """Width, lane mapping, payload format, credit unit across both ends. Missing evidence is *_UNKNOWN, not a match."""
    ends = link.get("endpoints")
    if not isinstance(ends, (list, tuple)) or len(ends) != 2 or not all(isinstance(e, dict) for e in ends):
        return [_finding("ENDPOINTS_UNKNOWN", "unknown")]
    a, b = ends
    out = []
    for key, code in (("width", "WIDTH"), ("format", "FORMAT"), ("creditUnit", "CREDIT_UNIT")):
        va, vb = a.get(key), b.get(key)
        if va is None or vb is None:
            out.append(_finding(code + "_UNKNOWN", "unknown"))
        elif key == "width" and (not _int(va) or not _int(vb)):
            out.append(_finding("WIDTH_INVALID", "error", values=[va, vb]))
        elif va != vb:
            out.append(_finding(code + "_MISMATCH", "error", values=[va, vb]))
    out += _lane_findings(a, b)
    return out


def _lane_findings(a, b):
    ma, mb = a.get("laneMap"), b.get("laneMap")
    if not isinstance(ma, (list, tuple)) or not isinstance(mb, (list, tuple)):
        return [_finding("LANE_MAP_UNKNOWN", "unknown")]
    for width, mapping in ((a.get("width"), ma), (b.get("width"), mb)):
        if _int(width) and len(mapping) != width:
            return [_finding("LANE_MAP_MISMATCH", "error", reason="length differs from width")]
    for src, dst in ((ma, mb), (mb, ma)):
        for i, j in enumerate(src):
            if type(j) is not int or not 0 <= j < len(dst) or dst[j] != i:
                return [_finding("LANE_MAP_MISMATCH", "error", lane=i)]
    return []


def check_training(rules):
    """Each training state must say explicitly whether it accepts traffic (D2D-D01)."""
    if not isinstance(rules, (list, tuple)) or not rules:
        return [_finding("TRAINING_UNKNOWN", "unknown")]
    findings, states = [], set()
    for rule in rules:
        if not isinstance(rule, dict):
            findings.append(_finding("TRAINING_RULE_UNKNOWN", "unknown"))
            continue
        state = rule.get("state")
        if not isinstance(state, str) or not state:
            findings.append(_finding("TRAINING_STATE_UNKNOWN", "unknown"))
        elif state in states:
            findings.append(_finding("TRAINING_STATE_DUPLICATE", "unknown", state=state))
        else:
            states.add(state)
        if not isinstance(rule.get("acceptAllowed"), bool):
            findings.append(_finding("TRAINING_ACCEPT_UNDEFINED", "unknown", state=state))
    return findings


def accept_decision(link_active, accept_allowed):
    """Link active and accept permission are independent; allowed only if both are explicitly true."""
    if link_active is False or accept_allowed is False:
        return "denied"
    if link_active is True and accept_allowed is True:
        return "allowed"
    return "unknown"


def check_training_state(rules, state, accept_allowed):
    """Compare an explicitly observed state with its declared acceptance rule."""
    if not isinstance(state, str) or not state:
        return [_finding("TRAINING_STATE_UNKNOWN", "unknown")]
    matches = [r for r in rules or [] if isinstance(r, dict) and r.get("state") == state]
    if len(matches) != 1 or not isinstance(matches[0].get("acceptAllowed"), bool):
        return [_finding("TRAINING_STATE_RULE_UNKNOWN", "unknown", state=state)]
    if not isinstance(accept_allowed, bool):
        return [_finding("TRAINING_ACCEPT_OBSERVATION_UNKNOWN", "unknown", state=state)]
    if matches[0]["acceptAllowed"] != accept_allowed:
        return [_finding("TRAINING_ACCEPT_MISMATCH", "error", state=state,
                         expected=matches[0]["acceptAllowed"], observed=accept_allowed)]
    return []


def check_recovery(recovery):
    """Per disturbance, in-flight handling and credit re-initialisation must be stated; retrain also an accept condition."""
    recovery = recovery if isinstance(recovery, dict) else {}
    out = []
    for event in EVENTS:
        spec = recovery.get(event)
        if not isinstance(spec, dict):
            out.append(_finding("RECOVERY_UNKNOWN", "unknown", event=event))
            continue
        if spec.get("inflight") not in POLICIES:
            out.append(_finding("INFLIGHT_UNDEFINED", "unknown", event=event))
        if not isinstance(spec.get("creditReinit"), bool):
            out.append(_finding("CREDIT_REINIT_UNDEFINED", "unknown", event=event))
        if event == "retrain" and not spec.get("acceptCondition"):
            out.append(_finding("RETRAIN_ACCEPT_CONDITION_UNKNOWN", "unknown", event=event))
    return out


def physical_check(kind):
    """BER / physical timing are measured outside the Core; never judged here."""
    if kind not in EXTERNAL:
        raise ValueError("unknown physical check")
    return dict(kind=kind, status="external")


def evaluate_link(link):
    findings = compare_endpoints(link) + check_training(link.get("training")) + check_recovery(link.get("recovery"))
    if link.get("trainingState") is not None:
        findings += check_training_state(link.get("training"), link["trainingState"], link.get("acceptAllowed"))
    if any(f["severity"] == "error" for f in findings):
        status = "fail"
    elif findings:
        status = "unknown"
    else:
        status = "pass"
    return dict(status=status, findings=findings, standardConformance="not_assessed",
                accept=accept_decision(link.get("linkActive"), link.get("acceptAllowed")))
