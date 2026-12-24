"""docs/65 9.3: snapshot-pinned read payload for the waiver GUI.

The list of all shortfalls is not defined by the spec, so `shortfalls` only covers waiver targets; the GUI
states that scope. Waiver validity is judged by the Viewer module from this raw data (single rule set).
"""
from datetime import datetime, timezone

import reviews


def read_view(model, now=None):
    now = now or datetime.now(timezone.utc)
    waivers = list(model.by_kind.get("Waiver", []))
    targets = sorted({w["targetId"] for w in waivers})
    digests = {key: model.target_digest(key) for key in targets if key in model.records}
    review = {}
    for waiver in waivers:
        info = reviews.describe(model, waiver)
        review[waiver["id"]] = dict(reviewState=info["reviewState"], canApprove=info["canApprove"],
                                    targetDigest=info["targetDigest"])
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, now=now.isoformat(),
                waivers=waivers, shortfalls=[dict(id=key) for key in targets], digests=digests,
                reviews=review, shortfallScope="waiver_targets_only")
