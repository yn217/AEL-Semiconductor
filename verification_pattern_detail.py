"""Pattern-level verdict aggregation (docs/56 9.4, docs/09 status rules)."""

RESULTS = ("pass", "fail", "not_run", "inconclusive", "blocked", "na")
FRESHNESS = ("current", "stale", "demo", "blocked", "none")


def pattern_verdict(profile_id, snapshot_id, checkpoints):
    """checkpoints: dicts {id, required, result, freshness, profileId?, snapshotId?, naApproved?}.

    Result and freshness are reported separately. Only current evidence from the
    same profile/snapshot counts; anything else leaves the checkpoint unjudged.
    """
    if not isinstance(checkpoints, list):
        raise ValueError("checkpoints must be a list")
    seen, items = set(), []
    for cp in checkpoints:
        cid = cp.get("id")
        if not cid or cid in seen:
            raise ValueError(f"checkpoint id missing or duplicated: {cid!r}")
        seen.add(cid)
        result, fresh = cp.get("result", "not_run"), cp.get("freshness", "none")
        if result not in RESULTS or fresh not in FRESHNESS:
            raise ValueError(f"unknown result/freshness for {cid}: {result}/{fresh}")
        mismatch = (cp.get("profileId", profile_id) != profile_id
                    or cp.get("snapshotId", snapshot_id) != snapshot_id)
        if mismatch:
            fresh = "none"
        counted = None
        if result == "na":
            counted = "na" if cp.get("naApproved") is True else None
        elif fresh == "current" and result in ("pass", "fail"):
            counted = result
        items.append(dict(id=cid, required=cp.get("required") is True, result=result,
                          freshness=fresh, counted=counted, mismatch=mismatch))
    required = [i for i in items if i["required"]]
    if not required:
        status, reason = "unknown", "no required checkpoint"
    elif any(i["counted"] == "fail" for i in required):
        status, reason = "fail", "required checkpoint failed"
    elif all(i["counted"] == "pass" for i in required):
        status, reason = "pass", "all required checkpoints passed"
    elif all(i["counted"] == "na" for i in required):
        status, reason = "na", "all required checkpoints approved NA"
    elif any(i["counted"] == "na" for i in required) and all(i["counted"] in ("pass", "na") for i in required):
        status, reason = "unknown", "pass/NA mix is not defined by the spec"
    else:
        status, reason = "incomplete", "required checkpoint not passed"
    return dict(status=status, reason=reason, profileId=profile_id, snapshotId=snapshot_id,
                checkpoints=items)
