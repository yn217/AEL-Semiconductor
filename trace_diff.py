"""Compare a registered trace with the file at the same Git path."""
import json
import re

import model_loader as loader
import pattern_diff
import source_diff


def compare(model, project, trace_id, revision, start=0, size=100):
    if not 0 <= start <= 10_000 or not 1 <= size <= 100:
        raise ValueError("Invalid trace diff page")
    current = model.records.get(trace_id, {})
    path = next((path for path, (_, record) in model.inputs.items()
                 if record.get("id") == trace_id), None)
    if current.get("kind") != "Trace" or path is None:
        raise ValueError("Unknown trace")
    relative = path.relative_to(model.root).as_posix()
    commit = source_diff.resolve_commit(project, revision)
    # The current path may be new. A successful tree lookup distinguishes
    # absence from a Git error without treating arbitrary failures as additions.
    entries = source_diff.git(project, "--literal-pathspecs", "ls-tree", "-z", commit, "--", relative)
    if not entries:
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
        changes = pattern_diff.changes(old, current)
    return dict(traceId=trace_id, commit=commit, snapshotId=model.snapshot_id,
                total=len(changes), start=start, next=start + size if start + size < len(changes) else None,
                changes=changes[start:start + size], scope="same_path")
