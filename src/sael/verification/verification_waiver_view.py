"""docs/65 9.3: snapshot-pinned read payload for the waiver GUI.

The list of all shortfalls is not defined by the spec, so `shortfalls` only covers waiver targets; the GUI
states that scope. Core evaluates review, scope and evidence before the Viewer renders the result.
"""
from datetime import datetime, timezone

import reviews
import verification_waiver as waiver_rules


def _evaluation(model, waiver, now, review, digests):
    target = model.records.get(waiver["targetId"])
    if waiver.get("lifecycle") == "deprecated":
        return "unapproved"
    if waiver.get("profileId") != model.profile:
        return "profile_mismatch"
    if review["reviewState"] != "approved":
        return "unapproved"
    expires = waiver_rules.parse_utc(waiver.get("expiresAt"))
    start = waiver_rules.parse_utc(waiver.get("reviewedAt"))
    if not expires or not start or now.tzinfo is None or now < start or not target:
        return "unknown"
    if now >= expires:
        return "expired"
    from sael.source.model_loader import profiles
    if target.get("lifecycle") == "deprecated" or (profiles(target) and model.profile not in profiles(target)):
        return "stale"
    if digests.get(waiver["targetId"]) != waiver.get("targetDigest"):
        return "stale"
    rule = waiver.get("ruleId")
    matched = target.get("ruleId") == rule or any(
        d.get("entityId") == waiver["targetId"] and d.get("ruleId") == rule
        for d in getattr(model, "diagnostics", ()))
    risk = (waiver.get("extensions") or {}).get("risk") or {}
    if not matched or not isinstance(risk, dict) or risk.get("category") not in waiver_rules.CATEGORIES:
        return "unknown"
    refs = risk.get("evidenceRefs")
    if not isinstance(refs, list) or not refs or any(ref not in model.records for ref in refs):
        return "unknown"
    for ref in refs:
        evidence = model.records[ref]
        if evidence.get("lifecycle") == "deprecated" or (profiles(evidence) and model.profile not in profiles(evidence)):
            return "stale"
    if risk["category"] == "unreachable":
        return "unknown"  # A scoped reachability proof is required by the candidate contract.
    return "effective"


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
    evaluations = {w["id"]: _evaluation(model, w, now, review[w["id"]], digests) for w in waivers}
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, now=now.isoformat(), evaluations=evaluations,
                waivers=waivers, shortfalls=[dict(id=key) for key in targets], digests=digests,
                reviews=review, shortfallScope="waiver_targets_only")
