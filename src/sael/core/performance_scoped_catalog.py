"""Scoped §9.1 performance records with explicit source resolution."""
from copy import deepcopy

from . import performance_contract


def performance_catalog(records, *, snapshot, profile, instance_path, anchor_ids):
    """Check one instance without treating measurements as specification intent.

    Existing candidate validation owns field and metric-reference checks.
    A missing anchor catalog leaves provenance unchecked, never approved.
    """
    if not all(isinstance(v, str) and v.strip() for v in (snapshot, profile)) or not (
        isinstance(instance_path, (tuple, list)) and instance_path
        and all(isinstance(v, str) and v.strip() for v in instance_path)
    ):
        return dict(status="unknown", records={}, checks={}, findings=[dict(code="SCOPE_REQUIRED")], approved=False)
    records = list(records)
    checks = performance_contract.check_records(records, profile, snapshot)
    anchors = None if anchor_ids is None else set(anchor_ids)
    findings, candidates = [], {}
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("id"), str):
            continue
        rid = record["id"]
        if checks[rid]["status"] not in ("valid", "unjudged"):
            continue
        if record["instancePath"] != list(instance_path):
            findings.append(dict(code="INSTANCE_MISMATCH", id=rid))
            checks[rid] = dict(status="stale", errors=["instance mismatch"])
            continue
        if anchors is not None and (missing := sorted(set(record["sourceAnchorRefs"]) - anchors)):
            findings.append(dict(code="UNRESOLVED_ANCHOR", id=rid, refs=missing))
            checks[rid] = dict(status="unjudged", errors=["source anchors unresolved"])
            continue
        candidates[rid] = deepcopy(record)
    # A metric excluded by the instance/anchor check cannot support a measurement.
    for rid, record in list(candidates.items()):
        if record["kind"] == "Measurement" and record["metricRef"] not in candidates:
            checks[rid] = dict(status="unjudged", errors=["metricRef unresolved in selected scope"])
    return dict(status="candidate" if candidates else "unknown", records=candidates, checks=checks,
                findings=findings, anchorsChecked=anchors is not None, approved=False)
