"""Version-scoped references for the docs/51 §9.1 candidate model."""
from copy import deepcopy

from sael.source.model_loader import load_transaction_ordering


def transaction_ordering_catalog(records, *, snapshot, profile, catalogs):
    """Validate candidate records against explicitly supplied external catalogs.

    Catalog entries carry id, snapshotId and profileId. Event entries also
    carry instancePath, and instance entries carry pathSegments. An absent
    catalog is unknown. An empty supplied catalog has no members.
    """
    if not all(isinstance(x, str) and x.strip() for x in (snapshot, profile)) or not isinstance(catalogs, dict):
        return dict(status="unknown", records={}, findings=[], undetermined=[dict(field="scope", status="unknown")],
                    approved=False)
    findings, undetermined, sources = [], [], {}
    for kind in ("anchors", "instances", "events"):
        entries = catalogs.get(kind)
        if entries is None:
            sources[kind] = None
            undetermined.append(dict(field=kind, status="unchecked"))
            continue
        if not isinstance(entries, list):
            findings.append(dict(code="CATALOG_INVALID", field=kind))
            sources[kind] = {}
            continue
        scoped = {}
        for entry in entries:
            if not isinstance(entry, dict) or (entry.get("snapshotId"), entry.get("profileId")) != (snapshot, profile):
                continue
            key = entry.get("id")
            if not isinstance(key, str) or not key:
                findings.append(dict(code="CATALOG_ID_INVALID", field=kind))
            elif key in scoped:
                findings.append(dict(code="CATALOG_DUPLICATE_ID", field=kind, id=key))
            else:
                scoped[key] = entry
        sources[kind] = scoped
    try:
        checked = load_transaction_ordering(records, profile=profile, snapshot=snapshot,
                                           anchor_ids=None if sources["anchors"] is None else sources["anchors"])
    except ValueError as exc:
        findings.append(dict(code="INVALID_RECORD", message=str(exc)))
        checked = {}
    paths = set()
    for entry in (sources["instances"] or {}).values():
        path = entry.get("pathSegments")
        if isinstance(path, list) and path and all(isinstance(s, str) and s for s in path):
            paths.add(tuple(path))
        else:
            findings.append(dict(code="CATALOG_PATH_INVALID", field="instances", id=entry["id"]))
    for rid, record in checked.items():
        path = tuple(record["instancePath"])
        if sources["instances"] is not None and path not in paths:
            findings.append(dict(code="UNRESOLVED_INSTANCE", id=rid, path=list(path)))
        if record["kind"] == "TransactionContract" and sources["events"] is not None:
            for field in ("requestEvent", "acceptEvent", "completionEvent", "responseEvent"):
                slot = record[field]
                if slot["state"] != "defined":
                    continue
                event = sources["events"].get(slot["ref"])
                if event is None or event.get("instancePath") != list(path):
                    findings.append(dict(code="UNRESOLVED_EVENT", id=rid, field=field, ref=slot["ref"]))
    return dict(status="invalid" if findings else "unknown" if undetermined else "candidate",
                records={} if findings else deepcopy(checked), findings=findings,
                undetermined=undetermined, approved=False)
