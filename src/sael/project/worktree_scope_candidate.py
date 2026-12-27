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


def plan_worktree_scope(root, *, project_id, snapshot_id, profile_id,
                        requirements, index, output):
    """Bind inputs and output to a verified checkout and immutable revision."""
    if not all(isinstance(x, str) and x.strip() for x in (project_id, snapshot_id, profile_id)):
        raise ValueError("project, snapshot and profile required")
    root = Path(root).resolve()
    identity = identify(root)
    if not identity or identity["kind"] not in ("main", "linked") or not identity["headCommit"]:
        raise ValueError("verified worktree and commit required")
    paths = {name: _inside(root, value) for name, value in (
        ("requirements", requirements), ("index", index), ("output", output))}
    if len(set(os.path.normcase(p) for p in paths.values())) != 3:
        raise ValueError("requirements, index and output must be distinct")
    checkout_key = cache_key(root)
    cache_material = [project_id, snapshot_id, profile_id, checkout_key, identity["headCommit"]]
    cache_namespace = hashlib.sha256(json.dumps(cache_material, separators=(",", ":")).encode()).hexdigest()
    return {"projectId": project_id, "snapshotId": snapshot_id, "profileId": profile_id,
            "root": str(root), "commonDir": identity["commonDir"], "gitDir": identity["gitDir"],
            "headCommit": identity["headCommit"], "checkoutKey": checkout_key,
            "cacheNamespace": cache_namespace,
            "paths": paths}


def validate_worktree_scope(plan, root):
    """Reject another checkout or revision before consuming a saved plan."""
    root = Path(root).resolve()
    identity = identify(root)
    if not identity or identity["kind"] not in ("main", "linked") or not identity["headCommit"]:
        return False
    if (str(root), identity["commonDir"], identity["gitDir"], identity["headCommit"], cache_key(root)) != (
            plan["root"], plan["commonDir"], plan["gitDir"], plan["headCommit"], plan["checkoutKey"]):
        return False
    # Re-resolve paths to detect a changed symlink or junction since planning.
    for path in plan["paths"].values():
        try:
            if not Path(path).resolve().is_relative_to(root):
                return False
        except (OSError, RuntimeError, ValueError):
            return False
    return True
