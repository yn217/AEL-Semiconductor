"""Arbitration analysis rules (docs/43 §9.2). CANDIDATE contract: §9 is an unadopted extension proposal, so this is a
library with no schema/OpenAPI type. The Core decides; the UI must only display these results.

Tri-state: True / False / None (None = unknown, evidence missing). Nothing is inferred: an unspecified policy or
event yields `unknown`, never a guessed priority. A finite trace never proves absence of starvation.
"""

RR_UPDATE = ("present", "accept", "complete")
OWNER_GONE = ("release", "hold")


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
    if accepted is True:
        return "accepted"
    if presented is False:
        return "not_presented"
    if presented is True and accepted is False:
        return "presented_not_accepted"
    return "unknown"


def rr_select(eligibles, pointer):
    """Round robin: scan starts AT `pointer` (inclusive), wraps modulo n. Returns dict(status, winner, order).
    An unknown entry met before the first True makes the winner unknown; unknown after it cannot change it."""
    n = len(eligibles)
    if n == 0:
        raise ValueError("no requesters")
    if pointer is not None and (type(pointer) is not int or not 0 <= pointer < n):
        raise ValueError("pointer must be an int in range or None")
    if pointer is None:
        return dict(status="unknown", winner=None, order=None, reason="pointer unknown")
    order = [(pointer + i) % n for i in range(n)]
    for index in order:
        value = _tri(eligibles[index], "eligible")
        if value is True:
            return dict(status="selected", winner=index, order=order)
        if value is None:
            return dict(status="unknown", winner=None, order=order, reason=f"requester {index} eligibility unknown")
    return dict(status="none", winner=None, order=order)


def pointer_next(update_event, winner, n, pointer, present=None, accept=None, complete=None):
    """Pointer after the cycle; next = winner+1 mod n, applied only at the declared event.
    Returns dict(status, pointer): 'updated', 'held', or 'unknown' (policy or event state unknown)."""
    if update_event not in RR_UPDATE:
        return dict(status="unknown", pointer=None, reason="update event unspecified")
    event = _tri(dict(present=present, accept=accept, complete=complete)[update_event], update_event)
    if event is None:
        return dict(status="unknown", pointer=None, reason=f"{update_event} event unknown")
    if not event:
        return dict(status="held", pointer=pointer)
    if type(winner) is not int or not 0 <= winner < n:
        raise ValueError("winner out of range")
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
