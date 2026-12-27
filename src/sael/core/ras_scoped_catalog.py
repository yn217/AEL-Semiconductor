"""Scoped §9.1 RAS candidate catalog with explicit external references."""
from copy import deepcopy
from collections import Counter

from sael.source.model_loader import check_ras_records, ras_validator


def ras_catalog(records, *, snapshot, profile, anchor_ids, references=None):
    """Check candidate records and separately resolve signal/layout/event IDs.

    references maps protectedRefs, layoutRef and eventRef to authoritative
    records with id, snapshotId and profileId. Missing catalogs stay unchecked.
    """
    if not all(isinstance(v, str) and v.strip() for v in (snapshot, profile)) or anchor_ids is None:
        return dict(status="unknown", records={}, findings=[dict(code="SCOPE_OR_ANCHORS_UNKNOWN")],
                    unchecked=[], approved=False)
    records = list(records)
    findings = check_ras_records(records, snapshot, profile, anchor_ids=set(anchor_ids))
    validator = ras_validator()
    scoped = [r for r in records if not next(validator.iter_errors(r), None)
              and (r["snapshotId"], r["profileId"]) == (snapshot, profile)]
    counts = Counter(r["id"] for r in scoped)
    catalog = {r["id"]: r for r in scoped if counts[r["id"]] == 1}
    unchecked = []
    references = references or {}
    for field in ("protectedRefs", "layoutRef", "eventRef"):
        entries = references.get(field)
        freq = Counter(r["id"] for r in entries or () if isinstance(r, dict) and isinstance(r.get("id"), str)
                       and (r.get("snapshotId"), r.get("profileId")) == (snapshot, profile))
        for rid, record in catalog.items():
            value = record.get(field)
            refs = value if isinstance(value, list) else [value] if isinstance(value, str) and value != "unknown" else []
            if refs and entries is None:
                unchecked.append(dict(id=rid, field=field, refs=refs))
            elif entries is not None:
                for ref in refs:
                    if freq[ref] != 1:
                        findings.append(dict(code="RAS-EXTERNAL-REF", id=rid, field=field, ref=ref))
    return dict(status="candidate" if catalog and not findings else "unknown",
                records=deepcopy(catalog) if not findings else {}, findings=findings, unchecked=unchecked, approved=False)
