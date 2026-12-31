"""docs/48 9.4: Core-side view model for budget vs measured, distribution, timeline, stall candidates."""
from decimal import Decimal, InvalidOperation

import re

import evaluation_window
from performance_contract import LATENCY_BASES, PERCENTILE_METHODS

OPS = {"<=": lambda v, l: v <= l, ">=": lambda v, l: v >= l, "<": lambda v, l: v < l, ">": lambda v, l: v > l}
PERCENTILE_AGGREGATION = re.compile(r"^p\d+(\.\d+)?$", re.IGNORECASE)
TIME_UNITS = ("ps", "ns", "us", "ms", "s", "cycles")


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        n = Decimal(str(value))
    except InvalidOperation:
        return None
    return n if n.is_finite() else None


def _unknown(reason, **extra):
    return dict(status="unknown", reason=reason, **extra)


def _definition_gap(budget, m):
    """Percentile needs the same declared method on both sides; time units need the same latency basis;
    cycle counts need the same clock domain on both sides, since cycles from different domains are not comparable."""
    if PERCENTILE_AGGREGATION.match(str(budget.get("aggregation"))):
        method = budget.get("percentileMethod")
        if method not in PERCENTILE_METHODS or m.get("percentileMethod") != method:
            return "percentile-method-required"
    if budget.get("unit") in TIME_UNITS:
        basis = budget.get("latencyBasis")
        if basis not in LATENCY_BASES or m.get("latencyBasis") != basis:
            return "latency-basis-required"
    if budget.get("unit") == "cycles":
        domain = budget.get("clockDomain")
        if not domain or m.get("clockDomain") != domain:
            return "clock-domain-required"
    return None


def _anchors(item):
    refs = item.get('sourceAnchorRefs')
    return [r for r in refs if isinstance(r, str) and r] if isinstance(refs, list) else []


def budget_vs_measured(budgets, measurements, snapshot, profile, window=None):
    """Compare each budget with measurements of the same metric, aggregation, unit, snapshot and profile.

    When `window` (evaluation_window.make_window) is given, a measurement is judged only if bound to that fixed window.
    """
    rows = []
    for budget in budgets:
        base = dict(budgetId=budget.get("id"), metricRef=budget.get("metricRef"), anchorRefs=_anchors(budget))
        limit = _num(budget.get("limit"))
        op = budget.get("comparison")
        if (budget.get('snapshot', snapshot) != snapshot or budget.get('profile', profile) != profile):
            rows.append(dict(base, **_unknown('stale_budget_snapshot_or_profile')))
            continue
        if (limit is None or op not in OPS or not budget.get('metricRef') or
                not budget.get('aggregation') or not budget.get('unit')):
            rows.append(dict(base, **_unknown("budget_undefined")))
            continue
        matches = [m for m in measurements if m.get("metricRef") == budget.get("metricRef")]
        if not matches:
            rows.append(dict(base, **_unknown("measurement_missing")))
            continue
        for m in matches:
            row = dict(base, measurementId=m.get("id"), aggregation=m.get("aggregation"))
            value = _num(m.get("value"))
            kind = m.get("kind")
            ok, why = (True, "") if window is None else evaluation_window.judge(m, window)
            if kind == "model" or (window is not None and kind != "measured"):
                rows.append(dict(row, **_unknown("not_measured_value")))
            elif not ok:
                rows.append(dict(row, **_unknown("evaluation_window_not_applicable", detail=why)))
            elif m.get("snapshot") != snapshot or m.get("profile") != profile:
                rows.append(dict(row, **_unknown("stale_snapshot_or_profile")))
            elif m.get("aggregation") != budget.get("aggregation"):
                rows.append(dict(row, **_unknown("aggregation_mismatch")))
            elif m.get("unit") != budget.get("unit"):
                rows.append(dict(row, **_unknown("unit_mismatch")))
            elif _definition_gap(budget, m):
                rows.append(dict(row, **_unknown(_definition_gap(budget, m))))
            elif value is None or type(m.get('sampleCount')) is not int or m['sampleCount'] <= 0:
                rows.append(dict(row, **_unknown("measurement_undefined")))
            else:
                rows.append(dict(row, status="pass" if OPS[op](value, limit) else "fail",
                                 value=str(value), limit=str(limit), margin=str(limit - value),
                                 source=m.get("source"), environment=m.get("environment")))
    return rows


def distribution(samples, bins=10):
    """Histogram of raw samples; empty or non-numeric input is unknown, not zero."""
    values = [_num(s) for s in samples or []]
    if not values or any(v is None for v in values) or not 1 <= bins <= 1000:
        return _unknown("samples_missing_or_invalid")
    lo, hi = min(values), max(values)
    width = (hi - lo) / bins if hi > lo else Decimal(1)
    counts = [0] * bins
    for v in values:
        counts[min(int((v - lo) / width), bins - 1)] += 1
    return dict(status="ok", sampleCount=len(values), min=str(lo), max=str(hi),
                binWidth=str(width), counts=counts)


def timeline(transactions):
    """Order transactions by request time; missing times or open responses stay explicit."""
    rows, unknown = [], []
    for t in transactions:
        start = _num(t.get("requestNs"))
        if start is None:
            unknown.append(dict(id=t.get("id"), reason="request_time_missing"))
            continue
        end = _num(t.get("responseNs"))
        rows.append(dict(id=t.get("id"), requestNs=str(start), anchorRefs=_anchors(t),
                         responseNs=None if end is None else str(end),
                         latencyNs=None if end is None or end < start else str(end - start),
                         latencyBasis=None if end is None or end < start else "request-response",
                         status="complete" if end is not None and end >= start else "incomplete"))
    rows.sort(key=lambda r: (Decimal(r["requestNs"]), str(r["id"])))
    return dict(items=rows, unknown=unknown)


def stall_candidates(stalls):
    """Group stalls per resource. Causality is asserted only with evidence references."""
    groups = {}
    for s in stalls:
        resource = s.get("resource")
        if not resource:
            continue
        g = groups.setdefault(resource, dict(resource=resource, stallCount=0, evidenceRefs=[], anchorRefs=[]))
        g["stallCount"] += 1
        for anchor in _anchors(s):
            if anchor not in g["anchorRefs"]:
                g["anchorRefs"].append(anchor)
        for ref in s.get("evidenceRefs") or []:
            if ref not in g["evidenceRefs"]:
                g["evidenceRefs"].append(ref)
    out = []
    for g in groups.values():
        g["causality"] = "evidenced" if g["evidenceRefs"] else "unknown"
        g["label"] = "candidate"
        out.append(g)
    return sorted(out, key=lambda g: (-g["stallCount"], g["resource"]))


def view_for(root, target_profile=None, target_snapshot=None, window=None):
    """Recorded candidate fixture under root/fixture.json -> view; None when unreadable.
    A different target profile gives profile_mismatch with no rows; a different snapshot makes recorded measurements stale.
    `window` (evaluation_window.window_from_spec) is the evaluation window every measurement must be bound to."""
    import json
    from pathlib import Path
    try:
        data = json.loads((Path(root) / "fixture.json").read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("profile") or not data.get("snapshot"):
        return None
    meta = dict(fixtureId=data.get("fixtureId"), provenance=data.get("provenance", "unspecified"))
    if target_profile is not None and target_profile != data["profile"]:
        return dict(meta, status="profile_mismatch", reason="fixture profile %r != requested %r" % (data["profile"], target_profile),
                    budgets=[], distribution=_unknown("profile_mismatch"), timeline=dict(items=[], unknown=[]), stallCandidates=[])
    view = build_view(dict(data, evaluationWindow=window), target_snapshot or data["snapshot"], data["profile"])
    return dict(meta, status="ok", **view)


def build_view(data, snapshot, profile):
    """Single entry point so the Viewer renders Core results without recomputing them."""
    if not snapshot or not profile:
        raise ValueError("snapshot and profile are required")
    window = data.get("evaluationWindow")
    stale_source = (("snapshot" in data and data["snapshot"] != snapshot)
                    or ("profile" in data and data["profile"] != profile))
    return dict(snapshot=snapshot, profile=profile,
                evaluationResults=None if window is None or stale_source else evaluation_window.report_for(
                    data.get("measurements", []), window, snapshot, profile, snapshot_field="snapshot", profile_field="profile"),
                evaluationWindow=None if window is None else dict(
                    id=window.get("id"), key=window.get("key"), fixed=window.get("fixed"), missing=window.get("missing")),
                budgets=([dict(budgetId=b.get("id"), metricRef=b.get("metricRef"), anchorRefs=_anchors(b),
                               **_unknown("stale_snapshot_or_profile")) for b in data.get("budgets", [])]
                         if stale_source else budget_vs_measured(data.get("budgets", []), data.get("measurements", []),
                                                                 snapshot, profile, window)),
                distribution=_unknown("stale_source_snapshot_or_profile") if stale_source else distribution(data.get("samples")),
                timeline=dict(items=[], unknown=[]) if stale_source else timeline(data.get("transactions", [])),
                stallCandidates=[] if stale_source else stall_candidates(data.get("stalls", [])))
