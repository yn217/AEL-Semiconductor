"""Compare bounded source windows against a Git commit."""
from collections import OrderedDict
from bisect import bisect_right
from contextlib import contextmanager
from concurrent.futures import Future
from itertools import islice
from pathlib import Path
import re
import os
import shutil
import subprocess
import tempfile
from threading import BoundedSemaphore, Event, Lock, Timer

from source_index import cache_dir, Source, version

PAGE = 192
MAX_BLOB = 2 * 1024**3
DIFF_TIMEOUT = 15
_blobs = OrderedDict()
_alignments = OrderedDict()
_lock = Lock()
_alignment_lock = Lock()
_pending_alignments = {}
_leases = {}
_retired = {}
_pending_blobs = {}
_blob_workers = BoundedSemaphore(2)


def git(project, *args):
    try:
        result = subprocess.run(["git", "-C", str(project), *args], capture_output=True,
                                timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Git is unavailable or timed out") from exc
    if result.returncode:
        raise ValueError("Git revision or artifact is unavailable")
    return result.stdout


def resolve_commit(project, revision):
    if not isinstance(revision, str) or not re.fullmatch(r"[A-Za-z0-9_./~^@{}-]{1,128}", revision) or revision.startswith("-"):
        raise ValueError("Invalid Git revision")
    return git(project, "rev-parse", "--verify", "--end-of-options",
               revision + "^{commit}").decode("ascii").strip()


def _materialize_blob(project, oid):
    if git(project, "cat-file", "-t", oid).strip() != b"blob":
        raise ValueError("Git object is not a source file")
    size = int(git(project, "cat-file", "-s", oid))
    directory = cache_dir(Path(project))
    if size > MAX_BLOB or shutil.disk_usage(directory).free < size + 16 * 1024**2:
        raise ValueError("Git source exceeds the cache or free disk limit")
    temporary = tempfile.TemporaryDirectory(prefix="diff-", dir=directory)
    try:
        blob = Path(temporary.name) / "source"
        with blob.open("wb") as output:
            subprocess.run(["git", "-C", str(project), "cat-file", "blob", oid],
                           stdout=output, stderr=subprocess.DEVNULL, check=True, timeout=300)
        return temporary, Source(blob, version(blob.stat()))
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        temporary.cleanup()
        raise ValueError("Git source could not be indexed") from exc


def _acquire_blob(project, oid):
    key = (str(Path(project).resolve()), oid)
    with _lock:
        entry = _blobs.get(key)
        if entry:
            _blobs.move_to_end(key)
            source = entry[1]
            _leases[source.path] = _leases.get(source.path, 0) + 1
            return source
        pending = _pending_blobs.get(key)
        owner = pending is None
        if owner:
            pending = _pending_blobs[key] = [Future(), 0]
        pending[1] += 1
    if not owner:
        return pending[0].result()
    try:
        with _blob_workers:
            entry = _materialize_blob(project, oid)
    except BaseException as error:
        with _lock:
            _pending_blobs.pop(key)
            pending[0].set_exception(error)
        raise
    with _lock:
        source = entry[1]
        # Reserve every waiting reader's lease before the entry can be evicted.
        _leases[source.path] = pending[1]
        _blobs[key] = entry
        while len(_blobs) > 2:
            _, (old, old_src) = _blobs.popitem(last=False)
            if _leases.get(old_src.path):
                _retired[old_src.path] = old
            else:
                old.cleanup()
        _pending_blobs.pop(key)
        pending[0].set_result(source)
    return source


@contextmanager
def open_old_source(project, commit, path):
    """Keep an evicted Git blob alive until every reader has finished."""
    oid = git(project, "rev-parse", "--verify", "--end-of-options",
              commit + ":./" + path).decode("ascii").strip()
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", oid):
        raise ValueError("Invalid Git object")
    source = _acquire_blob(project, oid)
    try:
        yield oid, source
    finally:
        with _lock:
            count = _leases[source.path] - 1
            if count:
                _leases[source.path] = count
            else:
                del _leases[source.path]
                retired = _retired.pop(source.path, None)
                if retired:
                    retired.cleanup()


@contextmanager
def optional_old_source(project, commit, path):
    """Represent a file absent at the selected commit as an insertion."""
    entries = git(project, "ls-tree", "-z", commit, "--", ":(literal)" + path)
    if not entries:
        yield None, None
        return
    rows = entries.rstrip(b"\0").split(b"\0")
    if len(rows) != 1 or b"\t" not in rows[0]:
        raise ValueError("Git source path is ambiguous")
    metadata, name = rows[0].split(b"\t", 1)
    if name != os.fsencode(path) or metadata.split()[1:2] != [b"blob"]:
        raise ValueError("Git source path is not a file")
    with open_old_source(project, commit, path) as entry:
        yield entry


def physical_lines(source):
    """Git counts a final newline as a terminator, not an extra empty line."""
    with source.path.open("rb") as stream:
        source.check(stream)
        stream.seek(0, 2)
        size = stream.tell()
        if not size:
            return 0
        stream.seek(-1, 2)
        return source.lines - (stream.read(1) == b"\n")


def alignment(project, before, after):
    key = (str(before.path), before.hash, after.hash)
    def verify_sources():
        for source in (before, after):
            with source.path.open("rb") as stream:
                source.check(stream)
    with _alignment_lock:
        if key in _alignments:
            _alignments.move_to_end(key)
            cached = _alignments[key]
        else:
            cached = None
        if cached is None:
            pending = _pending_alignments.get(key)
            owner = pending is None
            if owner:
                pending = _pending_alignments[key] = Future()
    if cached is not None:
        verify_sources()
        return cached
    if not owner:
        result = pending.result()
        verify_sources()
        return result
    try:
        result = _compute_alignment(project, before, after)
        verify_sources()
    except BaseException as exc:
        with _alignment_lock:
            del _pending_alignments[key]
            pending.set_exception(exc)
        raise
    with _alignment_lock:
        _alignments[key] = result
        _alignments.move_to_end(key)
        while len(_alignments) > 4:
            _alignments.popitem(last=False)
        del _pending_alignments[key]
        pending.set_result(result)
    return result


def _compute_alignment(project, before, after):
    old_count, new_count = physical_lines(before), physical_lines(after)
    # Indexed hashes cover the complete raw bytes. Avoid starting Git and
    # streaming a potentially huge unchanged file through its diff engine.
    if before.hash == after.hash:
        with before.path.open("rb") as stream:
            before.check(stream)
        with after.path.open("rb") as stream:
            after.check(stream)
        if old_count != new_count:
            raise ValueError("Identical source hashes have inconsistent line counts")
        return ([(0, old_count, 1, old_count, 1, new_count, "equal")] if old_count else []), old_count
    command = ["git", "-C", str(project), "diff", "--no-index", "--no-ext-diff",
               "--no-textconv", "--no-color", "--text", "--unified=0",
               "--", str(before.path), str(after.path)]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    expired = Event()
    def stop_slow_diff():
        expired.set()
        try:
            process.kill()
        except OSError:
            pass
    # Reading stdout can itself block before Git emits its first hunk.
    watchdog = Timer(DIFF_TIMEOUT, stop_slow_diff)
    watchdog.daemon = True
    watchdog.start()
    hunks = []
    pattern = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
    try:
        while line := process.stdout.readline(1024 * 1024 + 1):
            match = pattern.match(line)
            # Git can emit a multi-megabyte source line. Consume its remainder
            # without retaining it or treating its contents as another hunk.
            if not line.endswith(b"\n") and len(line) > 1024 * 1024:
                while tail := process.stdout.readline(64 * 1024):
                    if tail.endswith(b"\n"):
                        break
            if match:
                a, ac, b, bc = match.groups()
                a, b = int(a), int(b)
                ac, bc = int(ac or b"1"), int(bc or b"1")
                # Zero-length ranges name the line preceding the insertion.
                hunks.append((a + (ac == 0), ac, b + (bc == 0), bc))
                if len(hunks) > 100_000:
                    raise ValueError("Git diff has too many changes")
        try:
            code = process.wait(timeout=DIFF_TIMEOUT)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Git diff timed out") from exc
        if expired.is_set():
            raise ValueError("Git diff timed out")
        if code not in (0, 1) or (code == 1 and not hunks):
            raise ValueError("Git diff failed")
    finally:
        watchdog.cancel()
        process.stdout.close()
        if process.poll() is None:
            process.kill()
        process.wait()
    with after.path.open("rb") as stream:
        after.check(stream)
    segments, old, new, row = [], 1, 1, 0
    def add(a, ac, b, bc, kind):
        nonlocal row
        length = max(ac, bc)
        if length:
            segments.append((row, length, a, ac, b, bc, kind))
            row += length
    for a, ac, b, bc in hunks:
        if a < old or b < new or a - old != b - new:
            raise ValueError("Git diff returned inconsistent ranges")
        add(old, a-old, new, b-new, "equal")
        add(a, ac, b, bc, "replace" if ac and bc else "delete" if ac else "insert")
        old, new = a+ac, b+bc
    add(old, old_count-old+1, new, new_count-new+1, "equal")
    return segments, row


def change_neighbors(segments, begin, end):
    """Find changed segment starts outside the displayed aligned row window."""
    previous = None
    index = bisect_right(segments, begin - 1, key=lambda segment: segment[0]) - 1
    while index >= 0:
        offset, *_, kind = segments[index]
        if kind != "equal":
            previous = offset + 1
            break
        index -= 1
    index = bisect_right(segments, end - 1, key=lambda segment: segment[0])
    following = None
    while index < len(segments):
        offset, *_, kind = segments[index]
        if kind != "equal":
            following = offset + 1
            break
        index += 1
    return previous, following


def current_source(model, project, artifact, record):
    """Only a genuinely absent file may be treated as a deletion."""
    source = model.sources.get(artifact)
    if source is not None:
        return source
    from sael.integration.security_confidentiality import check_relative_path
    path = check_relative_path(project, record["path"])
    try:
        path.stat()
    except FileNotFoundError:
        return None
    raise ValueError("Current source is unavailable for comparison")


def source_columns(model, project, artifact, revision, side, line, column=1):
    """Read a bounded Unicode window from either version of a registered file."""
    record = model.records.get(artifact)
    if not record or record.get("kind") != "Artifact":
        raise ValueError("Unknown artifact")
    if side not in ("old", "new") or type(line) is not int or type(column) is not int:
        raise ValueError("Invalid source column window")
    commit = resolve_commit(project, revision)
    if side == "new":
        source = current_source(model, project, artifact, record)
        if source is None:
            raise ValueError("Source does not exist in the current version")
        result = source.columns(line, column)
    else:
        with optional_old_source(project, commit, record["path"].replace("\\", "/")) as (_, before):
            if before is None:
                raise ValueError("Source does not exist at the selected commit")
            result = before.columns(line, column)
    return dict(result, commit=commit, side=side, line=line, column=column)


def compare(model, project, artifact, revision, first=1):
    if not 1 <= first <= 10**9:
        raise ValueError("Invalid source window")
    record = model.records.get(artifact)
    if not record or record.get("kind") != "Artifact":
        raise ValueError("Unknown artifact")
    commit = resolve_commit(project, revision)
    source = current_source(model, project, artifact, record)
    # Keep the blob alive without serializing unrelated diff computations.
    with optional_old_source(project, commit, record["path"].replace("\\", "/")) as (_, before):
        if source is not None:
            with source.path.open("rb") as stream:
                source.check(stream)
        if before is None and source is None:
            raise ValueError("Source does not exist in either version")
        if source is None:
            total = physical_lines(before)
            segments = [(0, total, 1, total, 1, 0, "delete")] if total else []
        elif before is None:
            total = physical_lines(source)
            segments = [(0, total, 1, 0, 1, total, "insert")] if total else []
        else:
            segments, total = alignment(project, before, source)
        rows = []
        begin, end = first - 1, min(total, first - 1 + PAGE)
        index = max(0, bisect_right(segments, begin, key=lambda segment: segment[0]) - 1)
        windows = []
        for offset, length, a, ac, b, bc, kind in islice(segments, index, None):
            if offset >= end:
                break
            lo, hi = max(0, begin-offset), min(length, end-offset)
            if lo >= hi:
                continue
            old_size, new_size = max(0, min(hi, ac)-lo), max(0, min(hi, bc)-lo)
            windows.append((hi-lo, a+lo, old_size, b+lo, new_size, kind))
        # Each side is a contiguous source interval even when the aligned
        # display contains insertions and deletions. Read each side once.
        def read_side(source, column):
            ranges = [(w[column], w[column+1]) for w in windows if w[column+1]]
            if not ranges:
                return {}, set()
            start = ranges[0][0]
            size = 0
            for line, count in ranges:
                if line != start + size:
                    raise ValueError("Git diff returned discontinuous source ranges")
                size += count
            page = source.preview(start, size)
            return dict(enumerate(page["rows"], start)), set(page["truncated"])
        old_lines, old_truncated = read_side(before, 1)
        new_lines, new_truncated = read_side(source, 3)
        byte_count = sum(len(line.encode("utf8")) for side in (old_lines, new_lines) for line in side.values())
        if byte_count > 2 * 1024**2:
            raise ValueError("Diff window exceeds 2 MiB")
        for length, a, old_size, b, new_size, kind in windows:
            for i in range(length):
                old = i < old_size
                new = i < new_size
                rows.append({"kind": kind, "oldLine": a+i if old else None,
                             "newLine": b+i if new else None,
                             "oldText": old_lines[a+i] if old else None,
                             "newText": new_lines[b+i] if new else None,
                             "oldTruncated": old and a+i in old_truncated,
                             "newTruncated": new and b+i in new_truncated})
    previous_change, next_change = change_neighbors(segments, begin, end)
    return {"commit": commit, "artifactId": artifact, "contentHash": source.hash if source else None,
            "oldExists": before is not None, "newExists": source is not None,
            "first": first, "next": first + PAGE if end < total else None,
            "previousChange": previous_change, "nextChange": next_change,
            "rows": rows}
