"""EDA adapter boundary (docs/93 8.1): capability declaration, import manifest and raw/normalized evidence checks.

Read-only. Nothing here executes tools or guesses semantics; unknown input yields unsupported/unknown/errors.
"""
import hashlib
import json
import re

CAPABILITY_FIELDS = ("adapterId", "adapterVersion", "toolName", "supportedToolVersions", "formatVersions",
                     "artifactKinds", "metrics", "readOnly", "limitations")
MANIFEST_FIELDS = ("importId", "adapterId", "adapterVersion", "toolVersion", "snapshotId", "profileId",
                   "compileDigest", "inputArtifacts", "requestedKinds")
RAW_FIELDS = ("artifactRef", "relativePath", "byteLength", "sha256", "format", "mediaType")
EVIDENCE_FIELDS = ("kind", "recordRef", "rawArtifactRef", "rawLocator", "unit", "quality", "diagnostics",
                   "scopeDigest")
SHA256 = re.compile(r"[0-9a-f]{64}")
LIST_FIELDS = ("supportedToolVersions", "formatVersions", "artifactKinds", "metrics", "limitations")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _missing(obj, fields):
    return [f for f in fields if f not in obj] if isinstance(obj, dict) else list(fields)


def validate_capability(cap):
    errors = [f"missing {f}" for f in _missing(cap, CAPABILITY_FIELDS)]
    if errors:
        return errors
    for f in ("adapterId", "adapterVersion", "toolName"):
        if not _text(cap[f]):
            errors.append(f"invalid {f}")
    for f in LIST_FIELDS:
        if not isinstance(cap[f], list) or not all(_text(v) for v in cap[f]):
            errors.append(f"invalid {f}")
    if cap["readOnly"] is not True:
        errors.append("readOnly must be true for initial adapters")
    return errors


def supports(cap, toolName, toolVersion, formatVersion, artifactKind):
    """Exact-match support check. toolName alone never yields 'supported'."""
    errors = validate_capability(cap)
    if errors:
        return dict(status="unknown", reasons=errors)
    if cap["toolName"] != toolName:
        return dict(status="unsupported", reasons=["toolName"])
    reasons = [name for name, ok in (("toolVersion", toolVersion in cap["supportedToolVersions"]),
                                     ("formatVersion", formatVersion in cap["formatVersions"]),
                                     ("artifactKind", artifactKind in cap["artifactKinds"])) if not ok]
    return dict(status="unsupported", reasons=reasons) if reasons else dict(status="supported", reasons=[])


def validate_raw_artifact(raw, data=None):
    """Return (errors, complete). With data, byteLength and sha256 are checked; a mismatch is incomplete."""
    errors = [f"missing {f}" for f in _missing(raw, RAW_FIELDS)]
    if errors:
        return errors, False
    path = raw["relativePath"]
    if not _text(path) or path.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", path) \
            or ".." in path.replace("\\", "/").split("/"):
        errors.append("unsafe relativePath")
    if not isinstance(raw["byteLength"], int) or isinstance(raw["byteLength"], bool) or raw["byteLength"] < 0:
        errors.append("invalid byteLength")
    if not isinstance(raw["sha256"], str) or not SHA256.fullmatch(raw["sha256"]):
        errors.append("invalid sha256")
    for f in ("artifactRef", "format", "mediaType"):
        if not _text(raw[f]):
            errors.append(f"invalid {f}")
    complete = not errors
    if data is not None and not errors:
        if len(data) != raw["byteLength"]:
            errors.append("byteLength mismatch (truncated or changed)")
            complete = False
        elif hashlib.sha256(data).hexdigest() != raw["sha256"]:
            errors.append("sha256 mismatch")
            complete = False
    elif data is None:
        complete = False
    return errors, complete


def validate_manifest(manifest, cap, snapshot_id=None, profile_id=None):
    errors = [f"missing {f}" for f in _missing(manifest, MANIFEST_FIELDS)]
    if errors:
        return errors
    for f in ("importId", "adapterId", "adapterVersion", "toolVersion", "snapshotId", "profileId", "compileDigest"):
        if not _text(manifest[f]):
            errors.append(f"invalid {f}")
    if "runId" in manifest and not _text(manifest["runId"]):
        errors.append("invalid runId")
    cap_errors = validate_capability(cap)
    if cap_errors:
        return errors + ["capability: " + e for e in cap_errors]
    if manifest["adapterId"] != cap["adapterId"] or manifest["adapterVersion"] != cap["adapterVersion"]:
        errors.append("adapter mismatch")
    if manifest["toolVersion"] not in cap["supportedToolVersions"]:
        errors.append("unsupported toolVersion")
    if snapshot_id is not None and manifest["snapshotId"] != snapshot_id:
        errors.append("snapshot mismatch")
    if profile_id is not None and manifest["profileId"] != profile_id:
        errors.append("profile mismatch")
    kinds = manifest["requestedKinds"]
    if not isinstance(kinds, list) or not kinds or not all(_text(k) for k in kinds):
        errors.append("invalid requestedKinds")
    else:
        errors += [f"unsupported kind {k}" for k in kinds if k not in cap["artifactKinds"]]
    inputs = manifest["inputArtifacts"]
    if not isinstance(inputs, list) or not inputs:
        errors.append("invalid inputArtifacts")
    else:
        refs = set()
        for i, raw in enumerate(inputs):
            errs, _ = validate_raw_artifact(raw)
            errors += [f"inputArtifacts[{i}]: {e}" for e in errs]
            ref = raw.get("artifactRef") if isinstance(raw, dict) else None
            if ref in refs:
                errors.append(f"duplicate artifactRef {ref}")
            refs.add(ref)
    return errors


def manifest_digest(manifest):
    blob = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(blob.encode("ascii")).hexdigest()


def register(registry, manifest):
    """Idempotent registration keyed by runId (importId when absent). Same key, different digest -> 409."""
    key = manifest.get("runId") or manifest["importId"]
    digest = manifest_digest(manifest)
    known = registry.get(key)
    if known is None:
        registry[key] = digest
        return dict(status=201, result="created", digest=digest)
    if known == digest:
        return dict(status=200, result="idempotent", digest=digest)
    return dict(status=409, result="conflict", digest=digest, existing=known)


def validate_evidence(item, raw_refs):
    """Check a NormalizedEvidence record; rawLocator must point at a preserved original position."""
    errors = [f"missing {f}" for f in _missing(item, EVIDENCE_FIELDS)]
    if errors:
        return errors
    for f in ("kind", "recordRef", "rawArtifactRef", "scopeDigest"):
        if not _text(item[f]):
            errors.append(f"invalid {f}")
    if item["rawArtifactRef"] not in raw_refs:
        errors.append("unknown rawArtifactRef")
    loc = item["rawLocator"]
    has_pos = isinstance(loc, dict) and any(
        isinstance(loc.get(k), int) and not isinstance(loc.get(k), bool) and loc[k] >= 1
        for k in ("line", "record"))
    if not has_pos:
        errors.append("rawLocator needs line or record position")
    if item["unit"] is not None and not _text(item["unit"]):
        errors.append("invalid unit")
    if not _text(item["quality"]):
        errors.append("invalid quality")
    if not isinstance(item["diagnostics"], list):
        errors.append("invalid diagnostics")
    return errors


def convert(value, unit, target, units):
    """Convert with a registered unit table, keeping the original value and unit. Unknown units -> unknown."""
    from decimal import Decimal
    a, b = units.get(unit), units.get(target)
    if not a or not b or a[0] != b[0]:
        return dict(status="unknown", original=dict(value=str(value), unit=unit))
    converted = Decimal(str(value)) * Decimal(a[1]) / Decimal(b[1])
    return dict(status="converted", value=str(converted), unit=target, original=dict(value=str(value), unit=unit))


def authorize_execution(request, approvals):
    """Adapters are read-only; execution requires an explicit approval for that exact request id."""
    ok = isinstance(request, dict) and request.get("id") in approvals
    return dict(allowed=bool(ok), reason=None if ok else "external execution not approved")
