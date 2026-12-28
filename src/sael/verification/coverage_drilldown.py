"""Coverage dashboard operations: scope digest, metric drill-down, scoped CSV."""
import csv
import hashlib
import io
import json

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


def export_csv(model, metric, run_id=None, requirement_ids=None):
    data = metric_members(model, metric, run_id, requirement_ids)
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    rate = data["rate"] or {}
    writer.writerow(["# scopeDigest", data["scopeDigest"]])
    writer.writerow(["# profileId", data["profileId"]])
    writer.writerow(["# runId", data["runId"] or ""])
    writer.writerow(["# metric", metric])
    writer.writerow(["# numerator", "" if rate.get("percent") is None else rate["numerator"]])
    writer.writerow(["# denominator", "" if not rate.get("denominator") else rate["denominator"]])
    for key, value in data["denominatorBreakdown"].items():
        writer.writerow([f"# denominator.{key}", value])
    writer.writerow(["# unknownCount", data["unknownCount"]])
    writer.writerow(["requirementId", "acceptanceId", "obligationId", "inDenominator", "met", "unknown", "reasons"])
    for m in data["members"]:
        writer.writerow([m["requirementId"], m["acceptanceId"], m["obligationId"] or "",
                         m["inDenominator"], m["met"], m["unknown"], ";".join(m["reasons"])])
    return out.getvalue()
