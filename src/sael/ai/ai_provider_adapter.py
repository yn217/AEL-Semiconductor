"""AI provider send policy (docs/87 §7.3). Pure decision logic; no network I/O."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256

FORBIDDEN_CAPABILITIES = ("fileReference", "toolUse", "shell")
_POLICY_KEYS = {"id", "allowedProviderIds", "allowedArtifactIds", "allowedClassification",
                "allowExternal", "expiresAt", "approvalRef"}


@dataclass(frozen=True)
class Policy:
    id: str
    allowedProviderIds: frozenset = frozenset()
    allowedArtifactIds: frozenset = frozenset()
    allowedClassification: frozenset = frozenset()
    allowExternal: bool = False
    expiresAt: str | None = None
    approvalRef: str | None = None


def policy_from_dict(data):
    if not isinstance(data, dict) or set(data) - _POLICY_KEYS or not isinstance(data.get("id"), str) or not data["id"]:
        raise ValueError("invalid send policy")
    lists = {}
    for key in ("allowedProviderIds", "allowedArtifactIds", "allowedClassification"):
        value = data.get(key, [])
        if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
            raise ValueError("invalid send policy")
        lists[key] = frozenset(value)
    allow = data.get("allowExternal", False)
    if not isinstance(allow, bool):
        raise ValueError("invalid send policy")
    for key in ("expiresAt", "approvalRef"):
        if data.get(key) is not None and not isinstance(data[key], str):
            raise ValueError("invalid send policy")
    return Policy(data["id"], allowExternal=allow, expiresAt=data.get("expiresAt"),
                  approvalRef=data.get("approvalRef"), **lists)


def _expired(expires_at, now):
    """True/False, or None when expiresAt is missing or unparsable (unknown)."""
    if not isinstance(expires_at, str):
        return None
    try:
        when = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        return None
    return when <= now


def check_send(policy, provider, manifest, now=None):
    """Intersect manifest with policy just before sending.

    provider: {providerId, locality, toolPolicy?}; manifest: [{artifactId, classification}].
    Returns {status: "allow"|"blocked", reasons, undetermined, counts}. Any violation blocks;
    insufficient evidence is listed in `undetermined` and never allows.
    Reasons carry codes and counts/ids only, never content.
    """
    now = now or datetime.now(timezone.utc)
    reasons = []
    undetermined = set()
    items = list(manifest) if isinstance(manifest, (list, tuple)) else None
    if policy is None:
        reasons.append("no-policy")
    if items is None:
        reasons.append("manifest-invalid")
        items = []
    if policy is not None:
        if not isinstance(policy.approvalRef, str) or not policy.approvalRef.strip():
            undetermined.add("approval-unknown")
        locality = provider.get("locality") if isinstance(provider, dict) else None
        if locality not in ("local", "remote"):
            undetermined.add("locality-unknown")
        if locality != "local" and not policy.allowExternal:
            reasons.append("external-send-disabled")
        provider_id = provider.get("providerId") if isinstance(provider, dict) else None
        if not isinstance(provider_id, str) or not provider_id or provider_id not in policy.allowedProviderIds:
            reasons.append("provider-not-allowed")
        expired = _expired(policy.expiresAt, now)
        if expired is None:
            undetermined.add("expiry-unknown")
        elif expired:
            reasons.append("policy-expired")
        if not items:
            reasons.append("manifest-empty")
        bad_artifacts = bad_class = 0
        for item in items:
            if not isinstance(item, dict):
                bad_artifacts += 1
                continue
            artifact_id = item.get("artifactId")
            if not isinstance(artifact_id, str) or not artifact_id or artifact_id not in policy.allowedArtifactIds:
                bad_artifacts += 1
            if not isinstance(item.get("classification"), str) or not item["classification"]:
                undetermined.add("classification-unknown")
            elif item["classification"] not in policy.allowedClassification:
                bad_class += 1
        if bad_artifacts:
            reasons.append("artifact-not-allowed")
        if bad_class:
            reasons.append("classification-not-allowed")
    else:
        bad_artifacts = bad_class = 0
    tool = provider.get("toolPolicy") if isinstance(provider, dict) else None
    safe_tool_policy = (tool == "none" or isinstance(tool, dict) and
                        not set(tool) - set(FORBIDDEN_CAPABILITIES) and
                        all(value is False for value in tool.values()))
    if tool is not None and not safe_tool_policy:
        reasons.append("forbidden-capability")
    reasons.extend(undetermined)
    return {"status": "blocked" if reasons else "allow", "reasons": sorted(set(reasons)),
            "undetermined": sorted(undetermined),
            "counts": {"manifest": len(items), "artifactViolations": bad_artifacts,
                       "classificationViolations": bad_class}}


def sanitize_request(payload):
    """Adapter-side enforcement: drop nothing silently; reject file refs, tools, shell."""
    if not isinstance(payload, dict):
        raise ValueError("invalid provider payload")
    for key in ("tools", "tool_choice", "file_ids", "files", "shell", "attachments"):
        if key in payload:
            raise ValueError("provider payload requests forbidden capability: " + key)
    if set(payload) - {"model", "instructions", "input", "store", "max_output_tokens", "text", "reasoning"}:
        raise ValueError("provider payload contains unsupported fields")
    if "store" in payload and payload["store"] is not False:
        raise ValueError("provider storage is forbidden")
    if "text" in payload:
        text = payload["text"]
        fmt = text.get("format") if isinstance(text, dict) else None
        if (not isinstance(text, dict) or set(text) != {"format"} or not isinstance(fmt, dict)
                or set(fmt) != {"type", "name", "strict", "schema"} or fmt["type"] != "json_schema"
                or fmt["strict"] is not True or not isinstance(fmt["schema"], dict)):
            raise ValueError("only strict JSON schema output is permitted")
    if "reasoning" in payload and (not isinstance(payload["reasoning"], dict)
            or set(payload["reasoning"]) != {"effort"}):
        raise ValueError("unsupported reasoning parameters")
    # The adapter sends serialized text. Structured input can contain file or
    # tool references that would bypass the manifest's artifact checks.
    if "input" in payload and not isinstance(payload["input"], str):
        raise ValueError("provider input must be serialized text")
    return payload


def log_record(policy, provider_id, manifest, decision, text_for_digest=b""):
    """Log-safe record: digest, counts and diagnostics only; no content or key."""
    data = text_for_digest if isinstance(text_for_digest, bytes) else str(text_for_digest).encode("utf-8")
    return {"policyId": policy.id if policy else None, "providerId": provider_id,
            "status": decision["status"], "diagnostics": decision["reasons"],
            "manifestCount": decision["counts"]["manifest"], "inputDigest": sha256(data).hexdigest()}
