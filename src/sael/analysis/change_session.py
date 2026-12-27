"""Bind a declared change scope to a snapshot, policy and expiry."""
from datetime import datetime, timezone
from hashlib import sha256
import json

from .change_scope import build_manifest, file_version, verify_inputs

FIELDS = ("id", "baseCommit", "snapshotId", "profileId", "actorRef", "policyVersion", "expiresAt")


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()


def _expiry(value):
    try:
        date = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if date.tzinfo is None:
            raise ValueError("timezone required")
        return date
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("valid timezone-aware expiry required") from exc


def prepare_session(root, descriptor, targets, evidence=(), non_targets=(), *, now=None):
    """Hash only explicitly named inputs. No directory expansion or implicit context."""
    if not isinstance(descriptor, dict) or any(not isinstance(descriptor.get(k), str) or
            not descriptor[k].strip() for k in FIELDS):
        raise ValueError("complete session descriptor required")
    if _expiry(descriptor["expiresAt"]) <= (now or datetime.now(timezone.utc)):
        raise ValueError("session expired")
    manifest = build_manifest(descriptor["baseCommit"],
        [dict(path=p, version=file_version(root, p)) for p in targets],
        required_evidence=[dict(path=p, version=file_version(root, p)) for p in evidence],
        non_targets=non_targets)
    body = dict(schema="change-session/1", descriptor={k: descriptor[k] for k in FIELDS}, manifest=manifest)
    return dict(body, sessionDigest=_digest(body), status=manifest["status"])


def verify_session(session, root, current, *, now=None):
    if not isinstance(session, dict) or not isinstance(current, dict):
        return dict(status="invalid", reason="session or current scope missing")
    body = {k: session.get(k) for k in ("schema", "descriptor", "manifest")}
    if body["schema"] != "change-session/1" or _digest(body) != session.get("sessionDigest"):
        return dict(status="invalid", reason="session digest differs")
    descriptor = body["descriptor"]
    if not isinstance(descriptor, dict) or any(not descriptor.get(k) for k in FIELDS):
        return dict(status="invalid", reason="descriptor incomplete")
    if any(current.get(k) != descriptor[k] for k in ("baseCommit", "snapshotId", "profileId", "policyVersion")):
        return dict(status="stale", reason="base, snapshot, profile or policy changed")
    try:
        if _expiry(descriptor["expiresAt"]) <= (now or datetime.now(timezone.utc)):
            return dict(status="stale", reason="session expired")
    except ValueError:
        return dict(status="invalid", reason="invalid expiry")
    return verify_inputs(body["manifest"], root, current["baseCommit"])
