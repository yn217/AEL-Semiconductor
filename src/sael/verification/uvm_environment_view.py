"""docs/55 9.4: snapshot-pinned read view of the UVM environment (static tab / run-scoped runtime tab).

Static rows are candidates; runtime rows need a selected run and a manifest of the same snapshot/profile.
Anything not established is "unknown", never a definite value. The manifest registration contract is pending
(docs/55 section 8), so the Core route passes no manifest and the runtime tab stays unknown.
"""
import uvm_environment as env
import json
from pathlib import Path
from sael.source.model_loader import safe_path


def project_manifest(project, run_id):
    """Read an optional project-supplied candidate manifest without executing tools."""
    if not run_id:
        return None
    path = safe_path(Path(project), "analysis/uvm-run-manifests.json")
    if not path.is_file():
        return None
    if path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("UVM manifest file too large")
    data = json.loads(path.read_text(encoding="utf-8"))
    matches = [m for m in data.get("manifests", []) if isinstance(m, dict) and m.get("runId") == run_id]
    if len(matches) > 1:
        raise ValueError("duplicate UVM run manifest")
    return matches[0] if matches else None


def registered_run(model, ref):
    """Read an existing evidence record without treating it as a connection manifest."""
    if not model or not ref:
        return None
    record = model.records.get(ref)
    if not record or record.get("kind") != "EvidenceRun" or record.get("profileId") != model.profile:
        return None
    freshness = getattr(model, "runs", {}).get(ref, "unknown")
    results = record.get("results", ())
    return dict(id=ref, runId=record["runId"], profileId=model.profile,
                freshness=freshness, provenance=record.get("provenance", "unknown"),
                resultCount=len(results), connections="unavailable",
                results=[dict(patternId=r["patternId"], checkpointId=r["checkpointId"],
                              status=r["status"], artifactId=r.get("artifactId"),
                              span=r.get("span") if freshness == "current" and
                              r.get("artifactId") in model.sources else None)
                         for r in results[:50]])


def _navigation(runtime):
    """Expose reversible links only for source/evidence references actually present in this run."""
    links, by_ref = [], {}
    for path, detail in runtime.get("details", {}).items():
        component = "component:" + path
        if detail.get("source"):
            links.append(dict(fromRef=component, toRef="class:" + detail["declaredClass"],
                              kind="declared_source", span=detail["source"]))
        if detail.get("actualSource"):
            links.append(dict(fromRef=component, toRef="class:" + detail["actualClass"],
                              kind="actual_source", span=detail["actualSource"]))
        for checkpoint in detail.get("checkpoints", []):
            cid = checkpoint.get("checkpointId")
            if not cid:
                continue
            ref = "checkpoint:" + cid
            links.append(dict(fromRef=component, toRef=ref, kind="checkpoint"))
            for field, kind in (("specAnchor", "spec_source"), ("evidenceRef", "run_evidence")):
                if checkpoint.get(field):
                    links.append(dict(fromRef=ref, toRef=checkpoint[field], kind=kind))
            if checkpoint.get("sourceSpan"):
                links.append(dict(fromRef=ref, toRef="code:" + cid, kind="checkpoint_source", span=checkpoint["sourceSpan"]))
    for link in links:
        for ref in (link["fromRef"], link["toRef"]):
            by_ref.setdefault(ref, []).append(link)
    return dict(links=links, byRef=by_ref)


def _runtime(static, snapshot_id, profile_id, run_id, manifest):
    if not run_id:
        return dict(status="unknown", reason="run_required", components=[], connections=[], checkpoints=[])
    if manifest is None:
        return dict(status="unknown", reason="run_manifest_not_registered", runId=run_id,
                    components=[], connections=[], checkpoints=[])
    try:
        rt = env.build_runtime(static, manifest, run_id, snapshot_id, profile_id)
    except ValueError as error:
        return dict(status="rejected", reason=str(error), runId=run_id, components=[], connections=[], checkpoints=[])
    result = dict(status="ok", reason=None, runId=run_id, components=rt["components"], connections=rt["connections"],
                connectionsObserved=rt["connectionsObserved"], checkpoints=rt["checkpoints"],
                details={c["path"]: env.component_detail(static, rt, c["path"]) for c in rt["components"]})
    result["navigation"] = _navigation(result)
    return result


def _static_evidence(items, profile_id):
    rows = items or []
    return dict(roleTraces=env.build_traces(rows, profile_id)["traces"],
                staticCheckpoints=env.build_checkpoints(rows, profile_id)["checkpoints"])


def read_view(snapshot_id, profile_id, source_id, items, run_id=None, manifest=None, model=None):
    static = env.build_static(items or [])
    classes = list(static["classes"].values())
    evidence = _static_evidence(items, profile_id)
    runtime = _runtime(static, snapshot_id, profile_id, run_id, manifest)
    pattern_traces = []
    if runtime["status"] == "ok":
        facts = dict(manifest, profile=profile_id)
        evidence = dict(roleTraces=env.build_traces(items or [], profile_id, facts, snapshot_id)["traces"],
                        staticCheckpoints=env.build_checkpoints(items or [], profile_id, facts, snapshot_id)["checkpoints"])
        if model:
            by_pattern = {}
            for c in runtime["checkpoints"]:
                by_pattern.setdefault(c.get("patternId"), []).append(c)
            pattern_traces = [env.pattern_trace(p, by_pattern[p["id"]], profile_id)
                              for p in model.by_kind.get("VerificationPattern", ()) if p["id"] in by_pattern]
    if not classes:
        return dict(snapshotId=snapshot_id, profileId=profile_id, sourceId=source_id, status="unknown",
                    reason="no UVM class in this source", static=dict(tree=[], classes=[], connections=[], constructions=[]),
                    registeredRun=registered_run(model, run_id),
                    runtime=runtime, patternTraces=pattern_traces, **evidence)
    return dict(snapshotId=snapshot_id, profileId=profile_id, sourceId=source_id, status="ok", reason=None,
                static=dict(tree=env.static_tree(static), classes=classes, connections=static["connections"],
                            constructions=static["constructions"]),
                registeredRun=registered_run(model, run_id),
                runtime=runtime, patternTraces=pattern_traces, **evidence)
