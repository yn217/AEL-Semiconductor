"""Compare a registered trace with an explicitly selected Git file."""
import json
from functools import lru_cache
from pathlib import Path, PurePosixPath
import re
import subprocess
from threading import Lock, Timer

import model_loader as loader
import pattern_diff
import source_diff

_tree_lock = Lock()


@lru_cache(maxsize=2)
def _trace_paths(project, commit, directory):
    """Index conventional trace filenames in an immutable Git tree."""
    command = ["git", "-C", project, "--literal-pathspecs", "ls-tree", "-r",
               "--name-only", "-z", commit, "--", directory + "/traces"]
    paths = {}
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        timer = Timer(15, process.kill)
        timer.start()
        try:
            carry, size, count = b"", 0, 0
            while chunk := process.stdout.read(64 * 1024):
                size += len(chunk)
                if size > 32 * 1024 * 1024:
                    raise ValueError("Trace tree exceeds lookup limit; specify the old path")
                parts = (carry + chunk).split(b"\0")
                carry = parts.pop()
                for raw in parts:
                    count += 1
                    if count > 200_000:
                        raise ValueError("Trace tree exceeds lookup limit; specify the old path")
                    path = raw.decode("utf8", errors="strict")
                    name = PurePosixPath(path)
                    if name.suffix == ".json":
                        paths.setdefault(name.stem, []).append(path)
            if process.wait() or carry:
                raise ValueError("Git trace tree could not be read")
        finally:
            timer.cancel()
            if process.poll() is None:
                process.kill()
    return paths


def historical_path(model, project, commit, trace_id):
    sidecar = getattr(model, "config", {}).get("roots", {}).get("sidecar", ".sael")
    # Serialize cache fills so concurrent review requests share one tree scan.
    with _tree_lock:
        candidates = _trace_paths(str(Path(project).resolve()), commit, sidecar).get(trace_id, [])
    if len(candidates) > 1:
        raise ValueError("Ambiguous old trace path; specify the old path")
    return candidates[0] if candidates else None


def _trace_input_path(model, trace_id):
    # Published model inputs are immutable. Index bundle members as well as
    # individual records, so repeated review navigation does not scan all files.
    cached = getattr(model, "_trace_input_paths", None)
    if cached is None or cached[0] is not model.inputs:
        paths = {}
        for path, (_, record) in model.inputs.items():
            members = record.get("records", ()) if "kind" not in record else (record,)
            for member in members:
                if isinstance(member, dict) and member.get("kind") == "Trace":
                    rid = member["id"]
                    if rid in paths:
                        raise ValueError("Ambiguous trace source")
                    paths[rid] = path
        cached = model._trace_input_paths = (model.inputs, paths)
    return cached[1].get(trace_id)


def compare(model, project, trace_id, revision, start=0, size=100, old_path=None):
    if not 0 <= start <= 10_000 or not 1 <= size <= 100:
        raise ValueError("Invalid trace diff page")
    current = model.records.get(trace_id, {})
    path = _trace_input_path(model, trace_id) if current else None
    if current and current.get("kind") != "Trace":
        raise ValueError("Unknown trace")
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
    commit = source_diff.resolve_commit(project, revision)
    if old_path is None:
        relative = path.relative_to(model.root).as_posix() if current else None
        entries = (source_diff.git(project, "--literal-pathspecs", "ls-tree", "-z", commit, "--", relative)
                   if relative else b"")
        if not entries:
            found = historical_path(model, project, commit, trace_id)
            if found:
                relative = found
                discovered = True
            else:
                discovered = False
        else:
            discovered = False
    else:
        discovered = False
    # The current path may be new. A successful tree lookup distinguishes
    # absence from a Git error without treating arbitrary failures as additions.
    entries = (source_diff.git(project, "--literal-pathspecs", "ls-tree", "-z", commit, "--", relative)
               if relative else b"")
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
            if isinstance(old, dict) and "kind" not in old and "records" in old:
                members = old["records"]
                if not isinstance(members, list) or len(members) > 10000:
                    raise ValueError("Invalid trace bundle")
                matches = [m for m in members if isinstance(m, dict) and m.get("id") == trace_id]
                if len(matches) != 1:
                    raise ValueError("Git trace identity is missing or ambiguous")
                old = matches[0]
            loader.validate(old)
        except (ValueError, TypeError, UnicodeError) as exc:
            raise ValueError("Git trace is invalid") from exc
        if old.get("kind") != "Trace" or old.get("id") != trace_id:
            raise ValueError("Git trace identity differs")
        changes = (pattern_diff.changes(old, current) if current else
                   [dict(path="", kind="remove", old=old, new=None)])
    return dict(traceId=trace_id, commit=commit, snapshotId=model.snapshot_id,
                total=len(changes), start=start, next=start + size if start + size < len(changes) else None,
                changes=changes[start:start + size],
                comparedPath=relative, currentPath=path.relative_to(model.root).as_posix() if current else None,
                currentPresent=bool(current),
                scope="explicit_path" if old_path else "discovered_path" if discovered else "same_path")
