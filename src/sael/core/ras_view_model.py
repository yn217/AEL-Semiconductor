"""Snapshot-pinned read view of RAS comparison (docs/46 §9.4). CANDIDATE contract, not a formal type.

Judgement is delegated to ras_contract.compare_run. Records state no expected/observed values for correction, syndrome
class, notification or log, so those rows stay `unknown`; nothing is inferred from codeKind or RTL.
"""
import ras_contract


def _protection(record):
    return {key: (None if value == "unknown" else value) for key, value in record.items()}


def _usable(record):
    return isinstance(record, dict) and isinstance(record.get("id"), str)


def _where(fault):
    where = dict(id=fault["id"])
    refs = fault.get("sourceAnchorRefs")
    if refs:
        where["anchorRef"] = refs[0]
    if "span" in fault:
        where["span"] = fault["span"]
    return where


def _exclusion_basis(record):
    reason, refs = record.get("outOfScopeReason"), record.get("sourceAnchorRefs")
    return (isinstance(reason, str) and bool(reason.strip()) and isinstance(refs, list) and bool(refs)
            and all(isinstance(r, str) and r for r in refs))


def read_view(snapshot_id, profile_id, records, *, comparisons=(), anchor_ids=None):
    """Render optional independently sourced comparisons for each injection.

    Comparison entries name faultRef, snapshotId, profileId, instancePath,
    sourceAnchorRefs, expected and observed. Unresolved or duplicate entries
    cannot establish a current result.
    """
    records = [r for r in records if _usable(r)]
    by_fault, duplicates = {}, set()
    for comparison in comparisons:
        if not isinstance(comparison, dict) or not isinstance(comparison.get("faultRef"), str):
            continue
        fid = comparison["faultRef"]
        if fid in by_fault:
            duplicates.add(fid)
        by_fault[fid] = comparison
    anchors = set(anchor_ids) if anchor_ids is not None else set()
    protections, ambiguous = {}, set()
    for r in records:
        if r.get("kind") == "Protection":
            if r["id"] in protections:
                ambiguous.add(r["id"])
            protections[r["id"]] = r
    faults = [r for r in records if r.get("kind") == "FaultInjection"]
    if not protections and not faults:
        return dict(snapshotId=snapshot_id, profileId=profile_id, status="unknown",
                    reason="Protection/FaultInjection records are not stated", controls=[], injections=[])
    controls, injections = [], []
    for fault in faults:
        where = _where(fault)
        if fault.get("outOfScope") is True and _exclusion_basis(fault):
            injections.append(dict(where, run="injection", targetRef=fault.get("targetRef"), weight=None,
                                   applicability="not_applicable", execution="notRecorded",
                                   expectedClass="unknown", stale=False, rows=[], findings=[],
                                   exclusionReason=fault["outOfScopeReason"]))
            continue
        if fault.get("targetRef") in ambiguous:
            injections.append(dict(where, run="injection", targetRef=fault.get("targetRef"), weight=None,
                                   applicability="unknown", execution="notRecorded",
                                   expectedClass="unknown", stale=False, rows=[],
                                   findings=[dict(code="TARGET_PROTECTION_AMBIGUOUS", **where)]))
            continue
        protection = protections.get(fault.get("targetRef"))
        if protection is None:
            injections.append(dict(where, run="injection", targetRef=fault.get("targetRef"), weight=None,
                                   applicability="unknown", execution="notRecorded",
                                   expectedClass="unknown", stale=False, rows=[],
                                   findings=[dict(code="TARGET_PROTECTION_MISSING", **where)]))
            continue
        if not fault.get("instancePath") or protection.get("instancePath") != fault.get("instancePath"):
            injections.append(dict(where, run="injection", targetRef=fault.get("targetRef"), weight=None,
                                   applicability="unknown", execution="notRecorded", expectedClass="unknown",
                                   stale=False, rows=[], findings=[dict(code="TARGET_INSTANCE_MISMATCH", **where)]))
            continue
        injection = dict(where, targetRef=fault["targetRef"], bitPositions=fault.get("bitPositions"),
                         snapshot=fault.get("snapshotId"), profile=fault.get("profileId"))
        comparison = by_fault.get(fault["id"], {})
        refs = comparison.get("sourceAnchorRefs")
        scoped = (fault["id"] not in duplicates and
                  (comparison.get("snapshotId"), comparison.get("profileId"), comparison.get("instancePath"))
                  == (snapshot_id, profile_id, fault.get("instancePath")) and isinstance(refs, list)
                  and bool(refs) and all(isinstance(a, str) and a in anchors for a in refs))
        expected = comparison.get("expected") if scoped and isinstance(comparison.get("expected"), dict) else None
        observed = comparison.get("observed") if scoped and isinstance(comparison.get("observed"), dict) else None
        item = ras_contract.compare_run(_protection(protection), injection, expected, observed,
                                        snapshot=snapshot_id, profile=profile_id)
        item["comparisonAnchorRefs"] = list(refs) if scoped else []
        mismatched = bool(comparison) and (comparison.get("snapshotId"), comparison.get("profileId")) != (snapshot_id, profile_id)
        item["comparisonState"] = "current" if scoped else "stale" if mismatched else "unknown"
        if mismatched:
            item["stale"] = True
            item["execution"] = "stale"
            for row in item["rows"]:
                row["status"] = "unknown"
        item["id"] = fault["id"]
        if protection.get("snapshotId") != snapshot_id or protection.get("profileId") != profile_id:
            item["stale"] = True
            item["expectedClass"] = "unknown"
            item["applicability"] = "unknown"
            for row in item["rows"]:
                row["status"] = "unknown"
        (controls if item["run"] == "control" else injections).append(item)
    return dict(snapshotId=snapshot_id, profileId=profile_id, status="ok", controls=controls, injections=injections)
