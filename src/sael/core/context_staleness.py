"""Per-candidate context dependency record and stale judgement (EXT-143 candidate, docs/context-dependency-contract.md section 7)."""


def dependency_record(candidate_id, manifest, log_versions=None):
    """Keep only what this candidate depended on: provided unit digests,
    omitted required units, the search scope and the log versions it read."""
    # Only explicit searched artifacts establish a search scope. Provided
    # units do not describe zero-hit searches or the full searched inventory.
    scope = sorted({s for s in manifest.get("searchScope", ()) if isinstance(s, str) and s.strip()})
    omitted = [o["unitId"] for o in manifest.get("omittedUnits", ()) if o.get("required")]
    return {
        "candidateId": candidate_id,
        "targetKeys": list(manifest.get("targetKeys", ())),
        "units": {u["unitId"]: u.get("rawDigest") for u in manifest.get("providedUnits", ())},
        "unitArtifacts": {u["unitId"]: u.get("artifactId") for u in manifest.get("providedUnits", ())},
        "requiredOmitted": sorted(omitted),
        "searchScope": scope if manifest.get("searchQueries") else [],
        "logs": {key: (log_versions or {}).get(key) for key in manifest.get("usedLogIds", ())
                 if isinstance(key, str) and key.strip()},
        "searchScopeKnown": not manifest.get("searchQueries") or bool(scope),
    }


def judge_candidate(record, current_units, current_logs):
    """current_units: {unitId: {"rawDigest", "artifactId"}} for the current input range;
    current_logs: {logId: version}. Returns (state, reasons). Changes the candidate
    does not depend on never affect it; unprovable impact is "unknown"."""
    stale, unknown = [], []
    for uid, digest in sorted(record["units"].items()):
        cur = current_units.get(uid)
        if cur is None:
            stale.append(f"unit removed: {uid}")
        elif (record.get("unitArtifacts", {}).get(uid) is not None
              and cur.get("artifactId") != record["unitArtifacts"][uid]):
            stale.append(f"unit artifact changed: {uid}")
        elif not isinstance(digest, str) or not digest.strip() or not isinstance(cur.get("rawDigest"), str) or not cur["rawDigest"].strip():
            unknown.append(f"digest unavailable: {uid}")
        elif cur["rawDigest"] != digest:
            stale.append(f"unit changed: {uid}")
    for lid, version in sorted(record["logs"].items()):
        if lid not in current_logs:
            stale.append(f"log removed: {lid}")
        elif not isinstance(version, str) or not version.strip() or not isinstance(current_logs[lid], str) or not current_logs[lid].strip():
            unknown.append(f"log version unavailable: {lid}")
        elif current_logs[lid] != version:
            stale.append(f"log version changed: {lid}")
    known = set(record["units"]) | set(record["requiredOmitted"])
    if record["requiredOmitted"]:
        unknown.append("required context was not supplied")
    if record.get("searchScopeKnown") is False:
        unknown.append("searched scope unavailable")
    scope = set(record["searchScope"])
    for uid, cur in sorted(current_units.items()):
        if uid not in known and cur.get("artifactId") in scope:
            unknown.append(f"new unit in search scope: {uid}")
    if stale:
        return "stale", stale + unknown
    if unknown:
        return "unknown", unknown
    return "current", []


def evaluate(records, current_units, current_logs):
    """Return {candidateId: {"state", "reasons"}} for each record."""
    out = {}
    for rec in records:
        state, reasons = judge_candidate(rec, current_units, current_logs)
        out[rec["candidateId"]] = {"state": state, "reasons": reasons}
    return out
