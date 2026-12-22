"""Doc 97 8.3 / doc 87 7.3: pre-send policy check, log redaction, export preview.

Contract types here are review-draft (not final schema). Anything not provable
is denied or reported unknown; a denial is never returned as an empty result.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import os
import re

POLICY_KEYS = frozenset({"id", "allowedProviderIds", "allowedArtifactIds", "allowedClassification",
                         "allowExternal", "expiresAt", "approvalRef"})
REDACTED = "[REDACTED]"
_PATTERNS = (
    re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?i)(x-sael-session\s*[:=]\s*)[^\s,;&\"']+"),
    re.compile(r"(?i)([?&](?:token|session|key|api_key|apikey)=)[^\s&\"']+"),
)


class SendDenied(PermissionError):
    """External send blocked before any network I/O; carries machine-readable reasons."""
    def __init__(self, reasons):
        self.reasons = tuple(reasons)
        super().__init__("external send denied: " + ", ".join(self.reasons))


@dataclass(frozen=True)
class SendPolicy:
    id: str
    allowed_provider_ids: frozenset
    allowed_artifact_ids: frozenset
    allowed_classification: frozenset
    allow_external: bool
    expires_at: str
    approval_ref: str


def parse_policy(data):
    if not isinstance(data, dict) or set(data) - POLICY_KEYS or not POLICY_KEYS <= set(data):
        raise ValueError("send policy must contain exactly the documented keys")
    lists = {}
    for key in ("allowedProviderIds", "allowedArtifactIds", "allowedClassification"):
        value = data[key]
        if not isinstance(value, list) or any(not isinstance(v, str) or not v for v in value):
            raise ValueError(key + " must be a list of non-empty strings")
        lists[key] = frozenset(value)
    if type(data["allowExternal"]) is not bool:
        raise ValueError("allowExternal must be boolean")
    for key in ("id", "expiresAt", "approvalRef"):
        if not isinstance(data[key], str) or not data[key]:
            raise ValueError(key + " must be a non-empty string")
    return SendPolicy(data["id"], lists["allowedProviderIds"], lists["allowedArtifactIds"],
                      lists["allowedClassification"], data["allowExternal"], data["expiresAt"],
                      data["approvalRef"])


def _expiry(text):
    try:
        value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return value if value.tzinfo else None


def check_send(policy, provider_id, artifact_ids, classification, now=None):
    """Return reasons list; empty means allowed. One violation blocks the whole send."""
    if policy is None:
        return ["no-policy"]
    reasons = []
    if not policy.allow_external:
        reasons.append("external-off")
    if provider_id not in policy.allowed_provider_ids:
        reasons.append("provider-not-allowed")
    artifact_ids = tuple(artifact_ids)
    if not artifact_ids:
        reasons.append("manifest-empty")
    if any(a not in policy.allowed_artifact_ids for a in artifact_ids):
        reasons.append("artifact-not-allowed")
    if classification not in policy.allowed_classification:
        reasons.append("classification-not-allowed")
    expiry = _expiry(policy.expires_at)
    if expiry is None:
        reasons.append("expiry-unknown")
    elif expiry <= (now or datetime.now(timezone.utc)):
        reasons.append("policy-expired")
    return reasons


def require_send(policy, provider_id, artifact_ids, classification, now=None):
    reasons = check_send(policy, provider_id, artifact_ids, classification, now)
    if reasons:
        raise SendDenied(reasons)


def secret_values(env_names):
    """Resolve secrets from the process environment only (never from files or logs)."""
    return tuple(v for v in (os.environ.get(n) for n in env_names) if v and len(v) >= 4)


def redact(text, secrets=()):
    text = str(text)
    for secret in sorted(secrets, key=len, reverse=True):
        text = text.replace(secret, REDACTED)
    for pattern in _PATTERNS:
        if pattern.groups == 1:
            text = pattern.sub(lambda m: m.group(1) + REDACTED, text)
        else:
            text = pattern.sub(REDACTED, text)
    return text


def export_preview(entries, secrets=()):
    """Preview of a diagnostics export; nothing is written or sent by this call."""
    lines = [redact(entry, secrets) for entry in entries]
    changed = sum(1 for a, b in zip(entries, lines) if str(a) != b)
    return {"lines": lines, "lineCount": len(lines), "redactedLineCount": changed,
            "written": False, "requiresConfirmation": True}
