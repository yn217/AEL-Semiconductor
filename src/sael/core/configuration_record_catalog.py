"""Snapshot-scoped catalog of docs/44 §9.1 candidate records.

The existing candidate schema and loader own structural and reference checks.
This catalog prevents ambiguous IDs or foreign versions from being returned as
current records. Catalog membership does not approve or evaluate a variant.
"""
from collections import Counter
from copy import deepcopy

from sael.source.model_loader import check_configuration_records, configuration_validators


_LINKS = {
    "ConfigurationProfile": (("compileProfileRef", "CompileProfile"), ("approvalRef", "Review")),
    "VariantResult": (("elaborationRef", "Elaboration"), ("obligationRefs", "VerificationObligation"),
                      ("evidenceRefs", "EvidenceRun")),
}


def configuration_reference_links(records, references, *, snapshot, profile, anchor_ids):
    """Inspect external candidate links without promoting references to approval or evidence.

    References are adapter descriptors with id, kind, snapshotId, profileId,
    instancePath and sourceAnchorRefs. An absent scope or anchor remains unknown.
    """
    by_id = {}
    duplicate = set()
    for ref in references:
        if not isinstance(ref, dict) or not isinstance(ref.get("id"), str):
            continue
        rid = ref["id"]
        if rid in by_id:
            duplicate.add(rid)
        by_id[rid] = ref
    known = set(anchor_ids) if anchor_ids is not None else None
    result = {}
    for record in records:
        links = []
        for field, kind in _LINKS.get(record["kind"], ()):
            values = record.get(field)
            for rid in values if isinstance(values, list) else [values] if values else []:
                target = by_id.get(rid)
                if rid in duplicate:
                    status = "ambiguous"
                elif target is None:
                    status = "missing"
                elif target.get("kind") != kind:
                    status = "kind-mismatch"
                elif (target.get("snapshotId"), target.get("profileId"), target.get("instancePath")) != (
                        snapshot, profile, record["instancePath"]):
                    status = "scope-mismatch"
                elif (known is None or not isinstance(target.get("sourceAnchorRefs"), list) or not target["sourceAnchorRefs"]
                      or not all(isinstance(a, str) and a in known for a in target["sourceAnchorRefs"])):
                    status = "unknown-anchor"
                else:
                    status = "resolved"
                links.append(dict(field=field, ref=rid, expectedKind=kind, status=status))
        if links:
            result[record["id"]] = links
    return result


def configuration_catalog(records, snapshot, profile, *, anchor_ids=None, reference_records=()):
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
    links = configuration_reference_links(candidates.values(), reference_records, snapshot=snapshot,
                                          profile=profile, anchor_ids=known)
    return dict(status="candidate" if candidates else "unknown", records=deepcopy(candidates),
                provenance=provenance, findings=findings, referenceLinks=links)
