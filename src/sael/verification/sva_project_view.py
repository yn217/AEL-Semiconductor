"""Read optional project-supplied SVA attempt candidates for a pinned source."""
import json
from pathlib import Path

from sael.parsers.sva_assertion import (compare_spec_syntax, evaluate_assertion, evaluate_checkpoint,
                                        resolve_tool_semantics)
from sael.source.model_loader import safe_path


def attach(page, project, artifact, snapshot, profile):
    path = safe_path(Path(project), "analysis/sva-attempts.json")
    if not path.is_file():
        return page
    if path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("SVA candidate file too large")
    data = json.loads(path.read_text(encoding="utf-8"))
    if (data.get("snapshotId"), data.get("profileId")) != (snapshot, profile):
        return page
    entries = data.get("instances", [])
    by_span, evaluated = {}, {}
    for entry in entries:
        if entry.get("artifactId") == artifact:
            span = entry.get("span")
            instance = entry.get("instance") or {}
            ref = instance.get("instanceRef")
            if isinstance(span, dict) and ref:
                if ref in evaluated:
                    raise ValueError("duplicate SVA instance")
                summary = entry.get("summary")
                semantics = entry.get("toolSemanticsRef")
                registry = data.get("toolSemantics", {})
                resolved = resolve_tool_semantics(semantics, registry) if isinstance(registry, dict) else None
                if summary is not None and (not isinstance(semantics, str) or not semantics.strip()
                        or not isinstance(summary.get("runId"), str) or not summary["runId"].strip()
                        or summary.get("profileId") != profile):
                    evaluated[ref] = dict(instanceRef=ref, kind=instance.get("kind"), status="unknown",
                                          reason="execution_provenance_missing", autoPass=False)
                elif summary is not None and resolved is None:
                    evaluated[ref] = dict(instanceRef=ref, kind=instance.get("kind"), status="unknown",
                                          reason="tool_semantics_unresolved", autoPass=False)
                else:
                    evaluated[ref] = evaluate_assertion(instance, summary, snapshot, profile, semantics)
                    if "counts" in evaluated[ref]:
                        evaluated[ref].update(runId=summary["runId"], toolSemanticsRef=semantics)
                by_span.setdefault(tuple(span.get(k) for k in ("startLine", "startColumn", "endLine", "endColumn")), []).append(entry)
    checkpoints = {}
    for cp in data.get("checkpoints", []):
        refs = cp.get("assertionRefs") or []
        if not refs or any(ref not in evaluated for ref in refs):
            continue
        result = evaluate_checkpoint(cp, [evaluated[ref] for ref in refs], cp.get("aggregationRule"))
        for ref in refs:
            checkpoints.setdefault(ref, []).append(result)
    items = []
    for row in page["items"]:
        span = tuple(row["span"].get(k) for k in ("startLine", "startColumn", "endLine", "endColumn"))
        results, comparisons = [], []
        for entry in by_span.get(span, []):
            instance = entry.get("instance") or {}
            if instance.get("kind") != row["kind"] or not instance.get("instanceRef"):
                continue
            results.append(evaluated[instance["instanceRef"]])
            if 'specContract' in entry:
                comparison = compare_spec_syntax(row, entry['specContract'], syntax_complete=not (
                    page.get('conditional') or page.get('unexpandedMacros') or page.get('parseDiagnostics')))
                comparisons.append(dict(comparison, instanceRef=instance['instanceRef'],
                                        checkpointRef=(entry.get('specContract') or {}).get('checkpointRef')
                                        if isinstance(entry.get('specContract'), dict) else None))
        items.append(dict(row, assertionResults=results,
                          semanticComparisons=comparisons,
                          checkpointResults=[cp for r in results for cp in checkpoints.get(r["instanceRef"], [])]))
    return dict(page, items=items)
