"""Security/confidentiality contracts of docs/97 sections 8.1 (trust boundary, review draft),
8.2 (API/file contract, v0.24 review draft) and 8.3 / doc 87 7.3 (pre-send policy check,
log redaction, export preview).

Limits are configuration candidates; unset limits are reported as "unknown".
Contract types here are review-draft (not final schema). Anything not provable
is denied or reported unknown; a denial is never returned as an empty result.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import secrets
import stat
import uuid
from pathlib import Path, PureWindowsPath

ZONES = ("project_root", "dependency_root", "core_api", "browser", "external_provider")
ALLOW, DENY, UNKNOWN = "allow", "deny", "unknown"
NETWORK_POLICIES = frozenset({"none", "loopback"})
DEPLOYMENT_MODES = frozenset({"single_local"})


@dataclass(frozen=True)
class TrustBoundary:
    id: str
    allowedRoots: tuple = ()
    allowedOperations: tuple = ()
    networkPolicy: str = "none"
    classificationPolicy: str | None = None
    zone: str | None = None


@dataclass(frozen=True)
class AccessPolicy:
    sessionScope: str
    artifactAllowlist: tuple = ()
    writeKinds: tuple = ()
    externalConsentRef: str | None = None


@dataclass(frozen=True)
class AuditEvent:
    eventId: str
    at: str
    actorOrSessionRef: str
    action: str
    scopeDigest: str
    decision: str
    reason: str


@dataclass(frozen=True)
class Decision:
    decision: str
    reason: str


def _canon(path):
    return os.path.normcase(os.path.realpath(path))


def _inside(path, root):
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:
        return False


def validate_boundary(boundary):
    """Return diagnostics; an empty list means the declaration is well-formed."""
    errors = []
    if not boundary.id:
        errors.append("id missing")
    if boundary.zone is not None and boundary.zone not in ZONES:
        errors.append(f"unknown zone: {boundary.zone}")
    if boundary.networkPolicy not in NETWORK_POLICIES:
        errors.append(f"unknown networkPolicy: {boundary.networkPolicy}")
    return errors


def check_zone_separation(boundaries):
    """Return diagnostics for a set of boundaries; empty means the zones are separated.

    Only what 8.1 states is enforced: each zone is declared at most once, and roots of
    different zones never overlap. Per-zone operation/network matrices are not in the spec.
    """
    errors = []
    seen = {}
    for boundary in boundaries:
        errors.extend(f"{boundary.id or '?'}: {e}" for e in validate_boundary(boundary))
        if boundary.zone is None:
            errors.append(f"{boundary.id}: zone undefined")
        elif boundary.zone in seen:
            errors.append(f"zone declared twice: {boundary.zone}")
        else:
            seen[boundary.zone] = boundary
    zones = list(seen)
    for i, a in enumerate(zones):
        for b in zones[i + 1:]:
            for ra in seen[a].allowedRoots:
                for rb in seen[b].allowedRoots:
                    ca, cb = _canon(ra), _canon(rb)
                    if _inside(ca, cb) or _inside(cb, ca):
                        errors.append(f"roots overlap between {a} and {b}")
    return errors


def evaluate_zone_path(boundaries, zone, path):
    """Allow a path only via the boundary of the named zone; other zones' roots do not count."""
    if check_zone_separation(boundaries):
        return Decision(UNKNOWN, "zones not separated")
    for boundary in boundaries:
        if boundary.zone == zone:
            return evaluate_path(boundary, path)
    return Decision(UNKNOWN, "zone not declared")


def evaluate_path(boundary, path):
    """Allow only when the canonical path is inside an allowed root."""
    if validate_boundary(boundary):
        return Decision(UNKNOWN, "boundary invalid")
    if not boundary.allowedRoots:
        return Decision(DENY, "no allowed root")
    target = _canon(path)
    if any(_inside(target, _canon(root)) for root in boundary.allowedRoots):
        return Decision(ALLOW, "inside allowed root")
    return Decision(DENY, "outside allowed roots")


def evaluate_operation(boundary, policy, operation, *, write_kind=None, network=False, deployment="single_local"):
    if deployment not in DEPLOYMENT_MODES:
        return Decision(DENY, "shared/LAN exposure requires a separate design")
    if validate_boundary(boundary):
        return Decision(UNKNOWN, "boundary invalid")
    if not policy.sessionScope:
        return Decision(UNKNOWN, "session scope undefined")
    if operation not in boundary.allowedOperations:
        return Decision(DENY, "operation not allowed")
    if write_kind is not None and write_kind not in policy.writeKinds:
        return Decision(DENY, "write kind not allowed")
    if network:
        if boundary.zone == "external_provider" and not policy.externalConsentRef:
            return Decision(DENY, "external consent missing")
        if boundary.networkPolicy == "none":
            return Decision(DENY, "network denied")
    return Decision(ALLOW, "permitted")


def evaluate_artifact(policy, artifact_id):
    if artifact_id in policy.artifactAllowlist:
        return Decision(ALLOW, "artifact allowlisted")
    return Decision(DENY, "artifact not allowlisted")


def session_identity(session_ref):
    """A session token identifies a session only; it never proves a person."""
    return {"actorOrSessionRef": session_ref, "kind": "session", "identityVerified": False}


def scope_digest(scope):
    data = json.dumps(scope, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return "sha256:" + hashlib.sha256(data.encode("utf-8")).hexdigest()


def make_audit_event(at, session_ref, action, scope, decision):
    return AuditEvent(uuid.uuid4().hex, at, session_ref, action, scope_digest(scope),
                      decision.decision, decision.reason)


CSP = "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
LOOPBACK_HOSTS = ("127.0.0.1", "localhost")


def host_origin_allowed(host, origin, port, *, write=False, navigation=False, fetch_site="none"):
    if host not in tuple(f"{name}:{port}" for name in LOOPBACK_HOSTS):
        return False
    if (write or origin) and origin != "http://" + host:
        return False
    return fetch_site in ("same-origin", "none") or navigation


def session_valid(presented, token):
    return bool(token) and secrets.compare_digest((presented or "").encode(), token.encode())


def request_content_length(headers, max_bytes):
    """Accept one unambiguous bounded HTTP body length, without transfer coding."""
    lengths = headers.get_all("Content-Length", [])
    types = headers.get_all("Content-Type", [])
    if (len(lengths) != 1 or len(types) != 1 or headers.get_all("Transfer-Encoding", [])
            or not re.fullmatch(r"[0-9]{1,10}", lengths[0])):
        raise ValueError("Invalid request framing")
    size = int(lengths[0])
    if not 0 < size <= max_bytes or headers.get_content_type() != "application/json":
        raise ValueError("Expected bounded JSON")
    return size


def sensitive_url(url, session_token=None):
    """Reject credentials in URLs, including percent-encoded query names."""
    from urllib.parse import parse_qsl, unquote, urlsplit
    try:
        decoded = url
        # Check each decoding layer. Proxies and clients may decode a URL
        # differently, so nested escapes must not bypass the credential check.
        for _ in range(4):
            if session_token and session_token in decoded:
                return True
            parts = urlsplit(decoded)
            if parts.scheme or parts.netloc or decoded.startswith("//"):
                return True
            query = parse_qsl(parts.query, keep_blank_values=True, max_num_fields=1000)
            if any(re.sub(r"[^a-z0-9]", "", key.lower()) in _SECRET_FIELDS | {"key"} for key, _ in query):
                return True
            next_value = unquote(decoded)
            if next_value == decoded:
                return False
            decoded = next_value
        # Excessively nested encoding is ambiguous.
        return unquote(decoded) != decoded
    except ValueError:
        return True


_SECRET_FIELDS = frozenset(("authorization", "proxyauthorization", "cookie", "setcookie", "apikey",
                            "accesstoken", "refreshtoken", "session", "sessionid", "sessiontoken",
                            "xsaelsession", "password", "secret", "credentials", "token", "licenseinfo"))


def redact_value(value, secrets=(), depth=0):
    """Redact structured exports before JSON encoding so escaping stays valid."""
    if depth > 32:
        return REDACTED
    if isinstance(value, dict):
        return {redact(str(k), secrets): REDACTED if re.sub(r"[^a-z0-9]", "", str(k).lower()) in _SECRET_FIELDS
                else redact_value(v, secrets, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_value(v, secrets, depth + 1) for v in value]
    if isinstance(value, str):
        return redact(value, secrets)
    return value


def redact_token(text, token):
    return text.replace(token, "[redacted]") if token and isinstance(text, str) else text


def contains_token(value, token):
    return bool(token) and token in repr(value)


def _is_link(st):
    return stat.S_ISLNK(st.st_mode) or bool(
        getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def check_relative_path(root, name):
    """Return the canonical path below root or raise ValueError."""
    if not isinstance(name, str) or not name or "\0" in name:
        raise ValueError("unsafe path")
    win = PureWindowsPath(name)
    if (win.anchor or win.drive or name.startswith(("\\\\", "//")) or ":" in name
            or ".." in win.parts or any(win.parts and PureWindowsPath(p).is_reserved() for p in win.parts)):
        raise ValueError("absolute, UNC, device or parent path forbidden")
    root = Path(root).resolve(strict=True)
    path = root
    for part in win.parts:
        path /= part
        try:
            st = path.lstat()
        except FileNotFoundError:
            continue
        if _is_link(st):
            raise ValueError("link or junction forbidden")
    canonical = path.resolve()
    root_text = os.path.normcase(str(root))
    canonical_text = os.path.normcase(str(canonical))
    if canonical_text != root_text and not canonical_text.startswith(root_text.rstrip(os.sep) + os.sep):
        raise ValueError("outside root")
    return canonical


def open_checked(root, name, *, writable=False):
    """Open a regular file under root without following a swapped parent link."""
    path = check_relative_path(root, name)
    root = Path(root).resolve(strict=True)
    if os.name == "posix" and os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"):
        parts = PureWindowsPath(name).parts
        if not parts:
            raise ValueError("file path required")
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for part in parts[:-1]:
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                os.close(directory)
                directory = child
            access = os.O_RDWR if writable else os.O_RDONLY
            fd = os.open(parts[-1], access | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        finally:
            os.close(directory)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or (writable and info.st_nlink != 1):
            os.close(fd)
            raise ValueError("regular file required")
        return os.fdopen(fd, "r+b" if writable else "rb")
    if os.name != "nt":
        raise ValueError("secure file opening unsupported on this platform")
    # Verify the actual opened Windows handle, including resolved junctions.
    import ctypes
    from ctypes import wintypes
    import msvcrt
    handle = open(path, "r+b" if writable else "rb")
    try:
        fn = ctypes.WinDLL("kernel32", use_last_error=True).GetFinalPathNameByHandleW
        fn.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
        fn.restype = wintypes.DWORD
        buf = ctypes.create_unicode_buffer(32768)
        n = fn(msvcrt.get_osfhandle(handle.fileno()), buf, len(buf), 0)
        if not n or n >= len(buf):
            raise ValueError("cannot verify opened file")
        final = buf.value
        if final.startswith("\\\\?\\UNC\\"):
            final = "\\\\" + final[8:]
        elif final.startswith("\\\\?\\"):
            final = final[4:]
        if not _inside(os.path.normcase(final), os.path.normcase(str(root))):
            raise ValueError("opened file outside root")
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or (writable and info.st_nlink != 1):
            raise ValueError("regular unlinked file required")
        return handle
    except BaseException:
        handle.close()
        raise


def open_under(roots, path):
    """Open an absolute path for reading only if it lies below one allowed root (open_checked rules)."""
    for root in roots:
        try:
            relative = os.path.relpath(path, Path(root).resolve(strict=True))
        except ValueError:
            continue
        if relative != "." and not relative.startswith(".."):
            return open_checked(root, relative)
    raise ValueError("outside allowed roots")


def check_write(kind, allowed_kinds, expected_snapshot_id, current_snapshot_id,
                target_digest, current_digest):
    """Return (status, reason); status is ok, rejected, conflict or unknown."""
    if kind not in allowed_kinds:
        return "rejected", "kind not allowed"
    if not expected_snapshot_id or not target_digest:
        return "rejected", "expectedSnapshotId and targetDigest required"
    if current_snapshot_id is None or current_digest is None:
        return "unknown", "current state unavailable"
    if expected_snapshot_id != current_snapshot_id or target_digest != current_digest:
        return "conflict", "stale snapshot or digest"
    return "ok", ""


def digest_bytes(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def check_limits(size, compressed_size, depth, limits):
    """limits: dict maxSize, maxRatio, maxDepth. Missing entries yield unknown."""
    ratio = (size / compressed_size) if compressed_size else None
    result = {}
    for key, value in (("maxSize", size), ("maxRatio", ratio), ("maxDepth", depth)):
        limit = (limits or {}).get(key)
        if limit is None:
            result[key] = "unknown"
        else:
            result[key] = "unknown" if value is None else "exceeded" if value > limit else "ok"
    return result


def check_archive_member(dest, name):
    """Return the extraction target for an archive member inside dest, else ValueError."""
    return check_relative_path(dest, name)


_SQL_FORBIDDEN = re.compile(r"'|;|--|/\*")


def check_sql(sql, params):
    """Reject literals/stacked statements; placeholders must match params."""
    if _SQL_FORBIDDEN.search(sql):
        raise ValueError("literal or stacked SQL forbidden; use bind parameters")
    if sql.count("?") != len(params):
        raise ValueError("bind parameter count mismatch")


def check_external_args(argv, allowed):
    """allowed maps executable name to the exact set of permitted arguments."""
    if not argv or argv[0] not in allowed:
        raise ValueError("executable not allowed")
    for arg in argv[1:]:
        if arg not in allowed[argv[0]]:
            raise ValueError("argument not allowed")
    return list(argv)


POLICY_KEYS = frozenset({"id", "allowedProviderIds", "allowedArtifactIds", "allowedClassification",
                         "allowExternal", "expiresAt", "approvalRef"})
REDACTED = "[REDACTED]"
_PATTERNS = (
    re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?i)(x-sael-session\s*[:=]\s*)[^\s,;&\"']+"),
    re.compile(r"(?i)([?&](?:token|session|key|api_key|apikey)=)[^\s&\"']+"),
    re.compile(r"(?i)(\b(?:api[_-]?key|access[_-]?token|password|secret|session)\b[\"']?\s*[:=]\s*[\"']?)[^\s,;&\"'}]+"),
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
    if (not isinstance(provider_id, str) or not isinstance(classification, str)
            or not isinstance(artifact_ids, (list, tuple, set, frozenset))
            or any(not isinstance(a, str) or not a for a in artifact_ids)):
        return ["invalid-send-scope"]
    if now is not None and (not isinstance(now, datetime) or now.tzinfo is None):
        return ["current-time-unknown"]
    reasons = []
    if not policy.approval_ref:
        reasons.append("approval-missing")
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


def telemetry_enabled(settings=None):
    """Telemetry is OFF unless settings explicitly hold the boolean True."""
    return isinstance(settings, dict) and settings.get("telemetry") is True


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
    entries = list(entries)
    lines = [str(redact_value(entry, secrets)) for entry in entries]
    changed = sum(1 for a, b in zip(entries, lines) if str(a) != b)
    return {"lines": lines, "lineCount": len(lines), "redactedLineCount": changed,
            "written": False, "requiresConfirmation": True}
