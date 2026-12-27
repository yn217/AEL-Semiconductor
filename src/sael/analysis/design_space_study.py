"""EXT-121 candidate (docs/architecture-design-space-exploration-contract.md):
two-axis full enumeration with one fixed evaluation condition.

Candidate only; no schema/API change. Missing measurements are "unknown", and a
Pareto front or ranking is never a proof that constraints are satisfied.
"""
import itertools
import json
import math
import re

_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}")
_OPS = {"<=": lambda v, l: v <= l, ">=": lambda v, l: v >= l,
        "<": lambda v, l: v < l, ">": lambda v, l: v > l}
CONDITION_KEYS = ("scenarioRef", "fidelity", "modelVersion", "seed", "inputRevision")


def _known(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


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
        r = dict(candidateRef=c["id"], bindings=c["bindings"], condition=dict(cond),
                 constraintResults=[], metrics={})
        if m is None:
            r["status"] = "not_run"
        elif json.dumps(m.get("condition"), allow_nan=False, sort_keys=True) != want:
            r["status"] = "stale"
        else:
            vals = {n: (m["metrics"].get(n) if _known(m["metrics"].get(n)) else None) for n in sorted(needed)}
            r["metrics"] = vals
            for con in study.get("constraints", []):
                v = vals[con["metric"]]
                res = "unknown" if v is None else ("pass" if _OPS[con["operator"]](v, con["limit"]) else "fail")
                r["constraintResults"].append(dict(metric=con["metric"], result=res))
            r["status"] = "complete" if all(v is not None for v in vals.values()) else "partial"
        results.append(r)
    comparable = [r for r in results if r["status"] == "complete"
                  and all(x["result"] == "pass" for x in r["constraintResults"])]
    front = sorted(r["candidateRef"] for r in comparable
                   if not any(_dominates(o["metrics"], r["metrics"], study["objectives"])
                              for o in comparable if o is not r))
    for r in results:
        if r not in comparable:
            r["pareto"] = "unjudged"
        else:
            r["pareto"] = "front" if r["candidateRef"] in front else "dominated"
    return dict(studyId=study.get("id"), revision=study.get("revision"), condition=dict(cond),
                enumerated=len(cands), results=results, paretoFront=front,
                unjudged=sorted(r["candidateRef"] for r in results if r["pareto"] == "unjudged"),
                scope="enumerated candidates only",
                note="Pareto front is not proof that constraints are met on the real design; "
                     "unknown/missing values are unjudged, not excluded.")
