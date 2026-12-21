"""Compare a registered trace with an explicitly selected Git file."""
import json
from pathlib import PurePosixPath
import re

import model_loader as loader
import pattern_diff
import source_diff


def compare(model, project, trace_id, revision, start=0, size=100, old_path=None):
    if not 0 <= start <= 10_000 or not 1 <= size <= 100:
        raise ValueError("Invalid trace diff page")
    current = model.records.get(trace_id, {})
    path = next((path for path, (_, record) in model.inputs.items()
                 if record.get("id") == trace_id), None)
    if current and current.get("kind") != "Trace":
        raise ValueError("Unknown trace")
    if not current and not old_path:
        raise ValueError("An old path is required for a removed trace")
    if current and path is None:
        raise ValueError("Trace source is unavailable")
    if old_path is not None:
        if (not isinstance(old_path, str) or not old_path or len(old_path) > 1024
                or "\\" in old_path or ":" in old_path or "\0" in old_path
                or any(part in ("", ".", "..") for part in old_path.split("/"))):
            raise ValueError("Invalid old trace path")
        sidecar = getattr(model, "config", {}).get("roots", {}).get("sidecar", ".sael")
        if not PurePosixPath(old_path).is_relative_to(PurePosixPath(sidecar)):
            raise ValueError("Old trace must be inside the sidecar")
        relative = old_path
    else:
        relative = path.relative_to(model.root).as_posix()
    commit = source_diff.resolve_commit(project, revision)
    # The current path may be new. A successful tree lookup distinguishes
    # absence from a Git error without treating arbitrary failures as additions.
    entries = source_diff.git(project, "--literal-pathspecs", "ls-tree", "-z", commit, "--", relative)
    if not entries:
        if old_path is not None or not current:
            raise ValueError("Old trace path is unavailable")
        changes = [dict(path="", kind="add", old=None, new=current)]
    else:
        match = re.match(rb"100(?:644|755) blob ([0-9a-f]{40}|[0-9a-f]{64})\t", entries)
        if not match or entries.count(b"\0") != 1:
            raise ValueError("Git trace is not a regular file")
        oid = match.group(1).decode("ascii")
        if int(source_diff.git(project, "cat-file", "-s", oid)) > loader.SIDECAR_LIMIT:
            raise ValueError("Trace exceeds sidecar size limit")
        try:
            old = json.loads(source_diff.git(project, "cat-file", "blob", oid), object_pairs_hook=loader.unique)
            loader.validate(old)
        except (ValueError, TypeError, UnicodeError) as exc:
            raise ValueError("Git trace is invalid") from exc
        if old.get("kind") != "Trace" or old.get("id") != trace_id:
            raise ValueError("Git trace identity differs")
        changes = (pattern_diff.changes(old, current) if current else
                   [dict(path="", kind="remove", old=old, new=None)])
    return dict(traceId=trace_id, commit=commit, snapshotId=model.snapshot_id,
                total=len(changes), start=start, next=start + size if start + size < len(changes) else None,
                changes=changes[start:start + size], scope="explicit_path" if old_path else "same_path")
