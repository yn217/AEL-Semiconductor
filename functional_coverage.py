"""Functional coverage bin aggregation (docs/57 section 9.2) and
bin -> obligation mapping rules (docs/57 section 9.3).

Aggregation is pure and conservative: the normal-bin denominator is fixed by
the definition, unmeasured bins never count as 0 hit, and a final rate is
withheld while any normal bin is unmeasured. Tool-specific weight/goal/merge
data is kept raw.

Mapping: a bin hit only observes a stimulus condition; it never proves
expected-value correctness. Links count only when approved for the same profile
and definition digest. Unobserved is never unreachable. Missing required
combinations are plan-gap candidates, not confirmed gaps. Insufficient grounds
yield "unknown".
"""

KINDS = {"normal", "ignore", "illegal"}


def _classify(bin_def, items):
    """Return (state, hit) where state is covered/uncovered/unmeasured."""
    if len(items) > 1:
        return "unmeasured", "conflicting_measurements"
    if not items:
        return "unmeasured", "missing"
    item = items[0]
    status = item.get("status")
    if status != "measured":
        return "unmeasured", status if status in {"not_collected", "unsupported", "unknown"} else "unknown"
    hit = item.get("hitCount")
    if isinstance(hit, bool) or not isinstance(hit, int) or hit < 0:
        return "unmeasured", "invalid_hit_count"
    return ("measured", hit)


def aggregate(bins, measurements, *, definition_digest, instance_ref, profile, tool_reported=None):
    """Aggregate one (definition digest, instance, profile) scope.

    bins: BinDefinition dicts; cross bins are used as given (parentRef = cross id),
    nothing is generated or excluded here. measurements: CoverageMeasurement dicts.
    """
    by_bin, rejected = {}, []
    for m in measurements:
        if m.get("definitionDigest") != definition_digest or m.get("instanceRef") != instance_ref:
            rejected.append({"binRef": m.get("binRef"), "runId": m.get("runId"), "reason": "scope_mismatch"})
        else:
            by_bin.setdefault(m.get("binRef"), []).append(m)
    known = {b["id"] for b in bins}
    rejected += [{"binRef": ref, "runId": m.get("runId"), "reason": "undefined_bin"}
                 for ref, items in by_bin.items() if ref not in known for m in items]

    rows, normal, unclassified = [], [], []
    ignore, illegal = [], []
    for b in bins:
        kind = b.get("kind")
        state, detail = _classify(b, by_bin.get(b["id"], []))
        row = {"binRef": b["id"], "parentRef": b.get("parentRef"), "kind": kind, "weight": b.get("weight"),
               "atLeast": b.get("atLeast"), "state": state}
        if state == "measured":
            row["hitCount"] = detail
            at_least = b.get("atLeast")
            if kind == "normal":
                if isinstance(at_least, bool) or not isinstance(at_least, int) or at_least < 1:
                    row["state"] = "unmeasured"
                    row["reason"] = "atLeast_undefined"
                else:
                    row["state"] = "covered" if detail >= at_least else "zero_hit" if detail == 0 else "below_goal"
        else:
            row["hitCount"] = None
            row["reason"] = detail
        rows.append(row)
        if kind == "normal":
            normal.append(row)
        elif kind == "ignore":
            ignore.append(row)
        elif kind == "illegal":
            illegal.append(row)
        else:
            unclassified.append(b["id"])

    covered = sum(r["state"] == "covered" for r in normal)
    unmeasured = [r["binRef"] for r in normal if r["state"] == "unmeasured"]
    total = len(normal)
    complete = not unmeasured and not unclassified
    result = {
        "scope": {"definitionDigest": definition_digest, "instanceRef": instance_ref, "profile": profile},
        "normal": {"denominator": total, "knownCovered": covered, "unmeasured": len(unmeasured),
                   "unmeasuredBins": unmeasured,
                   "simpleBinRate": (round(100 * covered / total, 2) if total else None) if complete else None,
                   "rateStatus": "final" if complete and total else "undetermined"},
        "ignore": {"count": len(ignore), "excludedFromDenominator": True},
        "illegal": {"count": len(illegal), "excludedFromDenominator": True,
                    "hits": [{"binRef": r["binRef"], "hitCount": r["hitCount"]}
                             for r in illegal if r["state"] == "measured" and r["hitCount"] > 0],
                    "unmeasured": [r["binRef"] for r in illegal if r["state"] == "unmeasured"]},
        "unclassifiedBins": unclassified,
        "rejectedMeasurements": rejected,
        "bins": rows,
        "toolReported": tool_reported,
    }
    return result


def _is_count(value):
    return isinstance(value, int) and not isinstance(value, bool)


def observation(bin_def, measurement):
    """Observation of one bin; never returns 'unreachable'."""
    if bin_def is None:
        return "undefined"
    if bin_def.get("kind", "normal") != "normal":
        return "excluded"
    if measurement is None:
        return "unmeasured"
    status = measurement.get("status")
    if status in {"not_collected", "unsupported"}:
        return status
    if status != "measured":
        return "unknown"
    hits = measurement.get("hitCount")
    at_least = bin_def.get("atLeast", 1)
    if not _is_count(hits) or hits < 0 or not _is_count(at_least) or at_least < 1:
        return "unknown"
    return "hit" if hits >= at_least else "zero"


def link_state(link, review, *, profile, definition_digest):
    """'approved' only for an approved review matching profile and digest."""
    if review is None or review.get("decision") != "approved":
        return "unapproved"
    if link.get("profileId") != profile or link.get("definitionDigest") != definition_digest:
        return "stale"
    return "approved"


def map_obligations(links, bins, measurements, reviews, *, profile, definition_digest):
    """Per-obligation result. 'stimulusObserved' is never a verification verdict."""
    bins_by_id = {b["id"]: b for b in bins}
    meas = {m["binRef"]: m for m in measurements
            if m.get("definitionDigest", definition_digest) == definition_digest}
    out = {}
    for link in links:
        state = link_state(link, reviews.get(link["id"]), profile=profile,
                           definition_digest=definition_digest)
        obs = observation(bins_by_id.get(link["binRef"]), meas.get(link["binRef"]))
        row = out.setdefault(link["obligationId"], dict(
            obligationId=link["obligationId"], bins=[], stimulusObserved="unknown",
            verified=False, expectedValueEvidence="not_established"))
        row["bins"].append(dict(binRef=link["binRef"], linkState=state, observation=obs))
    for row in out.values():
        counted = [b["observation"] for b in row["bins"] if b["linkState"] == "approved"]
        if counted and all(o == "hit" for o in counted):
            row["stimulusObserved"] = "observed"
        elif counted and all(o == "zero" for o in counted):
            row["stimulusObserved"] = "unobserved"
        else:
            row["stimulusObserved"] = "unknown"
    return out


def plan_gap_candidates(required, definition_bin_ids):
    """Required combinations absent from the covergroup -> candidates (not confirmed).

    definition_bin_ids=None means the definition is unavailable -> unknown.
    """
    out = []
    for req in required:
        if definition_bin_ids is None:
            state = "unknown"
        elif req["binId"] in definition_bin_ids:
            continue
        else:
            state = "plan_gap_candidate"
        out.append(dict(obligationId=req["obligationId"], binId=req["binId"], state=state,
                        approved=False))
    return out
