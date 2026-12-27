"""Scope and source checks for the §9.1 FSM candidate records.

The existing loader owns schema and cross-record rules. This adapter binds its
results to the caller's requested snapshot, profile and instance. It never
promotes a candidate or treats a source reference as an executed check.
"""

from sael.source.model_loader import check_fsm_candidates


def check_scoped_fsm_candidates(records, *, snapshot, profile, instance_path, anchor_ids=None):
    """Check one instance against an explicit scope and optional anchor catalog.

    Missing catalog entries are unchecked. Mismatched scope or unresolved
    catalog references prevent publication of summaries for this request.
    """
    if not all(isinstance(v, str) and v.strip() for v in (snapshot, profile)) or not (
        isinstance(instance_path, (list, tuple)) and instance_path
        and all(isinstance(v, str) and v.strip() for v in instance_path)
    ):
        return dict(status="unknown", summaries={}, diagnostics=[("FSM-SCOPE", "", "Explicit scope required")],
                    unchecked=[], approved=False)

    records = list(records)
    if not records:
        return dict(status="unknown", summaries={}, diagnostics=[("FSM-SCOPE", "", "No records supplied")],
                    unchecked=[], approved=False)
    summaries, diagnostics = check_fsm_candidates(records)
    if any(d[0] == "FSM-SCH" for d in diagnostics):
        return dict(status="invalid", summaries={}, diagnostics=diagnostics, unchecked=[], approved=False)

    diagnostics = list(diagnostics)
    unchecked = []
    catalog = None if anchor_ids is None else set(anchor_ids)
    blocked = False
    for record in records:
        rid = record["id"]
        if (record["snapshotId"], record["profileId"], record["instancePath"]) != (
            snapshot, profile, list(instance_path)
        ):
            diagnostics.append(("FSM-SCOPE", rid, "Record does not match requested scope"))
            blocked = True
        refs = set(record["sourceAnchors"])
        if record["kind"] == "Transition":
            refs.update(record["priorityAnchors"])
        if record["kind"] == "Fsm":
            for field in ("resetRule", "illegalStatePolicy"):
                refs.update(record[field].get("anchors", []))
        if catalog is None:
            unchecked.append(rid)
        else:
            for ref in sorted(refs - catalog):
                diagnostics.append(("FSM-ANCHOR", rid, "Unresolved source anchor: " + ref))
                blocked = True

    return dict(status="invalid" if diagnostics else "candidate", summaries={} if blocked else summaries,
                diagnostics=diagnostics, unchecked=unchecked, approved=False)
