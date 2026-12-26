"""MetricSlice aggregation for the coverage dashboard (docs/72 6.2).

Counting units come from the caller's members (docs/24/57/58); nothing is
inferred here. Evidence that is missing, stale or synthetic never counts.
"""
import hashlib
import json

STATUSES = {"met", "unmet", "excluded", "unknown", "stale", "synthetic"}


def scope_digest(scope):
    raw = json.dumps(scope, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def metric_slice(scope, metric_kind, members, aggregation_policy_ref):
    """members: [{ref, status}]. A waiver never turns an unmet member into met."""
    if not metric_kind or not aggregation_policy_ref:
        raise ValueError("metricKind and aggregationPolicyRef are required")
    counts = dict.fromkeys(STATUSES, 0)
    refs, seen = [], set()
    for m in members:
        if m.get("status") not in STATUSES or not isinstance(m.get("ref"), str) or not m["ref"] or m["ref"] in seen:
            raise ValueError("invalid or duplicate member: %r" % (m,))
        counts[m["status"]] += 1
        refs.append(m["ref"])
        seen.add(m["ref"])
    denominator = counts["met"] + counts["unmet"]
    out = dict(scopeDigest=scope_digest(scope), metricKind=metric_kind,
               excludedCount=counts["excluded"], unknownCount=counts["unknown"],
               staleCount=counts["stale"], syntheticCount=counts["synthetic"],
               memberRefs=refs, aggregationPolicyRef=aggregation_policy_ref)
    if denominator:
        out.update(numerator=counts["met"], denominator=denominator)
    return out


def rate(slice_):
    """None (no rate) when the denominator is absent or 0."""
    den = slice_.get("denominator")
    return None if not den else slice_["numerator"] / den


def combine(slices):
    """Sum slices only when metric, scope and policy are identical; never average."""
    slices = list(slices)
    if not slices:
        raise ValueError("nothing to combine")
    keys = {(s["metricKind"], s["scopeDigest"], s["aggregationPolicyRef"]) for s in slices}
    if len(keys) != 1:
        raise ValueError("refusing to combine different metric, scope or policy")
    refs = [r for s in slices for r in s["memberRefs"]]
    if len(set(refs)) != len(refs):
        raise ValueError("member counted twice")
    out = dict(slices[0], memberRefs=refs)
    for k in ("excludedCount", "unknownCount", "staleCount", "syntheticCount"):
        out[k] = sum(s[k] for s in slices)
    out.pop("numerator", None), out.pop("denominator", None)
    parts = [s for s in slices if s.get("denominator")]
    if parts:
        out.update(numerator=sum(s["numerator"] for s in parts),
                   denominator=sum(s["denominator"] for s in parts))
    return out
