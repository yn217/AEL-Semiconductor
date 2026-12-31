"""Bind a declared change scope to a snapshot, policy and expiry."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import os
import re
import subprocess

from .change_scope import build_manifest, file_version, verify_inputs

FIELDS = ("id", "baseCommit", "snapshotId", "profileId", "actorRef", "policyVersion", "expiresAt")


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()


def _worktree_identity(root, commit):
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", commit):
        raise ValueError("full commit identity required")
    root = Path(root).resolve()
    def git(*args):
        try:
            return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                                  text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("worktree or commit unavailable") from exc
    if Path(git("rev-parse", "--show-toplevel")).resolve() != root:
        raise ValueError("root must be the worktree top level")
    if git("rev-parse", "--verify", commit + "^{commit}").lower() != commit.lower():
        raise ValueError("commit does not resolve exactly")
    if git("rev-parse", "--verify", "HEAD").lower() != commit.lower():
        raise ValueError("worktree HEAD differs from base commit")
    return _digest(os.path.normcase(str(root)))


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
    worktree = _worktree_identity(root, descriptor["baseCommit"])
    if any(not isinstance(e, dict) or not all(isinstance(e.get(k), str) and e[k].strip()
               for k in ("path", "reason", "sourceRef")) for e in evidence):
        raise ValueError("evidence path, reason and source reference required")
    manifest = build_manifest(descriptor["baseCommit"],
        [dict(path=p, version=file_version(root, p)) for p in targets],
        required_evidence=[dict(path=e["path"], version=file_version(root, e["path"]),
                                reason=e["reason"], sourceRef=e["sourceRef"]) for e in evidence],
        non_targets=non_targets)
    body = dict(schema="change-session/2", descriptor={k: descriptor[k] for k in FIELDS}, manifest=manifest,
                worktreeIdentity=worktree)
    return dict(body, sessionDigest=_digest(body), status=manifest["status"])


def verify_session(session, root, current, *, now=None):
    if not isinstance(session, dict) or not isinstance(current, dict):
        return dict(status="invalid", reason="session or current scope missing")
    body = {k: session.get(k) for k in ("schema", "descriptor", "manifest", "worktreeIdentity")}
    if body["schema"] != "change-session/2" or _digest(body) != session.get("sessionDigest"):
        return dict(status="invalid", reason="session digest differs")
    descriptor = body["descriptor"]
    if not isinstance(descriptor, dict) or any(not descriptor.get(k) for k in FIELDS):
        return dict(status="invalid", reason="descriptor incomplete")
    if any(current.get(k) != descriptor[k] for k in ("baseCommit", "snapshotId", "profileId", "policyVersion", "actorRef")):
        return dict(status="stale", reason="base, snapshot, profile, policy or actor changed")
    try:
        if _worktree_identity(root, descriptor["baseCommit"]) != body["worktreeIdentity"]:
            return dict(status="stale", reason="worktree changed")
        if _expiry(descriptor["expiresAt"]) <= (now or datetime.now(timezone.utc)):
            return dict(status="stale", reason="session expired")
    except ValueError:
        return dict(status="invalid", reason="invalid expiry or worktree identity")
    return verify_inputs(body["manifest"], root, current["baseCommit"])
