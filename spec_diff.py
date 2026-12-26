"""Compare explicitly identified Markdown requirement sections across Git versions."""
from collections import defaultdict
import hashlib
from itertools import groupby
import sqlite3
from comparison_cache import ComparisonCache, PagedResults, check_cancel

from project_init import headings
import source_diff

_cache = ComparisonCache()
DISK_INDEX_THRESHOLD = 4 * 1024 * 1024


def section_text(stream, first, last, cancel=None):
    """Hash normalized lines in chunks, retaining only a bounded preview."""
    digest, preview = hashlib.sha256(), bytearray()
    def emit(data):
        digest.update(data)
        if len(preview) < 8192:
            preview.extend(data[:8192-len(preview)])
    for _ in range(first, last + 1):
        check_cancel(cancel)
        carry = b""
        while True:
            check_cancel(cancel)
            chunk = stream.readline(64 * 1024)
            data = carry + chunk
            if chunk.endswith(b"\n") or not chunk:
                emit(data.removesuffix(b"\n").removesuffix(b"\r"))
                emit(b"\n")
                break
            carry = b"\r" if data.endswith(b"\r") else b""
            emit(data[:-1] if carry else data)
    return preview.decode("utf8", errors="ignore")[:2048].rstrip(), digest.hexdigest()


def iter_sections(source, cancel=None):
    with source.path.open("rb") as stream:
        source.check(stream)
        cursor = 1
        for rid, title, first, last in headings(source.path, cancel):
            check_cancel(cancel)
            if first < cursor:
                raise ValueError("Overlapping specification sections")
            while cursor < first:
                chunk = stream.readline(64 * 1024)
                if not chunk:
                    raise ValueError("Specification ended before heading")
                if chunk.endswith(b"\n"):
                    cursor += 1
            preview, digest = section_text(stream, first, last, cancel)
            cursor = last + 1
            yield rid, dict(title=title, first=first, last=last, text=preview.rstrip(),
                            textHash=digest)
        source.check(stream)


def sections(source, cancel=None):
    result = defaultdict(list)
    for rid, section in iter_sections(source, cancel):
        result[rid].append(section)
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


def compare_disk_sections(before, after, cancel=None):
    """Index large specifications on disk and emit changes in requirement order."""
    db = sqlite3.connect("")
    try:
        if cancel is not None:
            db.set_progress_handler(lambda: int(cancel.is_set()), 10000)
        db.execute("PRAGMA temp_store=FILE")
        db.execute("""CREATE TABLE sections (
            side INTEGER, id TEXT, first INTEGER, last INTEGER, title TEXT, hash TEXT, preview TEXT
        )""")
        for side, source in enumerate((before, after)):
            db.executemany("INSERT INTO sections VALUES (?, ?, ?, ?, ?, ?, ?)",
                ((side, rid, row["first"], row["last"], row["title"], row["textHash"], row["text"])
                 for rid, row in iter_sections(source, cancel)))
        db.execute("CREATE INDEX section_ids ON sections(id, side, first)")
        if not db.execute("SELECT 1 FROM sections LIMIT 1").fetchone():
            raise ValueError("No explicit REQ-ID headings found")
        # Match the in-memory comparison's relative order for IDs unique on both sides.
        rows = db.execute("""
            WITH stats AS (
                SELECT id, SUM(side=0) AS n0, SUM(side=1) AS n1,
                    MAX(CASE WHEN side=0 THEN first END) AS f0,
                    MAX(CASE WHEN side=1 THEN first END) AS f1,
                    MAX(CASE WHEN side=0 THEN title END) AS t0,
                    MAX(CASE WHEN side=1 THEN title END) AS t1,
                    MAX(CASE WHEN side=0 THEN hash END) AS h0,
                    MAX(CASE WHEN side=1 THEN hash END) AS h1
                FROM sections GROUP BY id
            ), ranks AS (
                SELECT s.id, s.side,
                    ROW_NUMBER() OVER (PARTITION BY s.side ORDER BY s.first, s.id)-1 AS rank
                FROM sections s JOIN stats c ON c.id=s.id WHERE c.n0=1 AND c.n1=1
            ), candidates AS (
                SELECT c.id FROM stats c
                LEFT JOIN ranks a ON a.id=c.id AND a.side=0
                LEFT JOIN ranks b ON b.id=c.id AND b.side=1
                WHERE c.n0!=1 OR c.n1!=1 OR c.f0!=c.f1 OR c.t0!=c.t1
                    OR c.h0!=c.h1 OR a.rank!=b.rank
            )
            SELECT s.id, s.side, s.first, s.last, s.title, s.hash, s.preview, r.rank FROM sections s
            JOIN candidates c ON c.id=s.id
            LEFT JOIN ranks r ON r.id=s.id AND r.side=s.side
            ORDER BY s.id, s.side, s.first
        """)
        count = 0
        for rid, group in groupby(rows, key=lambda row: row[0]):
            check_cancel(cancel)
            sides, counts, ranks = [[], []], [0, 0], [None, None]
            for _, side, first, last, title, digest, preview, rank in group:
                counts[side] += 1
                ranks[side] = rank
                if counts[side] <= 8:
                    sides[side].append(dict(title=title, first=first, last=last,
                                            text=preview, textHash=digest))
            old, new = sides
            if max(counts) > 1:
                change = dict(id=rid, kind="ambiguous", old=old, new=new,
                              oldCount=counts[0], newCount=counts[1])
            else:
                a, b = old[0] if old else None, new[0] if new else None
                if not a or not b:
                    kind = "add" if b else "remove"
                else:
                    moved = ranks[0] != ranks[1]
                    shifted = a["first"] != b["first"]
                    edited = (a["title"], a["textHash"]) != (b["title"], b["textHash"])
                    if not moved and not shifted and not edited:
                        continue
                    kind = ("move_and_edit" if moved and edited else "move" if moved else
                            "edit" if edited else "position_changed")
                change = dict(id=rid, kind=kind, old=old, new=new)
            count += 1
            if count > 100_000:
                raise ValueError("Specification diff exceeds 100000 changes")
            yield change
    except sqlite3.OperationalError:
        check_cancel(cancel)
        raise
    finally:
        db.close()


def compare(model, project, artifact, revision, start=0, *, cancel=None):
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
            if max(old.stamp[2], source.stamp[2]) > DISK_INDEX_THRESHOLD:
                return PagedResults(compare_disk_sections(old, source, cancel), 256 * 1024 * 1024,
                                    cancel=cancel)
            before, after = sections(old, cancel), sections(source, cancel)
        if not before and not after:
            raise ValueError("No explicit REQ-ID headings found")
        return compare_sections(before, after)
    changes = _cache.get_paged(key, compute, cancel=cancel)
    return dict(commit=commit, artifactId=artifact, contentHash=source.hash, total=len(changes),
                start=start, next=start + 100 if start + 100 < len(changes) else None,
                changes=changes[start:start + 100], scope="explicit REQ-ID heading paragraphs")
