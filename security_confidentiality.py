"""Trust boundary contract of docs/97 section 8.1 (review draft, not a final schema)."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
import uuid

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
