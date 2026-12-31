"""docs/58 9.4: snapshot-pinned read payload for the code coverage GUI.

Local candidate files may be registered under .sael-workbench/code-coverage/*.json.
They remain candidates and require a matching current execution record. No source or
report is modified. A supplied report of another snapshot/profile is rejected.
"""
def read_view(snapshot_id, profile_id, line_counts, report=None):
    base = dict(snapshotId=snapshot_id, profileId=profile_id, lineCounts=dict(line_counts or {}))
    if report is None:
        return dict(base, status="unknown", reason="report_not_registered", report=None)
    if not isinstance(report, dict) or not report.get("runId"):
        return dict(base, status="rejected", reason="invalid_report", report=None)
    for key, expected in (("snapshot", snapshot_id), ("profile", profile_id)):
        if report.get(key) != expected:
            return dict(base, status="rejected", reason=f"{key}_mismatch", report=None)
    return dict(base, status="ok", reason=None, report=report)


def read_registered_view(model, line_counts, run_id=None):
    """Read explicitly registered local candidates and require current execution evidence."""
    from sael.source.model_loader import safe_path, load_code_coverage_candidate

    # Stale sources must not produce source jumps or RTL gutter highlights.
    stale = set(getattr(model, 'stale', ()))
    counts = {ref: count for ref, count in (line_counts or {}).items() if ref not in stale}
    base = read_view(model.snapshot_id, model.profile, counts)
    base.update(runs=[], diagnostics=[])
    try:
        root = safe_path(model.root, ".sael-workbench/code-coverage")
    except (ValueError, OSError):
        return dict(base, status="rejected", reason="unsafe_registration_directory")
    if not root.exists():
        return base
    paths = sorted(root.glob("*.json"))
    if len(paths) > 100:
        return dict(base, status="rejected", reason="report_limit_exceeded")
    reports, duplicates = {}, set()
    for path in paths:
        try:
            path = safe_path(model.root, path.relative_to(model.root).as_posix())
            if not path.is_file() or path.stat().st_size > 8 * 1024 * 1024:
                raise ValueError("report too large or unavailable")
            doc = load_code_coverage_candidate(path)
            report = doc["report"]
            rid = report["runId"]
            if (doc["snapshotId"], doc["profileId"]) != (model.snapshot_id, model.profile):
                base["diagnostics"].append(dict(file=path.name, reason="snapshot_or_profile_mismatch"))
                continue
            evidence = [r for r in model.by_kind.get("EvidenceRun", []) if r.get("runId") == rid
                        and r.get("profileId") == model.profile and r.get("lifecycle") != "deprecated"
                        and r.get("provenance") in ("real", "imported")
                        and r.get("endedAt") and any(result.get("status") in ("pass", "fail", "inconclusive")
                                                    for result in r.get("results", []))
                        and getattr(model, "runs", {}).get(r["id"]) == "current"
                        and r.get("tool", {}).get("name") == report["toolId"]
                        and r.get("tool", {}).get("version") == report["toolVersion"]]
            if len(evidence) != 1:
                base["diagnostics"].append(dict(file=path.name, reason="current_execution_evidence_missing"))
                continue
            if rid in reports:
                duplicates.add(rid)
            reports[rid] = doc
        except (ValueError, OSError, KeyError, TypeError):
            base["diagnostics"].append(dict(file=path.name, reason="invalid_report"))
    for rid in duplicates:
        reports.pop(rid, None)
        base["diagnostics"].append(dict(runId=rid, reason="duplicate_run_id"))
    base["runs"] = sorted(reports)
    if not reports:
        return base
    if run_id is None and len(reports) > 1:
        return dict(base, reason="select_run")
    rid = run_id if run_id is not None else next(iter(reports))
    if rid not in reports:
        return dict(base, status="rejected", reason="run_not_available")
    doc = reports[rid]
    regions = [dict(r, sourceSpans=[dict(s, artifactRef=r["artifactRef"]) for s in r["sourceSpans"]])
               for r in doc["regions"]]
    report = dict(doc["report"], snapshot=doc["snapshotId"], profile=doc["profileId"],
                  regions=regions, measurements=doc["measurements"], exclusions=doc.get("exclusions", []))
    approved = []
    if report["exclusions"]:
        from sael.verification import verification_waiver_view
        waiver_view = verification_waiver_view.read_view(model)
        effective = {w["targetId"] for w in waiver_view["waivers"]
                     if waiver_view["evaluations"].get(w["id"]) == "effective"
                     and (w.get("extensions") or {}).get("risk", {}).get("category") == "not_applicable"}
        for ex in report["exclusions"]:
            anchor = ex["anchor"]
            artifact = model.records.get(anchor["artifactRef"], {})
            digest = artifact.get("contentHash", "")
            if (ex["id"] in effective and ex["approval"] == "approved"
                    and (ex["snapshotId"], ex["profileId"]) == (model.snapshot_id, model.profile)
                    and digest and ex["artifactDigest"] == "sha256:" + digest):
                approved.append(ex["id"])
    return dict(base, status="ok", reason=None, report=report, approvedExclusions=approved)
