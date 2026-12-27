"""Scoped §9.1 interrupt catalog with explicit external reference resolution."""
from collections import Counter
from copy import deepcopy

from . import interrupt_model

_EXTERNAL = ("domainRef", "priorityRef", "destinationRef", "domainCrossingRef")


def interrupt_catalog(records, *, snapshot, profile, anchor_ids, external_refs=None, retired_ids=()):
    """Resolve external references only against field-specific, current records.

    external_refs maps each field to records carrying id, snapshotId and
    profileId. It is supplied by the caller's authoritative source catalog.
    Missing references remain findings; explicit state markers remain distinct.
    """
    if not all(isinstance(v, str) and v.strip() for v in (snapshot, profile)) or anchor_ids is None:
        return dict(status="unknown", records={}, states={}, findings=[dict(code="SCOPE_OR_ANCHORS_UNKNOWN")], approved=False)
    records = list(records)
    retired_ids = set(retired_ids)
    findings = interrupt_model.check_set(records, snapshot_id=snapshot, profile_id=profile,
                                         anchor_ids=set(anchor_ids), retired_ids=retired_ids)
    # The existing checker knows only the three interrupt record kinds. These
    # fields instead refer to separately supplied, field-specific catalogs.
    findings = [f for f in findings if not (f["code"] == "REF_UNRESOLVED" and f.get("field") in _EXTERNAL)]
    valid = [r for r in records if not interrupt_model.check_record(r)
             and (r["snapshotId"], r["profileId"]) == (snapshot, profile)]
    counts = Counter(r["id"] for r in valid)
    catalog = {r["id"]: r for r in valid if counts[r["id"]] == 1 and r["id"] not in retired_ids}
    external_refs = external_refs or {}
    for field in _EXTERNAL:
        entries = external_refs.get(field, ())
        scoped = [r for r in entries if isinstance(r, dict) and isinstance(r.get("id"), str)
                  and (r.get("snapshotId"), r.get("profileId")) == (snapshot, profile)]
        freq = Counter(r["id"] for r in scoped)
        for record in catalog.values():
            ref = record.get(field)
            if isinstance(ref, str) and freq[ref] != 1:
                findings.append(dict(code="EXTERNAL_REF_UNRESOLVED", id=record["id"], field=field, ref=ref))
    states = {rid: interrupt_model.undetermined(record) for rid, record in catalog.items()}
    return dict(status="candidate" if catalog and not findings else "unknown", records=deepcopy(catalog) if not findings else {},
                states=states, findings=findings, approved=False)
