"""Compare explicitly identified Markdown requirement sections across Git versions."""
from collections import OrderedDict, defaultdict
import hashlib
from threading import Lock

from project_init import headings
import source_diff
from source_index import PAGE

_cache = OrderedDict()
_lock = Lock()


def sections(source):
    result = defaultdict(list)
    with source.path.open("rb") as stream:
        source.check(stream)
        for rid, title, first, last in headings(source.path):
            digest, preview, line = hashlib.sha256(), "", first
            while line <= last:
                size = min(PAGE, last - line + 1)
                while True:
                    try:
                        rows = source.read(line, size)
                        break
                    except ValueError:
                        if size == 1:
                            raise
                        size = max(1, size // 2)
                for row in rows:
                    digest.update(row.encode("utf8") + b"\n")
                    if len(preview) < 2048:
                        preview = (preview + row + "\n")[:2048]
                line += len(rows)
            result[rid].append(dict(title=title, first=first, last=last, text=preview.rstrip(),
                                    textHash=digest.hexdigest()))
        source.check(stream)
    return result


def compare_sections(before, after):
    changes = []
    common = {rid for rid in before.keys() & after.keys() if len(before[rid]) == len(after[rid]) == 1}
    old_order = sorted(common, key=lambda rid: before[rid][0]["first"])
    new_order = sorted(common, key=lambda rid: after[rid][0]["first"])
    old_rank = {rid: i for i, rid in enumerate(old_order)}
    new_rank = {rid: i for i, rid in enumerate(new_order)}
    for rid in sorted(before.keys() | after.keys()):
        old, new = before.get(rid, []), after.get(rid, [])
        if len(old) > 1 or len(new) > 1:
            changes.append(dict(id=rid, kind="ambiguous", old=old[:8], new=new[:8],
                                oldCount=len(old), newCount=len(new)))
            continue
        a, b = old[0] if old else None, new[0] if new else None
        if not a or not b:
            kind = "add" if b else "remove"
        else:
            moved = old_rank[rid] != new_rank[rid]
            shifted = a["first"] != b["first"]
            edited = (a["title"], a["textHash"]) != (b["title"], b["textHash"])
            if not moved and not shifted and not edited:
                continue
            kind = ("move_and_edit" if moved and edited else "move" if moved else "edit" if edited
                    else "position_changed")
        changes.append(dict(id=rid, kind=kind, old=old, new=new))
    return changes


def compare(model, project, artifact, revision, start=0):
    if not 0 <= start <= 100_000:
        raise ValueError("Invalid specification diff page")
    record = model.records.get(artifact, {})
    if record.get("artifactKind") != "spec" or artifact not in model.sources:
        raise ValueError("Unknown specification artifact")
    source = model.sources[artifact]
    commit = source_diff.resolve_commit(project, revision)
    key = str(project), record["path"], commit, source.hash
    with _lock:
        if key not in _cache:
            with source_diff.open_old_source(project, commit, record["path"].replace("\\", "/")) as (_, old):
                before, after = sections(old), sections(source)
            if not before and not after:
                raise ValueError("No explicit REQ-ID headings found")
            _cache[key] = compare_sections(before, after)
            while len(_cache) > 2:
                _cache.popitem(last=False)
        _cache.move_to_end(key)
        changes = _cache[key]
    return dict(commit=commit, artifactId=artifact, contentHash=source.hash, total=len(changes),
                start=start, next=start + 100 if start + 100 < len(changes) else None,
                changes=changes[start:start + 100], scope="explicit REQ-ID heading paragraphs")
