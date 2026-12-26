"""EXT-109 candidate: project rule pack scope/version resolution (deterministic, no I/O)."""
from datetime import datetime, timezone


def _utc(text):
    if not isinstance(text, str) or not text.endswith("Z"):
        raise ValueError("timestamp must be UTC 'Z' form")
    return datetime.fromisoformat(text[:-1] + "+00:00").astimezone(timezone.utc)


def select_targets(profile, instances, allowed_profile, instance):
    if instances is None:
        return {"status": "unknown_scope", "targets": []}
    if profile != allowed_profile:
        return {"status": "no_targets", "targets": []}
    hit = sorted(i["path"] for i in instances if i["path"] == instance)
    return {"status": "ok" if hit else "no_targets", "targets": hit}


def check_override(locked, parent_digest, override_parent_digest, approved, subset):
    if locked:
        return "override_locked"
    if parent_digest != override_parent_digest:
        return "override_parent_mismatch"
    if approved is not True:
        return "override_unapproved"
    if subset is not True:
        return "override_scope_unproven"
    return "override_adopted"


def waiver_state(waiver, scope, checked_at):
    if not waiver or waiver.get("approved") is not True:
        return "none"
    if waiver.get("scope") != scope:
        return "scope_mismatch"
    if _utc(checked_at) >= _utc(waiver["expiry"]):
        return "expired"
    return "active"


def gate(assessment, state):
    """A waiver changes only the gate; the assessment itself is never rewritten."""
    if assessment in ("pass", "not_applicable"):
        return "open"
    return "waived" if state == "active" else "blocking"


def freshness(old, current):
    keys = ("snapshot", "profile", "ruleDigest", "observedDigest")
    same = all(isinstance(old.get(k), str) and old[k] and old[k] == current.get(k) for k in keys)
    return {"freshness": "current" if same else "stale"}


def resolve_packs(packs, adopted, project, profile, now):
    """Classify each pack record for (project, profile).

    adopted maps packId to the digest pinned for this profile. A same-named pack
    with another revision/digest is never applied.
    """
    out = []
    for p in sorted(packs, key=lambda p: (p["packId"], p["revision"], p["digest"])):
        if p.get("project") != project:
            status = "out_of_scope"
        elif p.get("state") != "approved":
            status = "not_approved"
        elif p["packId"] not in adopted:
            status = "not_adopted"
        elif adopted[p["packId"]] != p["digest"]:
            status = "version_mismatch"
        else:
            status = "applied"
        entry = {"packId": p["packId"], "revision": p["revision"], "digest": p["digest"], "status": status}
        if p.get("waiver") is not None:
            scope = {"project": project, "profile": profile, "digest": p["digest"]}
            entry["waiverState"] = waiver_state(p["waiver"], scope, now)
        out.append(entry)
    return out
