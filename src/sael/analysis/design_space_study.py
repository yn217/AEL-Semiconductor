"""EXT-121 candidate (docs/architecture-design-space-exploration-contract.md):
two-axis full enumeration with one fixed evaluation condition.

Candidate only; no schema/API change. Missing measurements are "unknown", and a
Pareto front or ranking is never a proof that constraints are satisfied.
"""
import itertools
import json
import math
import re
from copy import deepcopy

_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}")
_OPS = {"<=": lambda v, l: v <= l, ">=": lambda v, l: v >= l,
        "<": lambda v, l: v < l, ">": lambda v, l: v > l}
CONDITION_KEYS = ("scenarioRef", "fidelity", "modelVersion", "seed", "inputRevision")


def _known(v):
    if type(v) is int:
        return True
    return type(v) is float and math.isfinite(v)


def roofline_upper_bound(compute_peak, bandwidth, intensity):
    """L0 upper bound = min(computePeak, bandwidth*intensity). Not a measurement."""
    for v in (compute_peak, bandwidth, intensity):
        if not _known(v) or v < 0:
            raise ValueError("Invalid roofline input")
    return min(compute_peak, bandwidth * intensity)


def _check_study(study):
    axes = study.get("axes")
    if not isinstance(axes, list) or len(axes) != 2:
        raise ValueError("Exactly two axes are required")
    names = set()
    for a in axes:
        if not isinstance(a.get("id"), str) or not _ID.fullmatch(a["id"]) or a["id"] in names:
            raise ValueError("Invalid axis id")
        names.add(a["id"])
        vals = a.get("values")
        if not a.get("unit") or not isinstance(vals, list) or not vals or len(set(map(repr, vals))) != len(vals):
            raise ValueError("Axis needs a unit and distinct values")
    cond = study.get("condition")
    if not isinstance(cond, dict) or any(not cond.get(k) for k in
            ("scenarioRef", "fidelity", "modelVersion", "inputRevision")):
        raise ValueError("condition requires scenarioRef, fidelity, modelVersion and inputRevision")
    json.dumps(cond, allow_nan=False, sort_keys=True)
    objs = study.get("objectives")
    if not objs or any(o.get("direction") not in ("min", "max") or not o.get("metric") for o in objs):
        raise ValueError("Invalid objectives")
    if len({o["metric"] for o in objs}) != len(objs):
        raise ValueError("Duplicate objective metric")
    for c in study.get("constraints", []):
        if c.get("operator") not in _OPS or not _known(c.get("limit")) or not c.get("metric"):
            raise ValueError("Invalid constraint")


def candidate_id(bindings):
    return "|".join("%s=%s" % (k, bindings[k]) for k in sorted(bindings))


def enumerate_candidates(study):
    _check_study(study)
    a, b = study["axes"]
    out, ids = [], set()
    for x, y in itertools.product(a["values"], b["values"]):
        bindings = {a["id"]: x, b["id"]: y}
        ident = candidate_id(bindings)
        if ident in ids:
            raise ValueError("Candidate IDs collide; use distinct axis values")
        ids.add(ident)
        out.append({"id": ident, "bindings": bindings})
    return out


def _dominates(a, b, objectives):
    better = False
    for o in objectives:
        va, vb = a[o["metric"]], b[o["metric"]]
        if o["direction"] == "max":
            va, vb = -va, -vb
        if va > vb:
            return False
        better = better or va < vb
    return better


def _constraint_result(constraint, values, condition):
    """A measurement is usable only for the declared scenario and fidelity."""
    metric = constraint["metric"]
    for key, constraint_key in (("scenarioRef", "scenarioRef"), ("fidelity", "requiredFidelity")):
        if constraint.get(constraint_key) is not None and constraint[constraint_key] != condition.get(key):
            return dict(metric=metric, result="unknown", reason=constraint_key + " does not match study condition")
    value = values.get(metric)
    if value is None:
        return dict(metric=metric, result="unknown", reason="measurement unavailable")
    return dict(metric=metric, result="pass" if _OPS[constraint["operator"]](value, constraint["limit"]) else "fail")


def _condition_matches(actual, expected):
    try:
        return json.dumps(actual, allow_nan=False, sort_keys=True) == expected
    except (TypeError, ValueError):
        return False


def evaluate(study, measurements):
    """measurements: {candidateId: {"condition": {...}, "metrics": {name: number|None}}}.

    A record whose condition differs from the study's is stale and unjudged.
    """
    cands = enumerate_candidates(study)
    cond = study["condition"]
    ids = {c["id"] for c in cands}
    for k in measurements:
        if k not in ids:
            raise ValueError("Measurement for a candidate outside the study: %s" % k)
    needed = {o["metric"] for o in study["objectives"]} | {c["metric"] for c in study.get("constraints", [])}
    want = json.dumps(cond, allow_nan=False, sort_keys=True)
    results = []
    for c in cands:
        m = measurements.get(c["id"])
        actual = m.get("condition") if isinstance(m, dict) else None
        try:
            actual = json.loads(json.dumps(actual, allow_nan=False, sort_keys=True))
        except (TypeError, ValueError):
            actual = None
        r = dict(candidateRef=c["id"], bindings=c["bindings"], condition=deepcopy(cond),
                 measurementCondition=actual, conditionMatch=None if m is None else _condition_matches(actual, want),
                 constraintResults=[], constraintStatus="unknown", metrics={})
        if m is None:
            r["status"] = "not_run"
        elif not isinstance(m, dict):
            r["status"] = "partial"
        elif not _condition_matches(m.get("condition"), want):
            r["status"] = "stale"
        else:
            measured = m.get("metrics") if isinstance(m.get("metrics"), dict) else {}
            vals = {n: (measured.get(n) if _known(measured.get(n)) else None) for n in sorted(needed)}
            r["metrics"] = vals
            for con in study.get("constraints", []):
                r["constraintResults"].append(_constraint_result(con, vals, cond))
            outcomes = {c["result"] for c in r["constraintResults"]}
            r["constraintStatus"] = ("fail" if "fail" in outcomes else "unknown" if "unknown" in outcomes else
                                     "pass" if outcomes else "not_required")
            r["status"] = ("complete" if all(v is not None for v in vals.values()) and
                           "unknown" not in outcomes else "partial")
        results.append(r)
    comparable = [r for r in results if r["status"] == "complete"
                  and all(x["result"] == "pass" for x in r["constraintResults"])]
    front = sorted(r["candidateRef"] for r in comparable
                   if not any(_dominates(o["metrics"], r["metrics"], study["objectives"])
                              for o in comparable if o is not r))
    for r in results:
        if r["constraintStatus"] == "fail":
            r["pareto"] = "infeasible"
        elif r not in comparable:
            r["pareto"] = "unjudged"
        else:
            r["pareto"] = "front" if r["candidateRef"] in front else "dominated"
    return dict(studyId=study.get("id"), revision=study.get("revision"), condition=dict(cond),
                enumerated=len(cands), results=results, paretoFront=front,
                unjudged=sorted(r["candidateRef"] for r in results if r["pareto"] == "unjudged"),
                infeasible=sorted(r["candidateRef"] for r in results if r["pareto"] == "infeasible"),
                scope="enumerated candidates only",
                note="Pareto front is not proof that constraints are met on the real design; "
                     "unknown/missing values are unjudged, not excluded.")
