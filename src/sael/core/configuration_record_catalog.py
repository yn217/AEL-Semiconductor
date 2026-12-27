"""Snapshot-scoped catalog of docs/44 §9.1 candidate records.

The existing candidate schema and loader own structural and reference checks.
This catalog prevents ambiguous IDs or foreign versions from being returned as
current records. Catalog membership does not approve or evaluate a variant.
"""
from collections import Counter
from copy import deepcopy

from sael.source.model_loader import check_configuration_records, configuration_validators


def configuration_catalog(records, snapshot, profile, *, anchor_ids=None):
    """Return isolated candidate records and findings for one snapshot/profile.

    anchor_ids is an optional collection of known source anchors. Without it,
    anchor resolution remains unknown. Invalid references exclude their owners.
    """
    if not snapshot or not profile:
        return dict(status="unknown", records={}, provenance={}, findings=[])
    validators = configuration_validators()
    findings, scoped = [], []
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            findings.append(dict(index=index, rule="unknown-kind"))
        elif record.get("baseSnapshotId") != snapshot or record.get("profileId") != profile:
            findings.append(dict(index=index, id=record.get("id"), rule="snapshot-profile-mismatch"))
        else:
            scoped.append((index, record))
    counts = Counter(r.get("id") for _, r in scoped if isinstance(r.get("id"), str))
    candidates = {}
    for index, record in scoped:
        rid, kind = record.get("id"), record.get("kind")
        if isinstance(rid, str) and counts[rid] > 1:
            findings.append(dict(index=index, id=rid, rule="duplicate-id"))
            continue
        validator = validators.get(kind) if isinstance(kind, str) else None
        if validator is None:
            findings.append(dict(index=index, id=rid, rule="unknown-kind"))
            continue
        error = next(validator.iter_errors(record), None)
        if error:
            findings.append(dict(index=index, id=rid, rule="schema", path=error.json_path))
            continue
        candidates[rid] = record

    # Removing a bad parameter may invalidate another parameter or profile.
    while candidates:
        errors = check_configuration_records(list(candidates.values()))
        invalid = {e["id"] for e in errors if e.get("id") in candidates}
        if not invalid:
            break
        findings.extend(errors)
        for rid in invalid:
            candidates.pop(rid)

    provenance = {}
    known = None if anchor_ids is None else set(anchor_ids)
    for rid, record in candidates.items():
        anchors = set(record["sourceAnchorRefs"]) | set(record.get("sourceAnchors", []))
        missing = [] if known is None else sorted(anchors - known)
        provenance[rid] = "unknown" if not anchors or known is None or missing else "resolved"
        if missing:
            findings.append(dict(id=rid, rule="unresolved-anchor", refs=missing))
    return dict(status="candidate" if candidates else "unknown", records=deepcopy(candidates),
                provenance=provenance, findings=findings)
