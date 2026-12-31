"""EXT-143 scoped candidate trace. Read-only, local, and never an approval.

The caller supplies authorized unit metadata and versioned search/log inventories.
Only the references actually supplied to this candidate are retained.
"""
import json

from sael.ai.ai_context_collection import digest
from sael.core.context_staleness import judge_candidate


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _key(*parts):
    return json.dumps(parts, ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def _unit_key(unit):
    if not all(_text(unit.get(k)) for k in ("unitId", "scopeKey", "artifactId")):
        raise ValueError("unitId, scopeKey and artifactId are required")
    return _key(unit["unitId"], unit["scopeKey"])


def _unit_index(units):
    result = {}
    for unit in units:
        key = _unit_key(unit)
        if key in result:
            raise ValueError("duplicate scoped unit")
        raw = unit.get("rawDigest")
        # A missing source digest cannot be made valid by hashing metadata.
        fingerprint = digest({k: unit.get(k) for k in (
            "rawDigest", "representation", "representationDigest", "span", "sourceRef"
        )}) if _text(raw) else None
        result[key] = {"artifactId": unit["artifactId"], "rawDigest": fingerprint}
    return result


def pin_candidate_context(candidate_id, manifest, *, log_refs=(), logs=None,
                          search_refs=(), searches=None):
    """Pin supplied unit ranges and explicitly used log/search versions.

    Search versions must describe the searched inventory, including zero hits.
    Log references identify a log and its input range, not the whole log.
    """
    if not _text(candidate_id) or not _text(manifest.get("snapshotId")) or not _text(manifest.get("profileId")):
        raise ValueError("candidate, snapshot and profile required")
    units = _unit_index(manifest.get("providedUnits", ()))
    logs, searches = logs or {}, searches or {}
    refs = {}
    for kind, keys, versions in (("log", log_refs, logs), ("search", search_refs, searches)):
        for key in keys:
            if not _text(key):
                raise ValueError("invalid dependency reference")
            version = versions.get(key)
            refs[_key(kind, key)] = version if _text(version) else None
    return {"candidateId": candidate_id, "snapshotId": manifest["snapshotId"], "profileId": manifest["profileId"],
            "units": {k: v["rawDigest"] for k, v in units.items()},
            "unitArtifacts": {k: v["artifactId"] for k, v in units.items()},
            "requiredOmitted": [o.get("key", o.get("unitId")) for o in manifest.get("omittedUnits", ())
                                if o.get("required")],
            "searchScope": [], "searchScopeKnown": not manifest.get("searchQueries") or bool(search_refs), "logs": refs}


def evaluate_candidate_context(record, current_units, *, logs=None, searches=None,
                               snapshot_id=None, profile_id=None):
    """Use the existing staleness evaluator on scoped input fingerprints."""
    units = _unit_index(current_units)
    versions = {}
    for kind, values in (("log", logs or {}), ("search", searches or {})):
        for key, version in values.items():
            versions[_key(kind, key)] = version if _text(version) else None
    state, reasons = judge_candidate(record, units, versions)
    if not _text(snapshot_id) or not _text(profile_id) or not _text(record.get("profileId")):
        state, reasons = "unknown", reasons + ["evaluation snapshot or profile unavailable"]
    elif profile_id != record["profileId"]:
        state, reasons = "stale", reasons + ["profile changed"]
    return {"candidateId": record["candidateId"], "state": state, "reasons": reasons,
            "originalSnapshotId": record["snapshotId"], "evaluatedSnapshotId": snapshot_id,
            "originalProfileId": record.get("profileId"), "evaluatedProfileId": profile_id,
            "approved": False}
