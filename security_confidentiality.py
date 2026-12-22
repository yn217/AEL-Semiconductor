"""Security/confidentiality contracts of docs/97 sections 8.1 (trust boundary, review draft)
and 8.2 (API/file contract, v0.24 review draft).

Limits are configuration candidates; unset limits are reported as "unknown".
"""
from __future__ import annotations

from dataclasses import dataclass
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


def open_checked(root, name):
    """Open for reading, rejecting a file replaced between check and open."""
    path = check_relative_path(root, name)
    before = os.stat(path)
    handle = open(path, "rb")
    after = os.fstat(handle.fileno())
    if (after.st_dev, after.st_ino) != (before.st_dev, before.st_ino) or _is_link(os.lstat(path)):
        handle.close()
        raise ValueError("file replaced during check")
    return handle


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
            result[key] = "exceeded" if value is not None and value > limit else "ok"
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
    """allowed maps executable name to the set of permitted flags."""
    if not argv or argv[0] not in allowed:
        raise ValueError("executable not allowed")
    for arg in argv[1:]:
        if arg.startswith("-") and arg not in allowed[argv[0]]:
            raise ValueError("argument not allowed")
    return list(argv)