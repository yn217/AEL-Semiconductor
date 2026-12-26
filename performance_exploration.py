"""Performance contract (docs/48 §9.3) combination exploration axes.

Each axis is reported as registered / unexplored / not_applicable.
Nothing is inferred: an axis without an explicit entry is unexplored, a
not_applicable entry needs a reason, and registration or obligation mapping
never implies behavior was verified.
"""
import re

AXES = ("load_zero", "load_low", "load_saturated", "burst", "stall",
        "outstanding", "configuration", "clock_change", "warmup", "mixed_traffic")
STATUSES = ("registered", "not_applicable")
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
    result = []
    for axis in AXES:
        e = by_axis.get(axis)
        if e is None:
            result.append(dict(axis=axis, status="unexplored", mapping="unmapped"))
            continue
        if e["status"] == "not_applicable":
            reason = e.get("reason")
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError("not_applicable requires a reason")
            result.append(dict(axis=axis, status="not_applicable", reason=reason.strip(),
                               mapping="not_required"))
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
    return dict(counts=counts, complete=all(a["status"] != "unexplored" for a in axes))
