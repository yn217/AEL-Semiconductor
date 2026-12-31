"""EXT-149 local worktree routing candidate. Plans paths without writing them.

This is a preflight check, not an OS isolation boundary. The caller must
revalidate at use time and enforce permissions separately.
"""
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath

from sael.project.worktree_identity import identify, cache_key


def _inside(root, value):
    if not isinstance(value, str) or not value:
        raise ValueError("relative path required")
    path = Path(value)
    win = PureWindowsPath(value)
    if (path.is_absolute() or win.is_absolute() or win.drive or
            ".." in path.parts or ".." in win.parts):
        raise ValueError("absolute or traversing path")
    resolved = (root / path).resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        raise ValueError("path escapes worktree") from None
    return str(resolved)


def _input_digest(path):
    path = Path(path)
    if not path.exists():
        return None
    if not path.is_file():
        raise ValueError("requirements must be a file")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def plan_worktree_scope(root, *, project_id, snapshot_id, profile_id,
                        requirements, index, output):
    """Bind inputs and output to a verified checkout and immutable revision."""
    if not all(isinstance(x, str) and x.strip() for x in (project_id, snapshot_id, profile_id)):
        raise ValueError("project, snapshot and profile required")
    root = Path(root).resolve()
    identity = identify(root)
    if not identity or identity["kind"] not in ("main", "linked") or not identity["headCommit"]:
        raise ValueError("verified worktree and commit required")
    relative_paths = dict(requirements=requirements, index=index, output=output)
    paths = {name: _inside(root, value) for name, value in relative_paths.items()}
    if len(set(os.path.normcase(p) for p in paths.values())) != 3:
        raise ValueError("requirements, index and output must be distinct")
    checkout_key = cache_key(root)
    input_digest = _input_digest(paths["requirements"])
    cache_material = [project_id, snapshot_id, profile_id, checkout_key, identity["headCommit"], input_digest]
    cache_namespace = hashlib.sha256(json.dumps(cache_material, separators=(",", ":")).encode()).hexdigest()
    return {"projectId": project_id, "snapshotId": snapshot_id, "profileId": profile_id,
            "root": str(root), "commonDir": identity["commonDir"], "gitDir": identity["gitDir"],
            "headCommit": identity["headCommit"], "checkoutKey": checkout_key,
            "cacheNamespace": cache_namespace,
            "paths": paths, "relativePaths": relative_paths, "requirementsDigest": input_digest}


def validate_worktree_scope(plan, root, *, project_id=None, snapshot_id=None, profile_id=None):
    """Reject another checkout or revision before consuming a saved plan."""
    try:
        if not isinstance(plan, dict) or set(plan["relativePaths"]) != {"requirements", "index", "output"}:
            return False
        for supplied, field in ((project_id, "projectId"), (snapshot_id, "snapshotId"), (profile_id, "profileId")):
            if supplied is not None and supplied != plan[field]:
                return False
        rebuilt = plan_worktree_scope(root, project_id=plan["projectId"], snapshot_id=plan["snapshotId"],
                                      profile_id=plan["profileId"], **plan["relativePaths"])
        return rebuilt == plan
    except (KeyError, TypeError, OSError, RuntimeError, ValueError):
        return False
