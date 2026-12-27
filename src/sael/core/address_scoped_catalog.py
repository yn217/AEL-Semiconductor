"""Scope §9.1 address-space candidates and their external references."""
from collections import Counter
from copy import deepcopy

from sael.source.model_loader import load_address_space_candidates


def address_catalog(records, *, snapshot, profile, instance_path, anchor_ids, references=None):
    """Exclude ambiguous identities and unresolved source anchors before linking.

    references maps targetRef and mappingRef to sequences of current records
    with id, baseSnapshotId and profileId. Missing catalogs remain unchecked.
    """
    if not all(isinstance(v, str) and v.strip() for v in (snapshot, profile)) or not (
        isinstance(instance_path, (list, tuple)) and instance_path
        and all(isinstance(v, str) and v.strip() for v in instance_path)
    ) or anchor_ids is None:
        return dict(status="unknown", records={}, findings=[dict(code="scope-or-anchors-unknown")],
                    unchecked=[], approved=False)
    records = list(records)
    counts = Counter(r["id"] for r in records if isinstance(r, dict) and isinstance(r.get("id"), str))
    findings, selected, unchecked = [], [], []
    anchors = set(anchor_ids)
    for r in records:
        rid = r.get("id") if isinstance(r, dict) else None
        if isinstance(rid, str) and counts[rid] > 1:
            findings.append(dict(code="duplicate-id", id=rid))
        elif isinstance(r, dict) and r.get("instancePath") != list(instance_path):
            findings.append(dict(code="instance-mismatch", id=rid))
        elif isinstance(r, dict) and isinstance(r.get("sourceAnchorRefs"), list) and (
            not r["sourceAnchorRefs"] or any(not isinstance(a, str) or a not in anchors for a in r["sourceAnchorRefs"])
        ):
            findings.append(dict(code="anchor-unresolved", id=rid))
        else:
            selected.append(r)
    result = load_address_space_candidates(selected, snapshot, profile)
    findings.extend(result["findings"])
    references = references or {}
    for field in ("targetRef", "mappingRef"):
        entries = references.get(field)
        freq = Counter(r["id"] for r in entries or () if isinstance(r, dict) and isinstance(r.get("id"), str)
                       and (r.get("baseSnapshotId"), r.get("profileId")) == (snapshot, profile))
        for rid, r in result["records"].items():
            ref = r.get(field)
            if not isinstance(ref, str):
                continue
            if entries is None:
                unchecked.append(dict(id=rid, field=field, ref=ref))
            elif freq[ref] != 1:
                findings.append(dict(code="external-ref-unresolved", id=rid, field=field, ref=ref))
    blocking = [f for f in findings if f["code"] != "bounds-unknown"]
    return dict(status="candidate" if result["records"] and not blocking else "unknown",
                records=deepcopy(result["records"]) if not blocking else {}, findings=findings,
                unchecked=unchecked, approved=False)
