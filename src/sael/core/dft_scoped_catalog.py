"""Scope external §9.1 DFT references before using the existing checker."""
from collections import Counter
from copy import deepcopy

from sael.source.model_loader import check_dft_records

_FIELDS = ("known_ids", "anchor_ids", "component_ids", "instances", "memory_ids", "algorithm_ids",
           "functional_operation_ids", "element_ids")


def dft_catalog(records, *, snapshot, profile, catalogs):
    """Check DFT records against field-specific, versioned reference catalogs.

    Each catalog is a sequence of records with id, snapshotId and profileId.
    Instance entries also carry parentRef and pathSegments. An absent catalog
    remains unchecked by the existing checker.
    """
    if not all(isinstance(v, str) and v.strip() for v in (snapshot, profile)) or not isinstance(catalogs, dict):
        return dict(status="unknown", records={}, findings=[dict(code="SCOPE_REQUIRED")], undetermined=[], approved=False)
    sources, findings = {}, []
    for field in _FIELDS:
        entries = catalogs.get(field)
        if entries is None:
            sources[field] = None
            continue
        scoped = [r for r in entries if isinstance(r, dict) and isinstance(r.get("id"), str)
                  and (r.get("snapshotId"), r.get("profileId")) == (snapshot, profile)]
        counts = Counter(r["id"] for r in scoped)
        for rid, count in counts.items():
            if count > 1:
                findings.append(dict(code="DUPLICATE_CATALOG_ID", field=field, id=rid))
        if field == "instances":
            sources[field] = {r["id"]: r for r in scoped if counts[r["id"]] == 1
                              and isinstance(r.get("pathSegments"), list) and "parentRef" in r
                              and (r["parentRef"] is None or isinstance(r["parentRef"], str))
                              and r["pathSegments"]
                              and all(isinstance(s, str) and s for s in r["pathSegments"])}
        else:
            sources[field] = {r["id"] for r in scoped if counts[r["id"]] == 1}
    records = list(records)
    counts = Counter(r["id"] for r in records if isinstance(r, dict) and isinstance(r.get("id"), str))
    unique = []
    for r in records:
        rid = r.get("id") if isinstance(r, dict) else None
        if isinstance(rid, str) and counts[rid] > 1:
            findings.append(dict(code="DUPLICATE_ID", id=rid))
        else:
            unique.append(r)
    result = check_dft_records(unique, profile, snapshot, **sources)
    findings.extend(result["findings"])
    accepted = {} if findings else {r["id"]: deepcopy(r) for r in unique}
    return dict(status="candidate" if accepted else "unknown", records=accepted, findings=findings,
                undetermined=result["undetermined"], approved=False)
