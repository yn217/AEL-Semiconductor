"""docs/92 §8.5 change impact: ordered invalidation stages and re-resolution candidates for vanished instances."""
import elaboration

STAGES = ["changed_file", "include_dependency", "definition", "instance", "connection_type_dependency", "trace_candidate"]


def reresolution_candidates(stored, current_items):
    """Stored instances absent from the current elaboration get candidates only; nothing is replaced or anchored here.
    Candidates are current instances of the same module; no ranking or best match is chosen (the spec gives no rule)."""
    old = [r for r in (stored or {}).get("items") or [] if isinstance(r, dict) and isinstance(r.get("path"), str)]
    now = [r for r in current_items or [] if isinstance(r, dict) and isinstance(r.get("path"), str)]
    present = {r["path"] for r in now}
    rows = []
    for row in old:
        if row["path"] in present:
            continue
        same = sorted(r["path"] for r in now if row.get("module") is not None and r.get("module") == row.get("module"))
        rows.append(dict(oldPath=row["path"], oldArtifactId=row.get("artifactId"), status="candidates" if same else "unresolved",
                         candidates=same, autoReplaced=False))
    return rows


def change_impact(stored, data, current_items=None, traces=None):
    """elaboration.impact plus the §8.5 stage order. `traces` maps instance path -> trace ids already known to the caller;
    without it the trace stage is 'unknown', not empty. A full re-analysis is always a valid substitute for this narrowing."""
    base = elaboration.impact(stored, data)
    affected = base.get("affectedPaths", [])
    if traces is None:
        trace = dict(status="unknown", candidates=[])
    else:
        ids = sorted({t for p in affected for t in traces.get(p, [])})
        trace = dict(status="known", candidates=ids)
    return dict(base, stages=list(STAGES), traceCandidates=trace,
                reresolution=[] if current_items is None else reresolution_candidates(stored, current_items),
                incremental="optional")
