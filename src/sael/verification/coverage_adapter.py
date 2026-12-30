"""Read-only normalizer for a fixed functional-coverage report (REM-038, docs/57 section 9).

The input is a neutral, already-written JSON report (candidate shape, not a tool-specific parser and
not an adopted schema). Nothing is executed. Each (definition digest, instance) scope is aggregated
separately by functional_coverage.aggregate and never merged with another digest (FCOV-D06). Tool
numbers are kept raw next to the recomputed ones. A report for another snapshot/profile or of another
kind (e.g. formal) is refused. Coverage hits are not checkpoint results.
"""
from functional_coverage import aggregate

KIND = "coverage"
UNCOUNTED_PROVENANCE = ("demo", "synthetic", "not_run", "not_implemented")
COUNTABLE_PROVENANCE = ("tool", "imported", "local")


def _scope(scope, run_id, profile_id, snapshot_id, countable):
    if not isinstance(scope, dict):
        raise ValueError("scope must be an object")
    digest, instance = scope.get("definitionDigest"), scope.get("instanceRef")
    if not all(isinstance(v, str) and v for v in (digest, instance)):
        raise ValueError("definitionDigest and instanceRef are required")
    bins, measurements = scope.get("bins"), scope.get("measurements") or []
    if not isinstance(bins, list) or not all(isinstance(b, dict) and isinstance(b.get("id"), str) for b in bins):
        raise ValueError("bins must be a list of objects with an id")
    if not isinstance(measurements, list) or not all(isinstance(m, dict) for m in measurements):
        raise ValueError("measurements must be a list of objects")
    if any(not isinstance(m.get("binRef"), str) or not m["binRef"]
           or m.get("status") is not None and not isinstance(m["status"], str)
           for m in measurements):
        raise ValueError("measurements need a binRef and a string status")
    if len({b["id"] for b in bins}) != len(bins):
        raise ValueError("duplicate bin id")
    other_runs = sorted({str(m.get("runId")) for m in measurements if m.get("runId") != run_id})
    kept = [m for m in measurements if m.get("runId") == run_id]
    if not countable:
        kept = [dict(m, provenance="synthetic") for m in kept]
    result = aggregate(bins, kept, definition_digest=digest, instance_ref=instance, profile=profile_id,
                       snapshot_id=snapshot_id, tool_reported=scope.get("toolReported"))
    result["rejectedMeasurements"] += [dict(binRef=m.get("binRef"), runId=m.get("runId"), reason="run_mismatch")
                                       for m in measurements if m.get("runId") != run_id]
    result["otherRuns"] = other_runs
    result["origin"] = "functional_coverage"
    return result


def normalize_report(report, snapshot_id, profile_id):
    if not isinstance(report, dict) or report.get("kind") != KIND:
        raise ValueError("Not a coverage report")
    if (report.get("snapshotId"), report.get("profileId")) != (snapshot_id, profile_id):
        raise ValueError("Report belongs to another snapshot or profile")
    run_id = report.get("runId")
    if not isinstance(run_id, str) or not run_id:
        raise ValueError("runId is required")
    if not isinstance(report.get("scopes") or [], list):
        raise ValueError("scopes must be a list")
    provenance = report.get("provenance")
    countable = (isinstance(provenance, str) and provenance.strip().lower() in COUNTABLE_PROVENANCE)
    scopes, rejected, seen = [], [], set()
    for index, entry in enumerate(report.get("scopes") or []):
        try:
            if not isinstance(entry, dict) or not all(
                    isinstance(entry.get(k), str) and entry[k] for k in ("definitionDigest", "instanceRef")):
                raise ValueError("definitionDigest and instanceRef are required")
            key = (entry["definitionDigest"], entry["instanceRef"])
            if key in seen:
                raise ValueError("duplicate scope")
            scopes.append(_scope(entry, run_id, profile_id, snapshot_id, countable))
            seen.add(key)
        except ValueError as error:
            rejected.append(dict(index=index, reason=str(error)))
    return dict(kind=KIND, snapshotId=snapshot_id, profileId=profile_id, runId=run_id, tool=report.get("tool"),
                toolVersion=report.get("toolVersion"), sourceProvenance=provenance, countable=countable,
                scopes=scopes, rejected=rejected,
                unsupported=["merge_across_runs", "merge_across_definition_digests", "tool_native_formats"],
                verified=False)
