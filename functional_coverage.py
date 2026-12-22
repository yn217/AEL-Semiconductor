"""Functional coverage bin aggregation (docs/57 section 9.2).

Pure and conservative: the normal-bin denominator is fixed by the definition,
unmeasured bins never count as 0 hit, and a final rate is withheld while any
normal bin is unmeasured. Tool-specific weight/goal/merge data is kept raw.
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
