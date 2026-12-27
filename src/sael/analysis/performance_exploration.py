"""Performance contract (docs/48 §9.3) combination exploration.

Axes and simultaneous pairs are each reported as registered / unexplored / not_applicable / unknown. Nothing is
inferred: a state needs its own explicit entry, and a pair's state never follows from its axes. Registration or
obligation mapping never implies behavior was verified. Ordered, duplicate and intervention combinations have no
rule in docs/48 §9.3 and are not enumerated here.
"""
import re

from exploration_plan import new_cursor, page, skeleton_at, skeleton_count

AXES = ("load_zero", "load_low", "load_saturated", "burst", "stall",
        "outstanding", "configuration", "clock_change", "warmup", "mixed_traffic")
STATUSES = ("registered", "not_applicable", "unknown")
EVALUATION_KEYS = ("reachability", "expectation", "evidence")
APPLICABILITY = dict(registered="applicable", not_applicable="not_applicable", unknown="unknown", unexplored="unknown")
PAIR_KIND = "simultaneous_pair"
_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}")


def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} is required")
    return value.strip()


def _ref(value, name):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError(f"Invalid {name}")
    return value


def _obligation_refs(refs, known):
    if not isinstance(refs, (list, tuple)) or any(not isinstance(r, str) or not _ID.fullmatch(r) for r in refs):
        raise ValueError("Invalid obligation reference")
    if len(set(refs)) != len(refs):
        raise ValueError("Duplicate obligation reference")
    if any(r not in known for r in refs):
        raise ValueError("Unknown obligation reference")
    return list(refs)


def _evaluation(entry):
    raw = entry.get("evaluation") or {}
    if not isinstance(raw, dict) or set(raw) - set(EVALUATION_KEYS):
        raise ValueError("Unknown evaluation key")
    out = {}
    for key in EVALUATION_KEYS:
        item = raw.get(key) or {"state": "unknown"}
        if not isinstance(item, dict) or item.get("state") not in ("established", "unknown"):
            raise ValueError("Invalid evaluation state")
        anchor = item.get("anchorRef")
        if item["state"] == "established":
            _ref(anchor, "evaluation anchor")
        out[key] = dict(state=item["state"], anchorRef=anchor)
    return out


def _evaluated(status, entry):
    return dict(evaluation=dict(applicability=APPLICABILITY[status], **_evaluation(entry)))


def explore(entries, known_obligations, registered_cases=None):
    """entries: list of {axis, status, caseRef?, anchorRef?, obligationRefs?, reason?, evaluation?}.

    registered_cases: ids registered in the 33-35 combination records, or None
    when that registry was not supplied (case registration is then unknown).
    """
    known = set(known_obligations or ())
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
        if e.get("evaluation") is not None and e["status"] != "registered":
            raise ValueError("Evaluation requires a registered case")
        by_axis[axis] = e
    case_refs = [e["caseRef"] for e in by_axis.values() if e["status"] == "registered"]
    if len(set(case_refs)) != len(case_refs):
        raise ValueError("Duplicate case reference across axes")
    result = []
    for axis in AXES:
        e = by_axis.get(axis)
        if e is None:
            result.append(dict(axis=axis, status="unexplored", mapping="unmapped", **_evaluated("unexplored", {})))
            continue
        status = e["status"]
        if status == "unknown":
            anchor = None if e.get("anchorRef") is None else _ref(e["anchorRef"], "source anchor")
            result.append(dict(axis=axis, status="unknown", reason=_text(e.get("reason"), "unknown reason"),
                               anchorRef=anchor, mapping="unknown", **_evaluated(status, e)))
            continue
        if status == "not_applicable":
            result.append(dict(axis=axis, status="not_applicable", reason=_text(e.get("reason"), "not_applicable reason"),
                               anchorRef=_ref(e.get("anchorRef"), "source anchor"), mapping="not_required",
                               **_evaluated(status, e)))
            continue
        case = _ref(e.get("caseRef"), "case reference")
        anchor = _ref(e.get("anchorRef"), "source anchor")
        refs = _obligation_refs(e.get("obligationRefs") or [], known)
        if registered_cases is not None and case not in registered_cases:
            raise ValueError("Case is not registered in the combination records")
        result.append(dict(axis=axis, status="registered", caseRef=case, anchorRef=anchor,
                           caseRegistration="unknown" if registered_cases is None else "registered",
                           obligationRefs=refs, mapping="mapped" if refs else "unmapped",
                           behaviorVerified=False, **_evaluated(status, e)))
    return result


def explore_contract(entries, known_obligations, registered_cases, profile_id, spec_version, snapshot, instance_scope):
    """explore() result bound to a profile, spec version, snapshot and instance scope so registration can reject mismatches."""
    return dict(profileId=_text(profile_id, "Profile"), specVersion=_text(spec_version, "Specification version"),
                snapshot=_text(snapshot, "Snapshot"), instanceScope=_text(instance_scope, "Instance scope"),
                axes=explore(entries, known_obligations, registered_cases))


def summary(axes):
    counts = {}
    for a in axes:
        counts[a["status"]] = counts.get(a["status"], 0) + 1
    complete = all(a["status"] == "not_applicable"
                   or (a["status"] == "registered" and a["caseRegistration"] == "registered") for a in axes)
    return dict(counts=counts, complete=complete)


def _explicit_pairs(pairs, known_obligations, registered_cases):
    known = set(known_obligations or ())
    registered_cases = None if registered_cases is None else set(registered_cases)
    out, cases = {}, []
    for p in pairs:
        names = p.get("pair")
        if not isinstance(names, (list, tuple)) or len(names) != 2 or any(a not in AXES for a in names):
            raise ValueError("Pair must name two axes")
        key = tuple(sorted(names, key=AXES.index))
        if key in out:
            raise ValueError("Duplicate pair")
        status = p.get("status")
        if status not in STATUSES:
            raise ValueError("Unsupported status")
        if p.get("evaluation") is not None and status != "registered":
            raise ValueError("Evaluation requires a registered case")
        if status == "registered":
            case = _ref(p.get("caseRef"), "case reference")
            if registered_cases is not None and case not in registered_cases:
                raise ValueError("Case is not registered in the combination records")
            cases.append(case)
            entry = dict(status=status, caseRef=case, anchorRef=_ref(p.get("anchorRef"), "source anchor"),
                         caseRegistration="unknown" if registered_cases is None else "registered",
                         obligationRefs=_obligation_refs(p.get("obligationRefs") or [], known))
        elif status == "not_applicable":
            entry = dict(status=status, reason=_text(p.get("reason"), "not_applicable reason"),
                         anchorRef=_ref(p.get("anchorRef"), "source anchor"))
        else:
            entry = dict(status=status, reason=_text(p.get("reason"), "unknown reason"))
        entry["evaluation"] = _evaluation(p)
        out[key] = entry
    if len(set(cases)) != len(cases):
        raise ValueError("Duplicate case reference across pairs")
    return out


def explore_pairs(axes, profile_id, spec_version, cursor=None, size=10, pairs=None, known_obligations=(),
                  registered_cases=None):
    """Page through every simultaneous pair of the ten axes, with a cursor that keeps the unprocessed remainder.

    A pair is `unexplored` unless its own entry in `pairs` gives it a state. Axis states are carried along for
    display and never decide a pair's state.
    """
    if not all(isinstance(v, str) and v.strip() for v in (profile_id, spec_version)):
        raise ValueError("Profile and specification version are required")
    status = {a["axis"]: a["status"] for a in axes}
    if set(status) != set(AXES) or len(axes) != len(AXES):
        raise ValueError("Axis result must cover every axis once")
    explicit = _explicit_pairs(pairs or [], known_obligations, registered_cases)
    plan = dict(id=f"perf-pairs-{profile_id}", revision=spec_version)
    total = skeleton_count(PAIR_KIND, len(AXES))

    def produce(ordinal):
        pair = skeleton_at(PAIR_KIND, AXES, ordinal)
        e = explicit.get(pair, dict(status="unexplored", evaluation=_evaluation({})))
        return dict(axes=list(pair), axisStates=[status[a] for a in pair], combinationState=e["status"],
                    caseRef=e.get("caseRef"), anchorRef=e.get("anchorRef"), reason=e.get("reason"),
                    caseRegistration=e.get("caseRegistration"), obligationRefs=list(e.get("obligationRefs", [])),
                    evaluation=dict(applicability=APPLICABILITY[e["status"]], **e["evaluation"]))

    items, next_cursor = page(plan, cursor or new_cursor(plan["id"], plan["revision"]), total, produce, size=size)
    return dict(profileId=profile_id, specVersion=spec_version, total=str(total), items=items, cursor=next_cursor)
