"""Performance contract (docs/48 §9.3) combination exploration axes.

Each axis is reported as registered / unexplored / not_applicable / unknown.
Nothing is inferred: an axis without an explicit entry is unexplored, a
not_applicable entry needs a reason and a source anchor, an unknown entry needs
a reason, and registration or obligation mapping never implies behavior was verified.
"""
import re

from exploration_plan import new_cursor, page, skeleton_at, skeleton_count

AXES = ("load_zero", "load_low", "load_saturated", "burst", "stall",
        "outstanding", "configuration", "clock_change", "warmup", "mixed_traffic")
STATUSES = ("registered", "not_applicable", "unknown")
PAIR_KIND = "simultaneous_pair"
_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}")


def explore(entries, known_obligations, registered_cases=None):
    """entries: list of {axis, status, caseRef?, obligationRefs?, reason?}.

    registered_cases: ids registered in the 33-35 combination records, or None
    when that registry was not supplied (case registration is then unknown).
    """
    known_obligations = set(known_obligations or ())
    registered_cases = None if registered_cases is None else set(registered_cases)
    by_axis = {}
    for e in entries:
        axis = e.get("axis")
        if axis not in AXES:
            raise ValueError("Unknown axis")
        if axis in by_axis:
            raise ValueError("Duplicate axis")
        if e.get("status") not in STATUSES:
            raise ValueError("Unsupported status")
        by_axis[axis] = e
    case_refs = [e["caseRef"] for e in by_axis.values() if e["status"] == "registered"]
    if len(set(case_refs)) != len(case_refs):
        raise ValueError("Duplicate case reference across axes")
    result = []
    for axis in AXES:
        e = by_axis.get(axis)
        if e is None:
            result.append(dict(axis=axis, status="unexplored", mapping="unmapped"))
            continue
        if e["status"] in ("not_applicable", "unknown"):
            reason = e.get("reason")
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError(f"{e['status']} requires a reason")
            if e["status"] == "unknown":
                result.append(dict(axis=axis, status="unknown", reason=reason.strip(), mapping="unknown"))
                continue
            anchor = e.get("anchorRef")
            if not isinstance(anchor, str) or not _ID.fullmatch(anchor):
                raise ValueError("not_applicable requires a source anchor")
            result.append(dict(axis=axis, status="not_applicable", reason=reason.strip(),
                               anchorRef=anchor, mapping="not_required"))
            continue
        case = e.get("caseRef")
        if not isinstance(case, str) or not _ID.fullmatch(case):
            raise ValueError("Invalid case reference")
        refs = e.get("obligationRefs") or []
        if not isinstance(refs, (list, tuple)) or any(not isinstance(r, str) or not _ID.fullmatch(r) for r in refs):
            raise ValueError("Invalid obligation reference")
        if len(set(refs)) != len(refs):
            raise ValueError("Duplicate obligation reference")
        if any(r not in known_obligations for r in refs):
            raise ValueError("Unknown obligation reference")
        if registered_cases is not None and case not in registered_cases:
            raise ValueError("Case is not registered in the combination records")
        result.append(dict(axis=axis, status="registered", caseRef=case,
                           caseRegistration="unknown" if registered_cases is None else "registered",
                           obligationRefs=list(refs),
                           mapping="mapped" if refs else "unmapped",
                           behaviorVerified=False))
    return result


def explore_contract(entries, known_obligations, registered_cases, profile_id, spec_version):
    """explore() result bound to a profile and spec version so registration can reject mismatches."""
    if not all(isinstance(v, str) and v.strip() for v in (profile_id, spec_version)):
        raise ValueError("Profile and specification version are required")
    return dict(profileId=profile_id, specVersion=spec_version,
                axes=explore(entries, known_obligations, registered_cases))


def summary(axes):
    counts = {}
    for a in axes:
        counts[a["status"]] = counts.get(a["status"], 0) + 1
    complete = all(a["status"] == "not_applicable"
                   or (a["status"] == "registered" and a["caseRegistration"] == "registered") for a in axes)
    return dict(counts=counts, complete=complete)


def explore_pairs(axes, profile_id, spec_version, cursor=None, size=10):
    """Page through every simultaneous pair of the ten axes, with a cursor that keeps the unprocessed remainder.

    Each pair is `unexplored` until an explicit combination case is registered for it; the states of its two axes
    are carried along and are never used to infer the pair's own state.
    """
    if not all(isinstance(v, str) and v.strip() for v in (profile_id, spec_version)):
        raise ValueError("Profile and specification version are required")
    status = {a["axis"]: a["status"] for a in axes}
    if set(status) != set(AXES):
        raise ValueError("Axis result must cover every axis once")
    plan = dict(id=f"perf-pairs-{profile_id}", revision=spec_version)
    total = skeleton_count(PAIR_KIND, len(AXES))

    def produce(ordinal):
        pair = skeleton_at(PAIR_KIND, AXES, ordinal)
        return dict(axes=list(pair), axisStates=[status[a] for a in pair],
                    combinationState="unexplored", reason="no explicit combination case registered")

    items, next_cursor = page(plan, cursor or new_cursor(plan["id"], plan["revision"]), total, produce, size=size)
    return dict(profileId=profile_id, specVersion=spec_version, total=str(total), items=items, cursor=next_cursor)
