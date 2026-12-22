"""Code coverage shortfall judgement (docs/58 9.3).

Each metric is evaluated independently from its own regions; no cross-metric
averaging and no inference of specification-obligation satisfaction.
"""
METRICS = ("line", "statement", "branch", "condition", "toggle", "fsm")
STATES = ("covered", "hit0", "unmeasured", "unreachable_candidate", "excluded", "unknown")


def _classify(measurements, exclusions):
    """Return (state, reason) for one region."""
    if len(measurements) > 1 and len({repr(sorted(m.items())) for m in measurements}) > 1:
        return "unknown", "conflicting measurements"
    m = measurements[0] if measurements else None
    if m is None:
        return "unmeasured", "no measurement"
    status, hits = m.get("status"), m.get("hitCount")
    if status in ("excluded", "unreachable"):
        ex = exclusions.get(m.get("exclusionRef"))
        if not ex:
            return "unknown", f"{status} without exclusion record"
        if status == "unreachable" and not (ex.get("formalEvidenceRef") or ex.get("humanRationale")):
            return "unknown", "unreachable needs formal evidence or human rationale"
        if ex.get("approval") != "approved":
            if status == "unreachable":
                return "unreachable_candidate", "candidate pending approval"
            return "unknown", "exclusion not approved"
        if hits:
            return "unknown", "excluded region has hits"
        return "excluded", "approved exclusion"
    if status == "unmeasured" or hits is None:
        return "unmeasured", "not measured"
    if not isinstance(hits, int) or isinstance(hits, bool) or hits < 0:
        return "unknown", "invalid hitCount"
    return ("covered", "") if hits > 0 else ("hit0", "measured zero")


def evaluate(regions, measurements=(), exclusions=()):
    """regions: SourceRegion dicts; measurements: RegionMeasurement dicts."""
    by_region, excl = {}, {e["id"]: e for e in exclusions}
    for m in measurements:
        by_region.setdefault(m["regionRef"], []).append(m)
    seen, metrics = set(), {k: {s: 0 for s in STATES} for k in METRICS}
    details, unsupported = [], []
    for r in regions:
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        kind = r.get("metricKind")
        state, reason = _classify(by_region.get(r["id"], []), excl)
        if kind not in metrics:
            unsupported.append(r["id"])
            state, reason = "unknown", f"unsupported metricKind {kind!r}"
        else:
            metrics[kind][state] += 1
        details.append(dict(regionRef=r["id"], metricKind=kind, state=state, reason=reason))
    out = {}
    for kind, c in metrics.items():
        total = sum(c.values())
        denom = total - c["excluded"]
        short = total - c["covered"] - c["excluded"]
        out[kind] = dict(counts=c, total=total, shortfall=short,
                         status="not_evaluated" if not total else "shortfall" if short else "complete",
                         percent=round(100 * c["covered"] / denom, 2) if denom else None)
    return dict(metrics=out, regions=details, unsupportedRegions=unsupported,
                specObligationSatisfaction="unknown")
