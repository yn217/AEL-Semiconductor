"""Compare a registered verification pattern with its Git version."""
import json
import re

import model_loader as loader
import source_diff


def changes(before, after):
    result = []
    def emit(path, kind, old=None, new=None):
        if len(result) >= 10_000:
            raise ValueError("Pattern diff exceeds 10000 changes")
        result.append(dict(path=path, kind=kind, old=old, new=new))

    def walk(path, old, new):
        if old == new:
            return
        if isinstance(old, dict) and isinstance(new, dict):
            for key in sorted(old.keys() | new.keys()):
                sub = path + "/" + key
                if key not in old: emit(sub, "add", new=new[key])
                elif key not in new: emit(sub, "remove", old=old[key])
                else: walk(sub, old[key], new[key])
        elif (isinstance(old, list) and isinstance(new, list)
              and all(isinstance(x, dict) and isinstance(x.get("id"), str) for x in old + new)
              and len({x["id"] for x in old}) == len(old) and len({x["id"] for x in new}) == len(new)):
            left, right = {x["id"]: x for x in old}, {x["id"]: x for x in new}
            shared = left.keys() & right.keys()
            if [x["id"] for x in old if x["id"] in shared] != [x["id"] for x in new if x["id"] in shared]:
                emit(path + "/@order", "replace", list(left), list(right))
            for key in sorted(left.keys() | right.keys()):
                sub = path + "/" + key
                if key not in left: emit(sub, "add", new=right[key])
                elif key not in right: emit(sub, "remove", old=left[key])
                else: walk(sub, left[key], right[key])
        else:
            emit(path, "replace", old, new)
    walk("", before, after)
    return result


def compare(model, project, pattern_id, revision, start=0, size=100):
    if not 0 <= start <= 10_000 or not 1 <= size <= 100:
        raise ValueError("Invalid pattern diff page")
    current = model.records.get(pattern_id, {})
    path = next((path for path, (_, record) in model.inputs.items()
                 if record.get("id") == pattern_id), None)
    if current.get("kind") != "VerificationPattern" or not path:
        raise ValueError("Unknown verification pattern")
    relative = path.relative_to(model.root).as_posix()
    commit = source_diff.resolve_commit(project, revision)
    oid = source_diff.git(project, "rev-parse", "--verify", "--end-of-options",
                          commit + ":./" + relative).decode("ascii").strip()
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", oid):
        raise ValueError("Invalid Git object")
    if source_diff.git(project, "cat-file", "-t", oid).strip() != b"blob":
        raise ValueError("Git object is not a file")
    if int(source_diff.git(project, "cat-file", "-s", oid)) > loader.SIDECAR_LIMIT:
        raise ValueError("Pattern exceeds sidecar size limit")
    try:
        old = json.loads(source_diff.git(project, "cat-file", "blob", oid), object_pairs_hook=loader.unique)
        loader.validate(old)
    except (ValueError, TypeError, UnicodeError) as exc:
        raise ValueError("Git pattern is invalid") from exc
    if old.get("kind") != "VerificationPattern" or old.get("id") != pattern_id:
        raise ValueError("Git pattern identity differs")
    diff = changes(old, current)
    return dict(patternId=pattern_id, commit=commit, snapshotId=model.snapshot_id, total=len(diff),
                start=start, next=start + size if start + size < len(diff) else None,
                changes=diff[start:start + size])
