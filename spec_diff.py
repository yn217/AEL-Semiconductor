"""Compare explicitly identified Markdown requirement sections across Git versions."""
from collections import defaultdict
import hashlib
from comparison_cache import ComparisonCache

from project_init import headings
import source_diff

_cache = ComparisonCache()


def section_text(stream, first, last):
    """Hash normalized lines in chunks, retaining only a bounded preview."""
    digest, preview = hashlib.sha256(), bytearray()
    def emit(data):
        digest.update(data)
        if len(preview) < 8192:
            preview.extend(data[:8192-len(preview)])
    for _ in range(first, last + 1):
        carry = b""
        while True:
            chunk = stream.readline(64 * 1024)
            data = carry + chunk
            if chunk.endswith(b"\n") or not chunk:
                emit(data.removesuffix(b"\n").removesuffix(b"\r"))
                emit(b"\n")
                break
            carry = b"\r" if data.endswith(b"\r") else b""
            emit(data[:-1] if carry else data)
    return preview.decode("utf8", errors="ignore")[:2048].rstrip(), digest.hexdigest()


def sections(source):
    result = defaultdict(list)
    with source.path.open("rb") as stream:
        source.check(stream)
        cursor = 1
        for rid, title, first, last in headings(source.path):
            if first < cursor:
                raise ValueError("Overlapping specification sections")
            while cursor < first:
                chunk = stream.readline(64 * 1024)
                if not chunk:
                    raise ValueError("Specification ended before heading")
                if chunk.endswith(b"\n"):
                    cursor += 1
            preview, digest = section_text(stream, first, last)
            cursor = last + 1
            result[rid].append(dict(title=title, first=first, last=last, text=preview.rstrip(),
                                    textHash=digest))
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
    def compute():
        with source_diff.open_old_source(project, commit, record["path"].replace("\\", "/")) as (_, old):
            before, after = sections(old), sections(source)
        if not before and not after:
            raise ValueError("No explicit REQ-ID headings found")
        return compare_sections(before, after)
    changes = _cache.get_paged(key, compute)
    return dict(commit=commit, artifactId=artifact, contentHash=source.hash, total=len(changes),
                start=start, next=start + 100 if start + 100 < len(changes) else None,
                changes=changes[start:start + 100], scope="explicit REQ-ID heading paragraphs")
