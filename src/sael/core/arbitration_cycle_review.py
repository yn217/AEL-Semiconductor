"""Review a single observed arbitration cycle against explicit candidate rules (docs/43 §9.2).

No policy is derived from RTL or defaulted. This is a bounded observation, never a fairness proof.
"""
from sael.core import arbitration_contract as arb


def review_cycle(policy, sample):
    """Compare pre/post observations. Requester indices are positions in the request vector.

    Policy fields are convention, updateEvent, wrapDeclared and holdRequired.
    A previous presented requester is supplied as previousGrant (None means no held grant).
    Acceptance and completion are independent booleans. Completion uses completedOwner.
    """
    if not isinstance(policy, dict) or not isinstance(sample, dict):
        raise ValueError("policy and sample must be objects")
    if not all(policy.get(k) and sample.get(k) for k in ("snapshot", "profile")):
        return dict(status="unknown", checks={}, findings=[])
    if any(policy[k] != sample[k] for k in ("snapshot", "profile")):
        return dict(status="stale", checks={}, findings=[])
    requests, permits = sample.get("requests"), sample.get("permits")
    if not isinstance(requests, list) or not requests or not isinstance(permits, list) or len(requests) != len(permits):
        raise ValueError("non-empty request and permit vectors of equal length required")
    eligible = [arb.eligible(r, p) for r, p in zip(requests, permits)]
    n, pointer = len(eligible), sample.get("pointerPre")
    selection = arb.rr_select(eligible, pointer, policy.get("convention"))
    grant = sample.get("grant")
    for key in ("grant", "previousGrant", "completedOwner", "pointerPost", "lockOwner"):
        value = sample.get(key)
        if value is not None and (type(value) is not int or not 0 <= value < n):
            raise ValueError(key + " must be an in-range requester index or None")
    accepted, completed = sample.get("accepted"), sample.get("completed")
    grant_result = arb.grant_status(None if "grant" not in sample else grant is not None, accepted)
    checks, findings = dict(eligible=eligible, grant=grant_result), []
    anchors = policy.get("anchors") or {}

    def compare(rule, expected, actual):
        if expected != actual:
            findings.append(dict(rule=rule, expected=expected, observed=actual,
                                 sourceAnchors=list(anchors.get(rule) or [])))

    if grant_result == "inconsistent":
        findings.append(dict(rule="grant", expected="presentation before acceptance", observed="acceptance without grant",
                             sourceAnchors=list(anchors.get("grant") or [])))

    winner = selection["winner"] if selection["status"] == "selected" else None
    selection_known = selection["status"] in ("selected", "none")
    previous = sample.get("previousGrant")
    if "previousGrant" not in sample:
        selection_known = False
    elif previous is not None:
        hold = arb.stall_hold(policy.get("holdRequired"), True, False, sample.get("higherPriorityArrives"))
        checks["stall"] = hold["status"]
        if hold["status"] == "hold":
            winner, selection_known = previous, True
        elif hold["status"] == "unknown":
            selection_known = False
    if sample.get("locked") is True:
        if sample.get("ownerPresent") is True and sample.get("lockEnd") is False and sample.get("lockOwner") is not None:
            winner, selection_known = sample["lockOwner"], True
        else:
            # An ending or vanished owner needs an explicit handoff rule.
            selection_known = False
    checks["selection"] = dict(status="known" if selection_known else "unknown", winner=winner if selection_known else None)
    if selection_known and "grant" in sample:
        compare("selection", winner, grant)

    # Pointer changes depend on the explicitly chosen event and wrap rule.
    event = policy.get("updateEvent")
    update_owner = sample.get("completedOwner") if event == "complete" else grant
    event_seen = {"present": None if "grant" not in sample else grant is not None,
                  "accept": accepted, "complete": completed}.get(event)
    if event in arb.RR_UPDATE and event_seen is True and update_owner is None:
        pointer_result = dict(status="unknown", pointer=None, reason="update owner not established")
    else:
        pointer_result = arb.pointer_next(event, update_owner, n, pointer,
                                          present=None if "grant" not in sample else grant is not None,
                                          accept=accepted, complete=completed,
                                          wrap_declared=policy.get("wrapDeclared") is True)
    checks["pointer"] = pointer_result
    if pointer_result["status"] in ("held", "updated") and pointer_result["pointer"] is not None and "pointerPost" in sample:
        compare("pointer", pointer_result["pointer"], sample["pointerPost"])
    if "locked" in sample:
        checks["lock"] = arb.lock_state(sample["locked"], sample.get("lockStart"), sample.get("lockEnd"),
                                        sample.get("ownerPresent"), policy.get("ownerGoneRule"))
        if checks["lock"]["status"] == "inconsistent":
            findings.append(dict(rule="lock", expected="consistent lock lifecycle",
                                 observed=checks["lock"]["reason"], sourceAnchors=list(anchors.get("lock") or [])))
    unknown = (not selection_known or grant_result == "unknown" or pointer_result["status"] == "unknown"
               or checks.get("lock", {}).get("status") == "unknown")
    return dict(status="findings" if findings else "unknown" if unknown else "reviewed",
                checks=checks, findings=findings)
