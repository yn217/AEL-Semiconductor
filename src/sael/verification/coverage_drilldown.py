"""Coverage dashboard operations: scope digest, metric drill-down, scoped CSV."""
import csv
import hashlib
import io
import json
from collections import OrderedDict

from coverage_report import report

METRICS = ("applicability", "plan", "implementation", "evaluated", "passed")


def scope_digest(model, run_id=None, requirement_ids=None):
    scope = dict(snapshotId=model.snapshot_id, profileId=model.profile, runId=run_id,
                 requirementIds=None if requirement_ids is None else sorted(requirement_ids))
    return hashlib.sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()


def _breakdown(rows):
    counts = dict(applicable=0, na=0, undecided=0)
    for row in rows:
        counts[{"applicable": "applicable", "NA": "na"}.get(row["applicability"], "undecided")] += 1
    return counts


def _checkpoint_index(model):
    refs = {}
    for pattern in model.by_kind["VerificationPattern"]:
        if model.profile not in pattern["profiles"] or pattern.get("lifecycle") == "deprecated":
            continue
        for cp in pattern["expected"]:
            for obligation in cp["obligationRefs"]:
                refs.setdefault(obligation, []).append(dict(patternId=pattern["id"], checkpointId=cp["id"]))
    return refs


def metric_members(model, metric, run_id=None, requirement_ids=None, *, expected_digest=None):
    """List members of one metric. Rows outside the denominator are marked, never counted as unmet."""
    if metric not in METRICS:
        raise ValueError("invalid coverage metric")
    digest = scope_digest(model, run_id, requirement_ids)
    if expected_digest is not None and expected_digest != digest:
        raise ValueError("scopeDigest mismatch: refetch the aggregate for the current filters")
    result = report(model, "obligation", run_id, requirement_ids=requirement_ids)
    checkpoints = _checkpoint_index(model)
    members = []
    for row in result["rows"]:
        if metric == "applicability":
            in_denominator, met = True, row["applicability"] != "undecided"
        else:
            in_denominator = row["applicability"] == "applicable"
            met = in_denominator and row[metric]
        members.append(dict(
            requirementId=row["requirementId"], acceptanceId=row["acceptanceId"],
            obligationId=row["obligationId"], inDenominator=in_denominator, met=bool(met),
            unknown=row["applicability"] == "undecided", reasons=row["reasons"],
            checkpoints=[cp for cp in checkpoints.get(row["obligationId"], [])
                         if cp["patternId"] in row["patternIds"]],
            compare=dict(requirementId=row["requirementId"], obligationId=row["obligationId"])))
    breakdown = _breakdown(result["rows"])
    rate = result["summary"]["rates"].get(metric)
    if metric != "applicability" and breakdown["undecided"]:
        # The aggregate dashboard has no denominator until applicability is resolved.
        rate = dict(numerator=None, denominator=None, percent=None)
    return dict(scopeDigest=digest, metricKind=metric, profileId=model.profile, runId=run_id,
                rate=rate, denominatorBreakdown=breakdown,
                unknownCount=sum(m["unknown"] for m in members), members=members)


def _filtered(data, state):
    if state == "all":
        return data["members"]
    if state not in ("unknown", "excluded", "met", "missing"):
        raise ValueError("Invalid coverage state")
    return [m for m in data["members"] if state == (
        "unknown" if m["unknown"] else "excluded" if not m["inDenominator"] else
        "met" if m["met"] else "missing")]


def export_csv(model, metric, run_id=None, requirement_ids=None, *, state="all"):
    data = metric_members(model, metric, run_id, requirement_ids)
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    rate = data["rate"] or {}
    writer.writerow(["# scopeDigest", data["scopeDigest"]])
    writer.writerow(["# profileId", data["profileId"]])
    writer.writerow(["# runId", data["runId"] or ""])
    writer.writerow(["# metric", metric])
    if state != "all":
        writer.writerow(["# memberFilter", state])
    writer.writerow(["# numerator", "" if rate.get("percent") is None else rate["numerator"]])
    writer.writerow(["# denominator", "" if not rate.get("denominator") else rate["denominator"]])
    for key, value in data["denominatorBreakdown"].items():
        writer.writerow([f"# denominator.{key}", value])
    writer.writerow(["# unknownCount", data["unknownCount"]])
    writer.writerow(["requirementId", "acceptanceId", "obligationId", "inDenominator", "met", "unknown", "reasons"])
    for m in _filtered(data, state):
        writer.writerow([m["requirementId"], m["acceptanceId"], m["obligationId"] or "",
                         m["inDenominator"], m["met"], m["unknown"], ";".join(m["reasons"])])
    return out.getvalue()


def member_page(model, metric, run_id=None, requirement_ids=None, *, expected_digest, offset=0, limit=100, state="all"):
    """Page a pinned projection. Caller holds the model's coverage lock."""
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid coverage page")
    if expected_digest != scope_digest(model, run_id, requirement_ids):
        raise ValueError("scopeDigest mismatch: refetch the aggregate for the current filters")
    cache = getattr(model, "_coverage_drill_cache", None)
    if cache is None:
        cache = model._coverage_drill_cache = OrderedDict()
    key = (metric, run_id, tuple(sorted(requirement_ids)) if requirement_ids is not None else None)
    data = cache.get(key)
    if data is None:
        data = metric_members(model, metric, run_id, requirement_ids, expected_digest=expected_digest)
        if len(data["members"]) <= 20_000:
            cache[key] = data
            while len(cache) > 4:
                cache.popitem(last=False)
    elif key in cache:
        cache.move_to_end(key)
    selected = _filtered(data, state)
    total = len(selected)
    return dict(data, members=selected[offset:offset + limit], total=total,
                allCount=len(data["members"]), memberFilter=state,
                nextOffset=offset + limit if offset + limit < total else None)
