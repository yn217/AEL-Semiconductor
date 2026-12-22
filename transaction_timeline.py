"""Transaction timeline time model (docs/74 §6.1, TIME-D02/D03). CANDIDATE contract: no schema/API/DB/GUI link.

Nothing is inferred: localEdge values of different domains are never compared, absolute times with a different unit or
base are never ordered, and no ordering rule between events is assumed. Undecidable comparisons return 'unknown'.
"""

EVENT_KINDS = ("request", "accept", "start", "complete", "response", "stall", "retry", "abort", "reset")
ORIGINS = ("expected", "observed", "solver_candidate")
REQUIRED = ("id", "transactionRef", "instanceRef", "domainRef", "eventKind", "origin")
OPTIONAL = ("localEdge", "phase", "absoluteTime", "artifactRef")


def _text(value):
    return isinstance(value, str) and bool(value)


def _int(value):
    return type(value) is int


def check_absolute_time(value):
    if not isinstance(value, dict):
        return ["absolute_time_not_object"]
    codes = []
    if not _int(value.get("tick")) or value["tick"] < 0:
        codes.append("tick_not_nonnegative_integer")
    for key in ("unit", "base"):
        if not _text(value.get(key)):
            codes.append(f"{key}_missing")
    return codes


def check_event(event):
    """Finding codes for one TimelineEvent; empty when it satisfies docs/74 §6.1."""
    if not isinstance(event, dict):
        return ["event_not_object"]
    codes = [f"{k}_missing" for k in REQUIRED if not _text(event.get(k))]
    if _text(event.get("eventKind")) and event["eventKind"] not in EVENT_KINDS:
        codes.append("event_kind_unknown")
    if _text(event.get("origin")) and event["origin"] not in ORIGINS:
        codes.append("origin_unknown")
    if "localEdge" in event and (not _int(event["localEdge"]) or event["localEdge"] < 0):
        codes.append("local_edge_not_nonnegative_integer")
    for key in ("phase", "artifactRef"):
        if key in event and not _text(event[key]):
            codes.append(f"{key}_empty")
    if "absoluteTime" in event:
        codes += [f"absolute_time:{c}" for c in check_absolute_time(event["absoluteTime"])]
    codes += [f"field_unknown:{k}" for k in event if k not in REQUIRED + OPTIONAL]
    return codes


def compare_local_edge(a, b):
    """Order of two events by localEdge. Different domains, or a missing/invalid edge, are 'unknown' (TIME-D02)."""
    if check_event(a) or check_event(b):
        return dict(order="unknown", basis="invalid_event")
    if a["domainRef"] != b["domainRef"]:
        return dict(order="unknown", basis="different_domain")
    if "localEdge" not in a or "localEdge" not in b:
        return dict(order="unknown", basis="local_edge_missing")
    x, y = a["localEdge"], b["localEdge"]
    return dict(order="before" if x < y else "after" if x > y else "same", basis="same_domain_local_edge")


def compare_absolute_time(a, b):
    """Order of two events by absoluteTime. A different unit or base, or a missing time, is 'unknown' (no conversion)."""
    if check_event(a) or check_event(b):
        return dict(order="unknown", basis="invalid_event")
    if "absoluteTime" not in a or "absoluteTime" not in b:
        return dict(order="unknown", basis="absolute_time_missing")
    x, y = a["absoluteTime"], b["absoluteTime"]
    if (x["unit"], x["base"]) != (y["unit"], y["base"]):
        return dict(order="unknown", basis="unit_or_base_differs")
    return dict(order="before" if x["tick"] < y["tick"] else "after" if x["tick"] > y["tick"] else "same",
                basis="same_unit_and_base")


def make_interval(events, start_ref, end_ref=None):
    """Interval by start/end event references. end_ref None is an explicit open_end (still running); an end_ref that
    names no event is 'missing_end_event' (an observation gap), kept apart from open_end (TIME-D03)."""
    by_id = {e["id"]: e for e in events if isinstance(e, dict) and _text(e.get("id"))}
    if start_ref not in by_id:
        return dict(state="invalid", basis="missing_start_event", startRef=start_ref)
    if end_ref is None:
        return dict(state="open_end", startRef=start_ref, endRef=None)
    if end_ref not in by_id:
        return dict(state="invalid", basis="missing_end_event", startRef=start_ref, endRef=end_ref)
    start, end = by_id[start_ref], by_id[end_ref]
    if start.get("transactionRef") != end.get("transactionRef") or start.get("instanceRef") != end.get("instanceRef"):
        return dict(state="invalid", basis="different_transaction_or_instance", startRef=start_ref, endRef=end_ref)
    return dict(state="closed", startRef=start_ref, endRef=end_ref)
