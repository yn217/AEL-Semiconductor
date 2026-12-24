"""docs/46 §9.4 / 46-AT-04: two-way navigation between RAS records and anchors (spec text, RTL, pattern).

CANDIDATE contract. Targets are classified only by the Anchor record's own anchorKind; a reference with no matching
Anchor record is reported as unresolved and never guessed from names or RTL. Callers pass the records of one snapshot.
"""

_ROLE = {"md_block": "spec", "sv_ast": "rtl", "pattern_field": "pattern", "range": "range"}


def _refs(record):
    refs = record.get("sourceAnchorRefs")
    return [r for r in refs if isinstance(r, str)] if isinstance(refs, list) else []


def _anchor_index(anchors):
    return {a["id"]: a for a in anchors if isinstance(a, dict) and isinstance(a.get("id"), str)
            and a.get("kind") == "Anchor"}


def navigate(records, anchors, record_id):
    """Record -> anchors, grouped by role. Unknown record or unresolved ref is explicit, not empty-success."""
    record = next((r for r in records if isinstance(r, dict) and r.get("id") == record_id), None)
    if record is None:
        return dict(status="unknown", reason="record_not_found", recordId=record_id, targets=[], unresolved=[])
    index = _anchor_index(anchors)
    targets, unresolved = [], []
    for ref in _refs(record):
        anchor = index.get(ref)
        if anchor is None:
            unresolved.append(ref)
        else:
            targets.append(dict(anchorRef=ref, role=_ROLE.get(anchor.get("anchorKind"), "unknown"),
                                artifact=anchor.get("artifact"), locator=anchor.get("locator")))
    status = "ok" if targets and not unresolved else "unknown"
    return dict(status=status, recordId=record_id, targets=targets, unresolved=unresolved)


def reverse(records, anchors, anchor_id):
    """Anchor -> RAS records (Protection/FaultInjection) that cite it."""
    if anchor_id not in _anchor_index(anchors):
        return dict(status="unknown", reason="anchor_not_found", anchorRef=anchor_id, recordIds=[])
    ids = sorted(r["id"] for r in records if isinstance(r, dict) and isinstance(r.get("id"), str)
                 and r.get("kind") in ("Protection", "FaultInjection") and anchor_id in _refs(r))
    return dict(status="ok" if ids else "unknown", anchorRef=anchor_id, recordIds=ids)
