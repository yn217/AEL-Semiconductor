"""Scoped §9.1 RAS candidate catalog with explicit external references."""
from copy import deepcopy
from collections import Counter

from sael.source.model_loader import check_ras_records, ras_validator

_REFERENCE_KINDS = {"protectedRefs": "Signal", "layoutRef": "BitLayout", "eventRef": "FaultEvent"}


def ras_catalog(records, *, snapshot, profile, anchor_ids, references=None):
    """Check candidate records and separately resolve signal/layout/event IDs.

    references maps protectedRefs, layoutRef and eventRef to authoritative
    records with kind, id, snapshotId, profileId, instancePath and sourceAnchorRefs.
    Missing catalogs stay unchecked.
    """
    if not all(isinstance(v, str) and v.strip() for v in (snapshot, profile)) or anchor_ids is None:
        return dict(status="unknown", records={}, findings=[dict(code="SCOPE_OR_ANCHORS_UNKNOWN")],
                    unchecked=[], approved=False)
    records = list(records)
    anchor_ids = set(anchor_ids)
    findings = check_ras_records(records, snapshot, profile, anchor_ids=anchor_ids)
    validator = ras_validator()
    scoped = [r for r in records if not next(validator.iter_errors(r), None)
              and (r["snapshotId"], r["profileId"]) == (snapshot, profile)]
    counts = Counter(r["id"] for r in scoped)
    catalog = {r["id"]: r for r in scoped if counts[r["id"]] == 1}
    unchecked = []
    references = references or {}
    anchors = set(anchor_ids)
    for field, kind in _REFERENCE_KINDS.items():
        entries = references.get(field)
        current = [r for r in entries or () if isinstance(r, dict) and isinstance(r.get("id"), str)
                   and (r.get("snapshotId"), r.get("profileId")) == (snapshot, profile)]
        freq = Counter(r["id"] for r in current)
        targets = {r["id"]: r for r in current}
        for rid, record in catalog.items():
            value = record.get(field)
            refs = value if isinstance(value, list) else [value] if isinstance(value, str) and value != "unknown" else []
            if refs and entries is None:
                unchecked.append(dict(id=rid, field=field, refs=refs))
            elif entries is not None:
                for ref in refs:
                    target = targets.get(ref, {})
                    source_anchors = target.get("sourceAnchorRefs")
                    if (freq[ref] != 1 or target.get("kind") != kind
                            or target.get("instancePath") != record["instancePath"]
                            or not isinstance(source_anchors, list) or not source_anchors
                            or not all(isinstance(a, str) and a in anchors for a in source_anchors)):
                        findings.append(dict(code="RAS-EXTERNAL-REF", id=rid, field=field, ref=ref))
    return dict(status="candidate" if catalog and not findings else "unknown",
                records=deepcopy(catalog) if not findings else {}, findings=findings, unchecked=unchecked, approved=False)
