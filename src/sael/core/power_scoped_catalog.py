"""Scoped §9.1 power records and explicit external reference checks."""
from collections import Counter
from copy import deepcopy

from . import power_contract

_EXTERNAL = ("supplyRefs", "allowedOperationRefs", "boundaryRef", "targetRef")


def power_catalog(records, *, snapshot, profile, anchor_ids, instance_ids, layer, references=None):
    """Validate a single layer and resolve separately supplied external IDs.

    Each references entry is keyed by field and contains records with id,
    snapshotId and profileId. No cross-layer evidence is promoted to intent.
    """
    def unknown(code):
        return dict(status="unknown", records={}, findings=[dict(code=code)], unchecked=[], approved=False)
    if (not all(isinstance(v, str) and v.strip() for v in (snapshot, profile, layer))
            or anchor_ids is None or instance_ids is None):
        return unknown("SCOPE_OR_CATALOG_UNKNOWN")
    if layer not in power_contract.LAYERS:
        return unknown("UNKNOWN_LAYER")
    records = list(records)
    findings = power_contract.check_bundle(records, snapshot, profile, set(anchor_ids), set(instance_ids))
    for r in records:
        if isinstance(r, dict) and r.get("layer") != layer:
            findings.append(dict(code="LAYER_MISMATCH", id=r.get("id")))
    if findings:
        return dict(status="unknown", records={}, findings=findings, unchecked=[], approved=False)
    unchecked = []
    references = references or {}
    for field in _EXTERNAL:
        entries = references.get(field)
        freq = Counter(r["id"] for r in entries or () if isinstance(r, dict) and isinstance(r.get("id"), str)
                       and (r.get("snapshotId"), r.get("profileId")) == (snapshot, profile))
        for r in records:
            value = r.get(field)
            refs = value if isinstance(value, list) else [value] if isinstance(value, str) else []
            if refs and entries is None:
                unchecked.append(dict(id=r["id"], field=field, refs=refs))
            elif entries is not None:
                for ref in refs:
                    if freq[ref] != 1:
                        findings.append(dict(code="EXTERNAL_REF_UNRESOLVED", id=r["id"], field=field, ref=ref))
    return dict(status="candidate" if records and not findings else "unknown",
                records=deepcopy({r["id"]: r for r in records}) if not findings else {}, findings=findings,
                unchecked=unchecked, unknownFacts={r["id"]: power_contract.unknown_facts(r) for r in records}, approved=False)
