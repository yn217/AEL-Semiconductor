"""Bounded context planning and provider routing policy."""
from dataclasses import dataclass, replace, InitVar
from copy import copy
from datetime import datetime, timezone
from functools import cached_property, lru_cache
from hashlib import sha256
import json
import re
from collections import OrderedDict
from collections.abc import Set, Sequence
from array import array
from operator import index as integer_index
from types import MappingProxyType
from itertools import chain, islice
from contextlib import ExitStack
from bisect import bisect_left, bisect_right
from operator import attrgetter
from concurrent.futures import Future, ThreadPoolExecutor, wait, FIRST_COMPLETED, TimeoutError as FutureTimeout
from threading import Event, Lock
from weakref import ref
from typing import Callable, Iterable, Protocol
import uuid
import source_index
from ai_policy_gate import NO_GATE, PolicyNotReady, require_ai_policy

TASK_KINDS = frozenset({
    "extract_requirement", "propose_rtl_links", "propose_pattern",
    "propose_checkpoint_links", "review_conflict", "review_change_impact", "propose_na",
})
SENSITIVITIES = frozenset({"public", "internal", "confidential", "restricted"})
ID = re.compile(r"^[A-Z][A-Z0-9_-]*$")
PROFILE_ID = re.compile(r"^[A-Za-z0-9_.-]+$")
HEX = re.compile(r"^[a-f0-9]{64}$")


@lru_cache(maxsize=4096)
def _cached_artifact_id(value):
    """Reuse validation for the artifact shared by many context slices."""
    return bool(ID.fullmatch(value))


def _valid_artifact_id(value):
    # Do not retain unbounded strings from malformed checkpoint input.
    return _cached_artifact_id(value) if isinstance(value, str) and len(value) <= 256 else bool(ID.fullmatch(value))
_rtl_context_cache = OrderedDict()
_rtl_context_pending = {}
_rtl_context_lock = Lock()
_rtl_anchor_index_lock = Lock()
_rtl_trace_index_lock = Lock()
_pattern_context_index_lock = Lock()
_rtl_context_weight = 0
_RTL_CACHE_SLICES = 65_536
MAX_RTL_PLAN_RANGES = 1_000_000
RTL_STREAM_PLAN_BYTES = 512 * 1024
_RTL_DISK_CHUNK_ENTRIES = 4096
_RTL_DISK_CHUNK_BYTES = 1024 * 1024
_RTL_DISK_CACHE_BYTES = 256 * 1024 * 1024
_RTL_DISK_CACHE_ENTRIES = 64
_RTL_HINT_BYTES = 4 * 1024**2
_RTL_HINT_COUNT = 100000


def _restore_partition(source, artifact, prefix, width, strategy, entries):
    if strategy not in {"lexical_module_packed", "fixed_byte_fallback", "ast_module_hybrid"}:
        raise ValueError("invalid partition strategy")
    refs, cursor, current_line = _ContextSliceBuilder(artifact, prefix), 0, 1
    for index, entry in enumerate(entries):
        if index >= MAX_RTL_PLAN_RANGES:
            raise ValueError("invalid partition count")
        start, end, first, last, digest, json_bytes = entry
        if (any(type(n) is not int for n in (start, end, first, last, json_bytes))
                or start != cursor or not start < end <= source.stamp[2]
                or end-start > width or first != current_line or last < first
                or last > source.lines + 1 or not 1 <= json_bytes <= 6 * (end-start)
                or not isinstance(digest, str) or not HEX.fullmatch(digest)):
            raise ValueError("invalid partition range")
        refs.append(ContextSlice(artifact, f"{prefix}-{index:08d}", start, end,
                                 digest, first, last, json_bytes))
        cursor, current_line = end, last
    if cursor != source.stamp[2]:
        raise ValueError("incomplete partition")
    return ContextSliceSet(refs.finish(), cursor, cursor, True, strategy)


def _partition_chunk_tables(db):
    db.execute("CREATE TABLE IF NOT EXISTS partitions "
               "(key TEXT PRIMARY KEY, data BLOB, checksum TEXT, used REAL)")
    db.execute("CREATE TABLE IF NOT EXISTS partition_manifests "
               "(key TEXT PRIMARY KEY, strategy TEXT, entries INTEGER, checksum TEXT, used REAL, bytes INTEGER)")
    db.execute("CREATE TABLE IF NOT EXISTS partition_chunks "
               "(key TEXT, ordinal INTEGER, data BLOB, PRIMARY KEY(key,ordinal))")


def _prune_partition_cache(db):
    """Bound logical payloads across both cache formats in the writing transaction."""
    _partition_chunk_tables(db)
    rows = db.execute("SELECT key, length(data), used, 0 FROM partitions UNION ALL "
                      "SELECT key, bytes, used, 1 FROM partition_manifests "
                      "ORDER BY 3 DESC, 1, 4").fetchall()
    used = 0
    for index, (key, size, _, chunked) in enumerate(rows):
        if not isinstance(size, int) or size < 1:
            keep = False
        else:
            keep = index < _RTL_DISK_CACHE_ENTRIES and used + size <= _RTL_DISK_CACHE_BYTES
        if keep:
            used += size
        elif chunked:
            db.execute("DELETE FROM partition_chunks WHERE key=?", (key,))
            db.execute("DELETE FROM partition_manifests WHERE key=?", (key,))
        else:
            db.execute("DELETE FROM partitions WHERE key=?", (key,))


def _read_partition_chunks(db, key, source, artifact, prefix, width):
    _partition_chunk_tables(db)
    manifest = db.execute("SELECT strategy,entries,checksum,bytes FROM partition_manifests WHERE key=?", (key,)).fetchone()
    if not manifest:
        return None
    strategy, count, checksum, byte_count = manifest
    if (not isinstance(strategy, str) or not isinstance(checksum, str) or
            type(count) is not int or not 0 < count <= MAX_RTL_PLAN_RANGES or
            type(byte_count) is not int or not 0 < byte_count <= _RTL_DISK_CACHE_BYTES):
        raise ValueError("invalid partition manifest")
    digest = sha256(key.encode() + strategy.encode())
    def entries():
        seen = size = ordinal = 0
        for index, data in db.execute("SELECT ordinal,data FROM partition_chunks WHERE key=? "
                                      "AND length(data)<=? ORDER BY ordinal", (key, _RTL_DISK_CHUNK_BYTES)):
            if index != ordinal or not isinstance(data, bytes):
                raise ValueError("invalid partition chunk")
            digest.update(len(data).to_bytes(4, "big")); digest.update(data)
            chunk = json.loads(data)
            if not isinstance(chunk, list) or not 0 < len(chunk) <= _RTL_DISK_CHUNK_ENTRIES:
                raise ValueError("invalid partition chunk entries")
            seen += len(chunk); size += len(data); ordinal += 1
            if seen > count or size > byte_count:
                raise ValueError("oversized partition chunk")
            yield from chunk
        if seen != count or size != byte_count or digest.hexdigest() != checksum:
            raise ValueError("incomplete or corrupt partition chunks")
    return _restore_partition(source, artifact, prefix, width, strategy, entries())


def _write_partition_chunks(database, key, result):
    import sqlite3
    from contextlib import closing
    from time import time
    if not result.complete or not 0 < len(result.slices) <= MAX_RTL_PLAN_RANGES:
        return
    try:
        with closing(sqlite3.connect(database, timeout=2)) as db, db:
            _partition_chunk_tables(db)
            db.execute("DELETE FROM partitions WHERE key=?", (key,))
            db.execute("DELETE FROM partition_chunks WHERE key=?", (key,))
            digest = sha256(key.encode() + result.strategy.encode())
            total = 0
            for start in range(0, len(result.slices), _RTL_DISK_CHUNK_ENTRIES):
                entries = [(r.start_byte, r.end_byte, r.start_line, r.end_line, r.digest, r.json_text_bytes)
                           for r in result.slices[start:start + _RTL_DISK_CHUNK_ENTRIES]]
                data = json.dumps(entries, separators=(",", ":")).encode()
                total += len(data)
                if len(data) > _RTL_DISK_CHUNK_BYTES or total > _RTL_DISK_CACHE_BYTES:
                    raise ValueError("partition exceeds disk cache budget")
                digest.update(len(data).to_bytes(4, "big")); digest.update(data)
                db.execute("INSERT INTO partition_chunks VALUES (?,?,?)", (key, start // _RTL_DISK_CHUNK_ENTRIES, data))
            db.execute("INSERT OR REPLACE INTO partition_manifests VALUES (?,?,?,?,?,?)",
                       (key, result.strategy, len(result.slices), digest.hexdigest(), time(), total))
            _prune_partition_cache(db)
    except (OSError, ValueError, sqlite3.Error):
        pass


def _persistent_rtl_context(project, source, artifact, width, prefix, build):
    """Reuse verified partition metadata across server restarts. Cache failure is non-fatal."""
    import sqlite3
    from contextlib import closing
    from time import time
    limit = 16 * 1024 * 1024
    key = json.dumps([3, RTL_STREAM_PLAN_BYTES, source.hash, source.stamp[2], artifact, width, prefix], separators=(",", ":"))
    database = None
    try:
        database = source_index.cache_dir(project) / "rtl-partitions-v1.sqlite"
        with closing(sqlite3.connect(database, timeout=2)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS partitions (key TEXT PRIMARY KEY, data BLOB, checksum TEXT, used REAL)")
            row = db.execute("SELECT data,checksum FROM partitions WHERE key=? AND length(data)<=?",
                             (key, limit)).fetchone()
            if row and isinstance(row[0], bytes) and sha256(key.encode() + row[0]).hexdigest() == row[1]:
                try:
                    strategy, entries = json.loads(row[0])
                    if not isinstance(entries, list) or len(entries) > _RTL_CACHE_SLICES:
                        raise ValueError("invalid partition count")
                    return _restore_partition(source, artifact, prefix, width, strategy, entries)
                except (ValueError, TypeError, UnicodeError):
                    pass
            try:
                restored = _read_partition_chunks(db, key, source, artifact, prefix, width)
                if restored is not None:
                    return restored
            except (ValueError, TypeError, UnicodeError, OverflowError):
                pass
    except (OSError, sqlite3.Error):
        database = None
    result = build()
    if database is not None and result.complete and len(result.slices) > _RTL_CACHE_SLICES:
        _write_partition_chunks(database, key, result)
        return result
    if database is not None and result.complete and len(result.slices) <= _RTL_CACHE_SLICES:
        data = json.dumps([result.strategy, [(r.start_byte, r.end_byte, r.start_line, r.end_line,
                           r.digest, r.json_text_bytes) for r in result.slices]], separators=(",", ":")).encode()
        if len(data) <= limit:
            try:
                with closing(sqlite3.connect(database, timeout=2)) as db:
                    with db:
                        db.execute("INSERT OR REPLACE INTO partitions VALUES (?,?,?,?)",
                                   (key, data, sha256(key.encode() + data).hexdigest(), time()))
                        _partition_chunk_tables(db)
                        db.execute("DELETE FROM partition_chunks WHERE key=?", (key,))
                        db.execute("DELETE FROM partition_manifests WHERE key=?", (key,))
                        _prune_partition_cache(db)
            except (OSError, sqlite3.Error):
                pass
    return result


def _cached_rtl_context(source, artifact, max_slice_bytes, prefix, build, *, max_ranges=None, cancel_event=None):
    """Reuse digest-addressed partitions while the indexed source is unchanged."""
    global _rtl_context_weight
    key = (ref(source), artifact, max_slice_bytes, prefix)
    # A caller's remaining range budget may differ from another task's.
    # Only successful complete partitions are shared across those budgets.
    pending_key = (*key, max_ranges)
    def check_budget(result):
        if max_ranges is not None and len(result.slices) > max_ranges:
            raise ValueError("RTL plan range limit exceeded; select fewer files or increase maxSliceBytes")
        return result
    while True:
        if cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("RTL planning canceled")
        with _rtl_context_lock:
            cached = _rtl_context_cache.get(key)
            if cached is not None:
                _rtl_context_cache.move_to_end(key)
            pending = _rtl_context_pending.get(pending_key)
            owner = cached is None and pending is None
            if owner:
                pending = _rtl_context_pending[pending_key] = Future()
        if cached is not None or owner:
            break
        try:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise source_index.IndexCancelled("RTL planning canceled")
                try:
                    result = pending.result(timeout=0.1)
                    break
                except FutureTimeout:
                    if pending.done():
                        result = pending.result()
                        break
                    continue
            with source.path.open("rb") as stream:
                source.check(stream)
            return check_budget(result)
        except source_index.IndexCancelled:
            # The owner may have canceled its own build. Retry independently
            # unless this caller also requested cancellation.
            if cancel_event is not None and cancel_event.is_set():
                raise
    if cached is not None:
        # A cached plan must never conceal a modified or replaced source.
        with source.path.open("rb") as stream:
            source.check(stream)
        return check_budget(cached)
    try:
        result = build()
        with source.path.open("rb") as stream:
            source.check(stream)
        check_budget(result)
    except BaseException as exc:
        with _rtl_context_lock:
            _rtl_context_pending.pop(pending_key, None)
            pending.set_exception(exc)
        raise
    weight = max(1, len(result.slices))
    if result.complete and weight <= _RTL_CACHE_SLICES:
        with _rtl_context_lock:
            previous = _rtl_context_cache.pop(key, None)
            if previous is not None:
                _rtl_context_weight -= max(1, len(previous.slices))
            _rtl_context_cache[key] = result
            _rtl_context_weight += weight
            while len(_rtl_context_cache) > 32 or _rtl_context_weight > _RTL_CACHE_SLICES:
                _, evicted = _rtl_context_cache.popitem(last=False)
                _rtl_context_weight -= max(1, len(evicted.slices))
    with _rtl_context_lock:
        _rtl_context_pending.pop(pending_key, None)
        pending.set_result(result)
    return result


def _rekey_rtl_context(context, old_prefix, new_prefix, cancel_event=None):
    """Change task-local range IDs without rereading the source partition."""
    slices = []
    for index, item in enumerate(context.slices):
        if index % 1024 == 0 and cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("RTL planning canceled")
        slices.append(replace(item, range_id=new_prefix + item.range_id[len(old_prefix):]))
    result = replace(context, slices=tuple(slices))
    if 'coordinate_digest' in context.__dict__:
        result.__dict__['coordinate_digest'] = context.coordinate_digest
    return result
DATE_TIME = re.compile(r"^\d{4}-\d\d-\d\d[Tt]\d\d:\d\d:\d\d(?:\.\d+)?(?:[Zz]|[+-]\d\d:\d\d)$")


def _span_text(source, span, *, max_lines=192):
    count = span["endLine"] - span["startLine"] + 1
    if count < 1 or count > max_lines:
        raise ValueError("source span exceeds the verification window")
    return source.range_text(span["startLine"], span["startColumn"],
                             span["endLine"], span["endColumn"], max_bytes=source_index.LIMIT)


def _span_excerpt(source, span, *, max_bytes=16 * 1024):
    """Read a bounded UTF-8 prefix of an anchor, including long multiline spans."""
    start = source.byte_offset(span["startLine"], span["startColumn"])
    end = source.byte_offset(span["endLine"], span["endColumn"])
    if end <= start or max_bytes < 1:
        raise ValueError("invalid excerpt range")
    if isinstance(source, source_index.ValidationReader):
        stream = source.stream
        stream.seek(start)
        raw = stream.read(min(end - start, max_bytes))
    else:
        with source.path.open("rb") as stream:
            source.check(stream)
            stream.seek(start)
            raw = stream.read(min(end - start, max_bytes))
            source.check(stream)
    if len(raw) != min(end - start, max_bytes):
        raise ValueError("source changed while reading excerpt")
    truncated = end - start > len(raw)
    if truncated:
        # A byte boundary may fall inside a UTF-8 code point.
        raw = raw.decode("utf8", errors="ignore")
    else:
        raw = raw.decode("utf8")
    return raw.replace("\r\n", "\n").replace("\r", "\n"), truncated


def _existing_rtl_anchors(model):
    """Share the resolved anchor lookup for the lifetime of a loaded snapshot."""
    with _rtl_anchor_index_lock:
        index = getattr(model, "_rtl_anchor_span_lookup", None)
        if index is None:
            index = {}
            for item in model.by_kind.get("Anchor", []):
                span = model.anchor_spans.get(item["id"])
                if span and item.get("lifecycle") != "deprecated" and item["id"] in model.resolved:
                    key = tuple(span[name] for name in ("startLine", "startColumn", "endLine", "endColumn"))
                    index[(item.get("artifact"), key)] = item
            model._rtl_anchor_span_lookup = index
        return index


def _coordinate_at_byte(source, offset):
    """Use the same byte and Unicode boundaries as the source viewer."""
    return source.coordinate_at_byte(offset)


def sampled_source_context_slices(artifact_id, source, *, max_slice_bytes=128 * 1024,
                                  max_total_bytes=256 * 1024, range_prefix="CHK"):
    """Sample evenly spaced bounded windows from a large file without scanning its body."""
    size = source.stamp[2]
    if size <= max_total_bytes:
        return source_context_slices(artifact_id, source, max_slice_bytes=max_slice_bytes,
            max_total_bytes=max_total_bytes, range_prefix=range_prefix, strategy="full_bounded_windows")
    count = max(1, (max_total_bytes + max_slice_bytes - 1) // max_slice_bytes)
    window = min(max_slice_bytes, max_total_bytes // count)
    slices, total = [], 0
    with source.path.open("rb") as stream:
        source.check(stream)
        for index in range(count):
            center = (index + 0.5) * size / count
            start = max(0, min(size-window, int(center-window/2)))
            end = min(size, start + window)
            while start < end:
                stream.seek(start); first = stream.read(1)
                if not first or first[0] & 0xC0 != 0x80: break
                start += 1
            while end > start:
                stream.seek(end); following = stream.read(1)
                if not following or following[0] & 0xC0 != 0x80: break
                end -= 1
            if end <= start:
                continue
            stream.seek(start); payload = stream.read(end-start)
            if len(payload) != end-start:
                raise ValueError("source changed while sampling bounded windows")
            start_line, _ = _coordinate_at_byte(source, start)
            end_line, _ = _coordinate_at_byte(source, end)
            slices.append(ContextSlice(artifact_id, f"{range_prefix}-{index:08d}", start, end,
                sha256(payload).hexdigest(), start_line, max(start_line, end_line), _json_text_bytes(payload)))
            total += len(payload)
        source.check(stream)
    if not slices:
        raise ValueError("unable to sample a bounded source window")
    return ContextSliceSet(tuple(slices), size, total, False, "sparse_even_sample")


def _utf8_bounded(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        return False
    try:
        value.encode("utf8", errors="strict")
    except UnicodeEncodeError:
        return False
    return True


@dataclass(frozen=True, slots=True)
class ContextSlice:
    artifact_id: str
    range_id: str
    start_byte: int
    end_byte: int
    digest: str
    start_line: int | None = None
    end_line: int | None = None
    json_text_bytes: int | None = None

    def __hash__(self):
        # Range identity is unique within a task. Equality still checks every
        # field, so a changed digest or coordinate cannot pass membership.
        return hash((self.artifact_id, self.range_id))

    def __post_init__(self):
        if not _valid_artifact_id(self.artifact_id) or not ID.fullmatch(self.range_id):
            raise ValueError("invalid context reference")
        if (not isinstance(self.start_byte, int) or isinstance(self.start_byte, bool)
                or not isinstance(self.end_byte, int) or isinstance(self.end_byte, bool)
                or self.start_byte < 0 or self.end_byte <= self.start_byte):
            raise ValueError("invalid byte range")
        if not HEX.fullmatch(self.digest):
            raise ValueError("invalid context digest")
        if self.json_text_bytes is not None and (type(self.json_text_bytes) is not int or self.json_text_bytes < 1):
            raise ValueError("invalid serialized text size")
        if ((self.start_line is None) != (self.end_line is None)
                or (self.start_line is not None and
                    (type(self.start_line) is not int or type(self.end_line) is not int
                     or self.start_line < 1 or self.end_line < self.start_line))):
            raise ValueError("invalid context line range")

    @property
    def size_bytes(self):
        return self.end_byte - self.start_byte

    @property
    def planning_bytes(self):
        if self.json_text_bytes is None:
            return self.size_bytes
        return _planning_bytes(self.artifact_id, self.range_id, self.start_byte, self.end_byte,
                               self.start_line, self.end_line, self.json_text_bytes)


_DIGEST_PLACEHOLDER = "0" * 64


def _planning_bytes(artifact, range_id, start, end, first, last, text_bytes):
    first = "null" if first is None else str(first)
    last = "null" if last is None else str(last)
    # The provider envelope uses default JSON separators. Digests are always
    # 64 ASCII characters, so their value does not affect the byte budget.
    metadata = (f'{{"artifactId": "{artifact}", "rangeId": "{range_id}", '
                f'"startByte": {start}, "endByte": {end}, '
                f'"startLine": {first}, "endLine": {last}, "digest": "{_DIGEST_PLACEHOLDER}", "text": ""}}')
    return text_bytes + len(metadata) + 1


class _ContextSliceBuilder:
    """Keep large, sequential partitions compact while they are being built."""

    def __init__(self, artifact, prefix):
        self.artifact, self.prefix = artifact, prefix
        self.small = []
        self.fields = None
        self.digests = bytearray()

    def append(self, ref):
        if self.fields is None and len(self.small) == 4096:
            self.fields = [array("Q") for _ in range(5)]
            for previous in self.small:
                self._pack(previous)
            self.small.clear()
        if self.fields is None:
            self.small.append(ref)
        else:
            self._pack(ref)

    def _pack(self, ref):
        if ref.artifact_id != self.artifact or ref.range_id != f"{self.prefix}-{len(self.digests)//32:08d}":
            raise ValueError("nonsequential context partition")
        values = (ref.start_byte, ref.end_byte, ref.start_line, ref.end_line, ref.json_text_bytes)
        if any(type(value) is not int or not 0 <= value < 2**64 for value in values):
            raise ValueError("invalid packed context coordinates")
        for field, value in zip(self.fields, values):
            field.append(value)
        self.digests.extend(bytes.fromhex(ref.digest))

    def finish(self):
        if self.fields is None:
            return tuple(self.small)
        return _PackedContextSlices(self.artifact, self.prefix, self.fields, self.digests)


def _slice_identity_bytes(ref):
    """Canonical JSON for validated ASCII IDs, digest and integer coordinates."""
    first = "null" if ref.start_line is None else str(ref.start_line)
    last = "null" if ref.end_line is None else str(ref.end_line)
    return (f'{{"artifactId":"{ref.artifact_id}","digest":"{ref.digest}",'
            f'"endByte":{ref.end_byte},"endLine":{last},"rangeId":"{ref.range_id}",'
            f'"startByte":{ref.start_byte},"startLine":{first}}}').encode("ascii")


_NON_CONTROL_BYTES = bytes(range(32, 256))
_SHORT_JSON_ESCAPES = (b"\b", b"\t", b"\n", b"\f", b"\r")


def _json_text_bytes(payload):
    """Exact UTF-8 size of a JSON string body without serializing normal RTL.

    JSON escapes quotes, backslashes and ASCII controls. Other valid UTF-8
    bytes retain their original size with ensure_ascii=False.
    """
    if not payload.isascii():
        try:
            payload.decode("utf8")
        except UnicodeDecodeError:
            # Preserve the replacement-character behavior for malformed input.
            return len(json.dumps(payload.decode("utf8", errors="replace"), ensure_ascii=False).encode("utf8")) - 2
    controls = payload.translate(None, _NON_CONTROL_BYTES)
    short = sum(controls.count(char) for char in _SHORT_JSON_ESCAPES)
    return len(payload) + payload.count(b'"') + payload.count(b"\\") + 5 * len(controls) - 4 * short


class _DenseRangeIds:
    __slots__ = ("prefix", "seen")

    def __init__(self, prefix, count):
        self.prefix, self.seen = prefix, bytearray(count)

    def __contains__(self, value):
        if not isinstance(value, str):
            return False
        prefix, sep, suffix = value.rpartition("-")
        if prefix != self.prefix or not sep or len(suffix) != 8 or not suffix.isascii() or not suffix.isdecimal():
            return False
        index = int(suffix)
        return index < len(self.seen) and bool(self.seen[index])


_range_id = attrgetter("range_id")


class PackedHeavyRanges(Set):
    """Immutable routing membership for generated eight-digit range IDs.

    One bit per range avoids retaining a tuple and two strings per selected
    window. IDs remain the public identity used by digests and checkpoints.
    """
    __slots__ = ("_groups", "_count")

    def __init__(self, keys):
        groups, count = {}, 0
        for artifact, range_id in keys:
            prefix, separator, suffix = range_id.rpartition("-")
            if not separator or len(suffix) != 8 or not suffix.isascii() or not suffix.isdecimal():
                raise ValueError("invalid generated routing range")
            index = int(suffix)
            if index >= MAX_RTL_PLAN_RANGES:
                raise ValueError("generated routing range exceeds plan limit")
            group = groups.get(artifact)
            if group is None:
                group = groups[artifact] = (prefix, bytearray())
            if group[0] != prefix:
                raise ValueError("inconsistent generated routing prefix")
            bits = group[1]
            byte, bit = divmod(index, 8)
            if byte >= len(bits):
                bits.extend(bytes(byte + 1 - len(bits)))
            mask = 1 << bit
            if not bits[byte] & mask:
                bits[byte] |= mask
                count += 1
        object.__setattr__(self, "_groups", MappingProxyType(
            {key: (prefix, bytes(bits)) for key, (prefix, bits) in groups.items()}))
        object.__setattr__(self, "_count", count)

    def __setattr__(self, name, value):
        raise AttributeError("routing ranges are immutable")

    def __len__(self):
        return self._count

    def __contains__(self, key):
        if (not isinstance(key, tuple) or len(key) != 2
                or not isinstance(key[0], str) or not isinstance(key[1], str)):
            return False
        group = self._groups.get(key[0])
        if group is None:
            return False
        range_id = key[1]
        if len(range_id) != len(group[0]) + 9 or range_id[-9] != "-" or range_id[:-9] != group[0]:
            return False
        suffix = range_id[-8:]
        if not suffix.isascii() or not suffix.isdecimal():
            return False
        byte, bit = divmod(int(suffix), 8)
        return byte < len(group[1]) and bool(group[1][byte] & (1 << bit))

    def __iter__(self):
        for artifact, (prefix, bits) in self._groups.items():
            for byte, value in enumerate(bits):
                while value:
                    mask = value & -value
                    index = byte * 8 + mask.bit_length() - 1
                    yield artifact, f"{prefix}-{index:08d}"
                    value ^= mask


def compact_heavy_ranges(keys):
    """Use fast hash membership for small scopes and bounded storage for large ones."""
    iterator = iter(keys)
    first = list(islice(iterator, 4097))
    if len(first) <= 4096:
        return frozenset(first)
    return PackedHeavyRanges(chain(first, iterator))


class _SortedRangeIds:
    __slots__ = ("slices", "start", "end")

    def __init__(self, slices, start):
        self.slices, self.start, self.end = slices, start, start

    def __contains__(self, value):
        if not isinstance(value, str):
            return False
        index = bisect_left(self.slices, value, self.start, self.end, key=_range_id)
        return index < self.end and self.slices[index].range_id == value

    def matches(self, ref):
        index = self.position(ref.range_id)
        return index is not None and self.slices[index] == ref

    def position(self, range_id):
        index = bisect_left(self.slices, range_id, self.start, self.end, key=_range_id)
        return index if index < self.end and self.slices[index].range_id == range_id else None


def _validate_slice_ids(slices, cancel_event=None):
    def check(position):
        if position % 1024 == 0 and cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("task validation canceled")

    if isinstance(slices, _PackedContextSlices):
        check(0)
        group = _SortedRangeIds(slices, 0)
        group.end = len(slices)
        return {slices._artifact: group}

    # Generated RTL ranges have dense eight-digit suffixes. Avoid a hash-set
    # entry per range while validating large plans and their routing scopes.
    if len(slices) >= 4096:
        ordered, previous_artifact, previous_id = {}, None, None
        for position, ref in enumerate(slices):
            check(position)
            group = ordered.get(ref.artifact_id)
            if ref.artifact_id != previous_artifact:
                if group is not None:
                    break
                group = ordered[ref.artifact_id] = _SortedRangeIds(slices, position)
                previous_id = None
            if previous_id is not None and ref.range_id <= previous_id:
                break
            group.end = position + 1
            previous_artifact, previous_id = ref.artifact_id, ref.range_id
        else:
            return ordered
        groups = {}
        for position, ref in enumerate(slices):
            check(position)
            prefix, sep, suffix = ref.range_id.rpartition("-")
            if not sep or len(suffix) != 8 or not suffix.isascii() or not suffix.isdecimal():
                break
            group = groups.setdefault(ref.artifact_id, [prefix, 0])
            if group[0] != prefix:
                break
            group[1] += 1
        else:
            dense = {artifact: _DenseRangeIds(prefix, count) for artifact, (prefix, count) in groups.items()}
            for position, ref in enumerate(slices):
                check(position)
                group = dense[ref.artifact_id]
                index = int(ref.range_id[-8:])
                if index >= len(group.seen):
                    break  # Sparse IDs use the general validation path.
                if group.seen[index]:
                    raise ValueError("duplicate context reference")
                group.seen[index] = 1
            else:
                return dense
    groups = {}
    for position, ref in enumerate(slices):
        check(position)
        ids = groups.get(ref.artifact_id)
        if ids is None:
            ids = groups[ref.artifact_id] = set()
        if ref.range_id in ids:
            raise ValueError("duplicate context reference")
        ids.add(ref.range_id)
    return groups


@dataclass(frozen=True)
class TaskRequest:
    task_id: str
    kind: str
    project_id: str
    snapshot_id: str
    profile_id: str
    slices: Sequence[ContextSlice]
    sensitivity: str = "internal"
    external_allowed: bool = False
    preamble: bytes = b""
    heavy_ranges: frozenset | PackedHeavyRanges | None = None
    heavy_artifacts: frozenset = frozenset()
    cancel_event: InitVar[object] = None

    def __post_init__(self, cancel_event):
        if (not ID.fullmatch(self.task_id) or not ID.fullmatch(self.project_id)
                or not PROFILE_ID.fullmatch(self.profile_id)):
            raise ValueError("invalid task identity")
        if self.kind not in TASK_KINDS:
            raise ValueError("unsupported task kind")
        if not self.snapshot_id or len(self.snapshot_id) > 256:
            raise ValueError("invalid snapshot identity")
        if self.sensitivity not in SENSITIVITIES:
            raise ValueError("invalid sensitivity")
        if not isinstance(self.preamble, bytes) or len(self.preamble) > 256 * 1024:
            raise ValueError("invalid or oversized structured task context")
        if not self.slices:
            raise ValueError("task requires bounded context references")
        ranges_by_artifact = _validate_slice_ids(self.slices, cancel_event)
        if all(isinstance(group, _SortedRangeIds) for group in ranges_by_artifact.values()):
            # Reuse the validated sorted ranges for membership checks without
            # allocating a second hash set containing every source slice.
            self.__dict__["_sorted_slice_index"] = ranges_by_artifact
        if self.heavy_ranges is not None:
            if self.kind != "propose_rtl_links" or not isinstance(self.heavy_ranges, (frozenset, PackedHeavyRanges)):
                raise ValueError("invalid RTL routing scope")
            if (isinstance(self.heavy_ranges, PackedHeavyRanges) and '_sorted_slice_index' in self.__dict__
                    and len(self.heavy_ranges) * 8 > len(self.slices)):
                # Slice IDs are already unique. Count intersections in source order
                # instead of expanding every bitmap key and binary-searching it.
                matched = 0
                for position, ref in enumerate(self.slices):
                    if position % 1024 == 0 and cancel_event is not None and cancel_event.is_set():
                        raise source_index.IndexCancelled("task validation canceled")
                    matched += (ref.artifact_id, ref.range_id) in self.heavy_ranges
                if matched != len(self.heavy_ranges):
                    raise ValueError("unknown RTL routing range")
            else:
                for position, key in enumerate(self.heavy_ranges):
                    if position % 1024 == 0 and cancel_event is not None and cancel_event.is_set():
                        raise source_index.IndexCancelled("task validation canceled")
                    if (not isinstance(key, tuple) or len(key) != 2
                            or key[1] not in ranges_by_artifact.get(key[0], ())):
                        raise ValueError("unknown RTL routing range")
        if (not isinstance(self.heavy_artifacts, frozenset)
                or self.heavy_artifacts and self.kind != "propose_rtl_links"
                or self.heavy_artifacts and not self.heavy_artifacts <= ranges_by_artifact.keys()):
            raise ValueError("invalid RTL routing artifacts")

    @cached_property
    def context_bytes(self):
        return len(self.preamble) + sum(item.size_bytes for item in self.slices)

    @cached_property
    def serialized_preamble_bytes(self):
        # ResponsesAdapter embeds the parsed preamble in a JSON input string.
        # Account for its default separators before packing any source ranges.
        try:
            value = json.loads(self.preamble.decode("utf8"))
            return len(json.dumps(value, ensure_ascii=False).encode("utf8"))
        except (UnicodeError, json.JSONDecodeError):
            # Offline task planning can use an opaque preamble.
            return len(self.preamble)

    @cached_property
    def preamble_digest(self):
        return sha256(self.preamble).hexdigest()

    @cached_property
    def digest(self):
        return self._compute_digest()

    def _compute_digest(self, cancel_event=None):
        # Stream the canonical JSON so large plans do not duplicate every range
        # in a second list and a single large serialized buffer.
        fields = {"taskId": self.task_id, "kind": self.kind, "projectId": self.project_id,
                  "snapshotId": self.snapshot_id, "profileId": self.profile_id,
                  "sensitivity": self.sensitivity, "externalAllowed": self.external_allowed,
                  "preambleDigest": self.preamble_digest}
        if self.heavy_artifacts:
            fields["heavyArtifacts"] = sorted(self.heavy_artifacts)
        encode = lambda value: json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
        if self.heavy_ranges is not None:
            scope = sha256()
            for index, ref in enumerate(self.slices):
                if index % 1024 == 0 and cancel_event is not None and cancel_event.is_set():
                    raise source_index.IndexCancelled("task digest canceled")
                key = ref.artifact_id, ref.range_id
                if key in self.heavy_ranges:
                    scope.update(encode(key) + b"\n")
            fields["heavyRangesDigest"] = scope.hexdigest()
        digest = sha256(b"{")
        artifact_bytes = {} if self.kind == "propose_rtl_links" else None
        source_bytes = 0
        for index, key in enumerate(sorted((*fields, "slices"))):
            if index:
                digest.update(b",")
            digest.update(encode(key) + b":")
            if key != "slices":
                digest.update(encode(fields[key]))
                continue
            digest.update(b"[")
            packed = isinstance(self.slices, _PackedContextSlices)
            rows = self.slices.identity_rows() if packed else self.slices
            for position, row in enumerate(rows):
                if position % 1024 == 0 and cancel_event is not None and cancel_event.is_set():
                    raise source_index.IndexCancelled("task digest canceled")
                if position:
                    digest.update(b",")
                if packed:
                    identity, size = row
                    artifact = self.slices._artifact
                else:
                    s = row
                    identity, size, artifact = _slice_identity_bytes(s), s.size_bytes, s.artifact_id
                digest.update(identity)
                source_bytes += size
                if artifact_bytes is not None:
                    artifact_bytes[artifact] = artifact_bytes.get(artifact, 0) + size
            digest.update(b"]")
        digest.update(b"}")
        # Publish only after the complete digest pass. Planning can reuse these
        # totals without recreating every lazy source window a second time.
        self.__dict__["context_bytes"] = len(self.preamble) + source_bytes
        if artifact_bytes is not None:
            self.__dict__["_artifact_bytes"] = artifact_bytes
        return digest.hexdigest()

    def prepare_digest(self, cancel_event=None):
        if cancel_event is not None and "digest" not in self.__dict__:
            self.__dict__["digest"] = self._compute_digest(cancel_event)
        return self.digest

    @cached_property
    def slice_set(self):
        return frozenset(self.slices)

    @cached_property
    def _dense_slice_index(self):
        """Compact positions for dense, eight-digit range IDs, or None for other IDs."""
        from array import array
        if len(self.slices) < 4096 or len(self.slices) >= 2**32 - 1:
            return None
        if isinstance(self.slices, _PackedContextSlices):
            return {self.slices._artifact: (self.slices._prefix, range(1, len(self.slices) + 1))}
        counts = {}
        for ref in self.slices:
            prefix, sep, suffix = ref.range_id.rpartition("-")
            if not sep or len(suffix) != 8 or not suffix.isascii() or not suffix.isdecimal():
                return None
            group = counts.setdefault(ref.artifact_id, [prefix, 0])
            if group[0] != prefix:
                return None
            group[1] += 1
        groups = {artifact: (prefix, array('I', [0]) * count)
                  for artifact, (prefix, count) in counts.items()}
        for position, ref in enumerate(self.slices):
            prefix, positions = groups[ref.artifact_id]
            number = int(ref.range_id[-8:])
            if number >= len(positions) or positions[number]:
                return None
            positions[number] = position + 1
        return groups

    def contains_slices(self, refs):
        index = self._dense_slice_index
        if index is None:
            sorted_index = self.__dict__.get("_sorted_slice_index")
            if sorted_index is not None:
                return all((group := sorted_index.get(ref.artifact_id)) is not None
                           and group.matches(ref) for ref in refs)
            return all(ref in self.slice_set for ref in refs)
        for ref in refs:
            group = index.get(ref.artifact_id)
            prefix, sep, suffix = ref.range_id.rpartition("-")
            if (group is None or not sep or prefix != group[0] or len(suffix) != 8
                    or not suffix.isascii() or not suffix.isdecimal()):
                return False
            number, positions = int(suffix), group[1]
            if number >= len(positions) or not positions[number] or self.slices[positions[number] - 1] != ref:
                return False
        return True

    def range_positions(self, keys):
        """Resolve (artifact, range ID) pairs in order without a full position map."""
        dense = self._dense_slice_index
        ordered = self.__dict__.get("_sorted_slice_index")
        if dense is not None or ordered is not None:
            result = []
            for artifact, range_id in keys:
                position = None
                if dense is not None:
                    group = dense.get(artifact)
                    prefix, sep, suffix = range_id.rpartition("-") if isinstance(range_id, str) else ("", "", "")
                    if (group and sep and prefix == group[0] and len(suffix) == 8
                            and suffix.isascii() and suffix.isdecimal()):
                        number = int(suffix)
                        if number < len(group[1]) and group[1][number]:
                            position = group[1][number] - 1
                else:
                    group = ordered.get(artifact)
                    if group and isinstance(range_id, str):
                        position = group.position(range_id)
                if position is None:
                    raise ValueError("unknown context range")
                result.append(position)
            return result
        keys = list(keys)
        wanted = set(keys)
        positions = {}
        for i, ref in enumerate(self.slices) if wanted else ():
            key = ref.artifact_id, ref.range_id
            if key in wanted:
                positions[key] = i
                if len(positions) == len(wanted):
                    break
        if len(positions) != len(wanted):
            raise ValueError("unknown context range")
        return [positions[key] for key in keys]


@dataclass(frozen=True)
class ProviderSpec:
    provider_id: str
    model_id: str
    capabilities: frozenset[str]
    max_input_bytes: int
    allowed_sensitivity: frozenset[str]
    is_local: bool = False
    enabled: bool = True
    priority: int = 0
    in_flight: int = 0
    max_concurrent_requests: int = 2

    def __post_init__(self):
        if not ID.fullmatch(self.provider_id) or not self.model_id:
            raise ValueError("invalid provider identity")
        if self.max_input_bytes < 1 or self.in_flight < 0:
            raise ValueError("invalid provider capacity")
        if type(self.max_concurrent_requests) is not int or not 1 <= self.max_concurrent_requests <= 8:
            raise ValueError("provider concurrency must be between 1 and 8")
        if not self.allowed_sensitivity.issubset(SENSITIVITIES):
            raise ValueError("invalid provider data policy")


@dataclass(frozen=True)
class Assignment:
    provider_id: str
    model_id: str
    slices: Sequence[ContextSlice]
    context_bytes: int
    input_digest: str
    preamble_digest: str
    is_local: bool


@dataclass(frozen=True)
class RoutePlan:
    task_id: str
    snapshot_id: str
    status: str
    assignments: tuple[Assignment, ...]
    unprocessed: Sequence[ContextSlice]
    diagnostics: tuple[str, ...]
    task_digest: str

    @cached_property
    def provider_loads(self):
        """Summarize planned source and repeated context bytes by provider."""
        loads = {}
        for assignment in self.assignments:
            key = assignment.provider_id, assignment.model_id, assignment.is_local
            entry = loads.setdefault(key, dict(providerId=key[0], modelId=key[1], isLocal=key[2],
                assignmentCount=0, rangeCount=0, sourceBytes=0, contextBytes=0))
            entry["assignmentCount"] += 1
            entry["rangeCount"] += len(assignment.slices)
            entry["sourceBytes"] += sum(ref.size_bytes for ref in assignment.slices)
            entry["contextBytes"] += assignment.context_bytes
        return tuple(loads[key] for key in sorted(loads))

    @cached_property
    def artifact_provider_loads(self):
        """Summarize assigned and unassigned source bytes per artifact."""
        files = {}
        for assignment in self.assignments:
            provider = assignment.provider_id, assignment.model_id
            for ref in assignment.slices:
                entry = files.get(ref.artifact_id)
                if entry is None:
                    entry = files[ref.artifact_id] = {"providers": {}, "unprocessedBytes": 0}
                load = entry["providers"].get(provider)
                if load is None:
                    load = entry["providers"][provider] = {"sourceBytes": 0, "rangeCount": 0}
                load["sourceBytes"] += ref.size_bytes
                load["rangeCount"] += 1
        for ref in self.unprocessed:
            entry = files.get(ref.artifact_id)
            if entry is None:
                entry = files[ref.artifact_id] = {"providers": {}, "unprocessedBytes": 0}
            entry["unprocessedBytes"] += ref.size_bytes
        return tuple({"artifactId": artifact, "unprocessedBytes": entry["unprocessedBytes"],
                      "providers": tuple(dict(providerId=key[0], modelId=key[1], **entry["providers"][key])
                                         for key in sorted(entry["providers"]))}
                     for artifact, entry in sorted(files.items()))

    @cached_property
    def assignments_by_digest(self):
        groups = {}
        for assignment in self.assignments:
            groups.setdefault(assignment.input_digest, []).append(assignment)
        return groups

    def contains_assignment(self, assignment):
        # Digest lookup narrows the candidates; compare the complete assignment.
        return assignment in self.assignments_by_digest.get(assignment.input_digest, ())


@dataclass(frozen=True)
class MaterializedAssignment:
    """A size-limited payload verified against the planned byte-range digests."""
    task_id: str
    snapshot_id: str
    provider_id: str
    model_id: str
    input_digest: str
    preamble: bytes
    contexts: tuple[tuple[ContextSlice, bytes], ...]


class ProviderAdapter(Protocol):
    """Provider transport boundary. Implementations own credentials and network I/O."""
    provider_id: str
    model_id: str
    is_local: bool

    def generate(self, task: TaskRequest, assignment: MaterializedAssignment) -> dict: ...


@dataclass(frozen=True)
class ContextSliceSet:
    slices: Sequence[ContextSlice]
    source_bytes: int
    covered_bytes: int
    complete: bool
    strategy: str = "fixed_byte_window"

    @cached_property
    def coordinate_digest(self):
        """Fingerprint immutable byte ranges once per cached partition."""
        return _range_coordinate_digest(self.slices)

    def __iter__(self):
        return iter(self.slices)

    def __len__(self):
        return len(self.slices)


class TaskRouter:
    """Select capable providers and pack digest-addressed slices into limits.

    The caller must supply Core-produced slices and an explicit provider list.
    Large contexts stay on the configured high-throughput provider; eligible
    secondary providers receive every ordinary slice that fits their budget.
    Transport adapters and credentials remain behind the ProviderAdapter boundary.
    """

    def __init__(self, *, large_context_provider="ASTRA", large_context_threshold=1_048_576,
                 envelope_reserve=65_536):
        if not ID.fullmatch(large_context_provider) or large_context_threshold < 1 or envelope_reserve < 0:
            raise ValueError("invalid router policy")
        self.large_context_provider = large_context_provider
        self.large_context_threshold = large_context_threshold
        self.envelope_reserve = envelope_reserve

    @staticmethod
    def _assignment(provider, slices, preamble, preamble_digest, cancel_event=None):
        digest = sha256(b'{"preambleDigest":"' + preamble_digest.encode("ascii") + b'","ranges":[')
        source_bytes = 0
        packed = (isinstance(slices, _OrderedSliceView)
                  and isinstance(slices._slices, _PackedContextSlices))
        rows = (slices._slices.identity_at(i) for i in slices._positions) if packed else (
            (_slice_identity_bytes(s), s.size_bytes) for s in slices)
        for index, (identity, size) in enumerate(rows):
            if index % 1024 == 0 and cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("task planning canceled")
            if index:
                digest.update(b",")
            digest.update(identity)
            source_bytes += size
        digest.update(b"]}")
        retained = slices if isinstance(slices, _SliceView) else tuple(slices)
        return Assignment(provider.provider_id, provider.model_id, retained,
                          len(preamble) + source_bytes,
                          digest.hexdigest(), preamble_digest, provider.is_local)

    def plan(self, task: TaskRequest, providers: Iterable[ProviderSpec], *, external_send_enabled=False, cancel_event=None):
        def check_cancelled():
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("task planning canceled")
        check_cancelled()
        task.prepare_digest(cancel_event)
        providers = tuple(p for p in providers if p.enabled and task.kind in p.capabilities
                          and task.sensitivity in p.allowed_sensitivity
                          and (p.is_local is True or (p.is_local is False and external_send_enabled is True
                                                     and task.external_allowed is True)))
        source_bytes = 0
        if task.kind in {"propose_checkpoint_links", "review_change_impact"}:
            try:
                policy = json.loads(task.preamble.decode("utf8"))
                if task.kind == "review_change_impact":
                    sizes = policy["changedSourceBytes"]
                    if not isinstance(sizes, list) or not all(type(n) is int and n >= 0 for n in sizes):
                        raise ValueError("invalid source sizes")
                    source_bytes = max(sizes, default=0)
                else:
                    source_bytes = policy["sourceBytes"]
                    if type(source_bytes) is not int or source_bytes < 0:
                        raise ValueError("invalid source size")
            except (UnicodeError, ValueError, TypeError, KeyError):
                # Unknown source size must not silently route a large file to
                # an ordinary provider. Rebuild the task from its source.
                return RoutePlan(task.task_id, task.snapshot_id, "incomplete_search", (), task.slices,
                                 ("invalid source size metadata; rebuild the task before routing",), task.digest)
        # Pattern batches are independently validated and never share a model
        # context. Their aggregate size does not require a large-context model.
        # prepare_digest above also records per-artifact sizes during its
        # existing scan, including for lazily generated RTL windows.
        rtl_sizes = task.__dict__.get("_artifact_bytes", {})
        is_large_context = ((task.kind not in {"propose_pattern", "propose_rtl_links", "extract_requirement"}
                             and task.context_bytes > self.large_context_threshold)
                            or (task.kind in {"propose_checkpoint_links", "review_change_impact"}
                                and source_bytes > self.large_context_threshold))
        if is_large_context:
            providers = tuple(p for p in providers if p.provider_id == self.large_context_provider)
            if not providers:
                return RoutePlan(task.task_id, task.snapshot_id, "incomplete_search", (), task.slices,
                                 ("large source task requires the configured high-throughput provider; no eligible route",),
                                 task.digest)
        if not providers:
            return RoutePlan(task.task_id, task.snapshot_id, "needs_input", (), task.slices,
                             ("no enabled provider satisfies task capability, capacity policy and data policy",),
                             task.digest)

        providers = tuple(sorted(providers, key=lambda p: (-p.priority, p.in_flight, p.provider_id, p.model_id)))
        budgets = {p: p.max_input_bytes - self.envelope_reserve - task.serialized_preamble_bytes
                   for p in providers}
        if task.kind == "extract_requirement":
            for p in providers:
                if p.provider_id != self.large_context_provider:
                    budgets[p] = min(budgets[p], self.large_context_threshold - len(task.preamble))
        alternatives = tuple(p for p in providers if p.provider_id != self.large_context_provider)
        alternative_order = tuple(sorted(alternatives, key=lambda p: (p.in_flight, -p.priority,
                                                                       p.provider_id, p.model_id)))

        @lru_cache(maxsize=4096)
        def eligible_providers(item_bytes, requires_large):
            # Reuse capacity decisions for repeated window sizes in large RTL plans.
            if not is_large_context and not requires_large:
                preferred = tuple(p for p in alternative_order if budgets[p] >= item_bytes)
                if preferred:
                    return preferred
            return tuple(p for p in providers if budgets[p] >= item_bytes
                         and (not requires_large or p.provider_id == self.large_context_provider))

        chosen = []
        pending = []
        current_bytes = 0
        current_provider = None
        unprocessed = []
        large_unprocessed = False
        rtl_pending, rtl_batches = {}, []
        rtl_planned_bytes = {}
        compact_rtl = task.kind == "propose_rtl_links" and len(task.slices) >= 4096
        if compact_rtl:
            unprocessed = array('I' if len(task.slices) < 2**32 else 'Q')

        def close_rtl_batch(provider):
            items, _, first = rtl_pending.pop(provider)
            if compact_rtl:
                items = _OrderedSliceView(task.slices, items)
            rtl_batches.append((first, self._assignment(provider, items, task.preamble, task.preamble_digest, cancel_event)))

        def close_batch():
            nonlocal pending, current_bytes, current_provider
            if pending:
                chosen.append(self._assignment(current_provider, pending, task.preamble, task.preamble_digest, cancel_event))
            pending, current_bytes, current_provider = [], 0, None

        packed_rtl = compact_rtl and isinstance(task.slices, _PackedContextSlices)
        rows = task.slices.planning_rows() if packed_rtl else (
            (item, item.planning_bytes) for item in task.slices)
        for position, row in enumerate(rows):
            if position % 1024 == 0:
                check_cancelled()
            if packed_rtl:
                artifact, range_id, size, item_bytes = row
            else:
                item, item_bytes = row
                artifact, range_id, size = item.artifact_id, item.range_id, item.size_bytes
            large_file = (task.kind == "propose_rtl_links" and
                          rtl_sizes[artifact] + len(task.preamble) > self.large_context_threshold
                          and (artifact in task.heavy_artifacts or task.heavy_ranges is None or
                               (artifact, range_id) in task.heavy_ranges))
            large_slice = (task.kind == "extract_requirement" and
                           size + len(task.preamble) > self.large_context_threshold)
            candidates = eligible_providers(item_bytes, large_file or large_slice)
            if not candidates:
                if task.kind != "propose_rtl_links":
                    close_batch()
                unprocessed.append(position if compact_rtl else item)
                large_unprocessed |= large_file or large_slice
                continue
            provider = current_provider if current_provider in candidates else candidates[0]
            if task.kind == "propose_rtl_links":
                batch = rtl_pending.get(provider)
                if batch and batch[1] + item_bytes > budgets[provider]:
                    close_rtl_batch(provider)
                    # Spread independent batches across equally preferred models.
                    # Capacity and the Astra-only policy have already filtered candidates.
                    preferred = candidates[0].in_flight, candidates[0].priority
                    peers = (p for p in candidates if (p.in_flight, p.priority) == preferred)
                    provider = min(peers, key=lambda p: (
                        rtl_planned_bytes.get(p, 0) / p.max_concurrent_requests,
                        p.provider_id, p.model_id))
                current_provider = provider
                batch = rtl_pending.get(provider)
                if batch and batch[1] + item_bytes > budgets[provider]:
                    close_rtl_batch(provider)
                    batch = None
                if batch is None:
                    positions = array('I' if len(task.slices) < 2**32 else 'Q') if compact_rtl else []
                    batch = rtl_pending[provider] = [positions, 0, position]
                batch[0].append(position if compact_rtl else item)
                batch[1] += item_bytes
                rtl_planned_bytes[provider] = rtl_planned_bytes.get(provider, 0) + item_bytes
                continue
            if pending and (provider != current_provider or current_bytes + item_bytes > budgets[provider]):
                close_batch()
            if not pending:
                current_provider = provider
            pending.append(item)
            current_bytes += item_bytes
            # Pattern contexts are independently validated obligation batches.
            # Keep each in its own assignment so the validator sees exactly
            # the requirements and obligations given to the provider.
            if task.kind == "propose_pattern":
                close_batch()
        close_batch()
        for provider in tuple(rtl_pending):
            close_rtl_batch(provider)
        chosen.extend(assignment for _, assignment in sorted(rtl_batches, key=lambda item: item[0]))
        check_cancelled()

        if unprocessed and (is_large_context or large_unprocessed):
            status = "incomplete_search"
            diagnostics = ("one or more bounded source slices exceed the high-throughput provider input limit",)
        elif unprocessed:
            status = "needs_input"
            diagnostics = ("one or more context slices exceed all eligible provider input limits",)
        else:
            status = "queued"
            diagnostics = ()
        remaining = (_OrderedSliceView(task.slices, unprocessed) if compact_rtl else tuple(unprocessed))
        return RoutePlan(task.task_id, task.snapshot_id, status, tuple(chosen), remaining, diagnostics,
                         task.digest)

    @staticmethod
    def materialize(task: TaskRequest, plan: RoutePlan, assignment: Assignment,
                    read_range: Callable[[ContextSlice], bytes], *, external_send_enabled=False):
        """Read only assigned spans and verify identity/hash before an adapter can submit.

        This produces an adapter-ready envelope but performs no network I/O. For a
        remote assignment both the system switch and task-level permission are required.
        """
        if (plan.task_id != task.task_id or plan.snapshot_id != task.snapshot_id
                or plan.task_digest != task.digest):
            raise ValueError("route plan does not match task snapshot")
        if plan.status not in {"queued", "incomplete_search", "needs_input"} or not plan.contains_assignment(assignment):
            raise ValueError("assignment is not executable")
        if (not task.contains_slices(assignment.slices)
                or assignment.context_bytes != len(task.preamble)
                + sum(ref.size_bytes for ref in assignment.slices)):
            raise ValueError("assignment ranges or context size do not match current task")
        if task.preamble_digest != assignment.preamble_digest:
            raise ValueError("structured task context changed since route planning")
        if assignment.is_local is not True and not (assignment.is_local is False and
                external_send_enabled is True and task.external_allowed is True):
            raise PermissionError("external context delivery is disabled")
        contexts = []
        for ref in assignment.slices:
            payload = read_range(ref)
            if not isinstance(payload, bytes) or len(payload) != ref.size_bytes:
                raise ValueError("context reader returned an invalid byte range")
            if sha256(payload).hexdigest() != ref.digest:
                raise ValueError("context digest changed since route planning")
            contexts.append((ref, payload))
        if len(task.preamble) + sum(len(payload) for _, payload in contexts) != assignment.context_bytes:
            raise ValueError("materialized context size does not match route plan")
        return MaterializedAssignment(task.task_id, task.snapshot_id, assignment.provider_id,
                                      assignment.model_id, assignment.input_digest,
                                      task.preamble, tuple(contexts))


def source_context_slices(artifact_id, source, *, max_slice_bytes=256 * 1024,
                          max_total_bytes=None, range_prefix="SRC", semantic_spans=(),
                          strategy="fixed_byte_window", cancel_event=None, max_ranges=None,
                          prefer_line_breaks=False, prefer_paragraph_breaks=False):
    """Create digest-addressed bounded context slices using sparse source offsets.

    Reads bounded chunks from a source_index.Source. It never loads the whole file;
    very long physical lines are split at UTF-8 codepoint boundaries.
    """
    if not ID.fullmatch(artifact_id) or not ID.fullmatch(range_prefix):
        raise ValueError("invalid artifact or range prefix")
    if not isinstance(max_slice_bytes, int) or isinstance(max_slice_bytes, bool) or max_slice_bytes < 1:
        raise ValueError("max_slice_bytes must be positive")
    if max_total_bytes is not None and (not isinstance(max_total_bytes, int)
                                         or isinstance(max_total_bytes, bool) or max_total_bytes < 1):
        raise ValueError("max_total_bytes must be positive")
    if max_ranges is not None and (type(max_ranges) is not int or max_ranges < 0):
        raise ValueError("max_ranges must be a nonnegative integer")

    def check_cancelled():
        if cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("RTL planning canceled")

    check_cancelled()
    semantic_spans = tuple(sorted(semantic_spans))
    prior_end = 0
    for start, end in semantic_spans:
        if (type(start) is not int or type(end) is not int or start < prior_end
                or end <= start or end > source.stamp[2]):
            raise ValueError("invalid or overlapping semantic spans")
        prior_end = end
    slices = _ContextSliceBuilder(artifact_id, range_prefix)
    total = 0
    with source.path.open("rb") as stream:
        source.check(stream)
        size = source.stamp[2]
        index = 0
        current_line = 1
        def segments():
            cursor = 0
            for semantic_start, semantic_end in semantic_spans:
                if cursor < semantic_start:
                    yield cursor, semantic_start, False
                yield semantic_start, semantic_end, True
                cursor = semantic_end
            if cursor < size:
                yield cursor, size, False

        def add_slice(start, end, payload):
            nonlocal total, index, current_line
            check_cancelled()
            if max_ranges is not None and index >= max_ranges:
                raise ValueError("RTL plan range limit exceeded; select fewer files or increase maxSliceBytes")
            if len(payload) != end-start:
                raise ValueError("source changed while slicing")
            range_id = f"{range_prefix}-{index:08d}"
            newline_count = payload.count(b"\n")
            last_line = current_line + newline_count
            slices.append(ContextSlice(artifact_id, range_id, start, end,
                                       sha256(payload).hexdigest(), current_line, last_line, _json_text_bytes(payload)))
            index += 1
            total += len(payload)
            current_line += newline_count

        for segment_start, segment_end, _ in segments():
            pos = segment_start
            stalled = False
            stream.seek(segment_start)
            carry = b""
            while pos < segment_end and (max_total_bytes is None or total < max_total_bytes):
                check_cancelled()
                remaining = None if max_total_bytes is None else max_total_bytes - total
                budget = max_slice_bytes if remaining is None else min(max_slice_bytes, remaining)
                # Read up to three lookahead bytes once. Carry them into the
                # next window so sequential files do not require per-slice seeks.
                wanted = min(size - pos, segment_end - pos + 3, budget + 3)
                needed = wanted - len(carry)
                data = carry + stream.read(needed)
                if len(data) != wanted:
                    raise ValueError("source changed while slicing")
                if pos == segment_start and pos and data and data[0] & 0xC0 == 0x80:
                    raise ValueError("semantic boundary splits a UTF-8 character")
                count = min(budget, segment_end - pos, len(data))
                while 0 < count < len(data) and data[count] & 0xC0 == 0x80:
                    count -= 1
                if prefer_line_breaks and count < segment_end - pos:
                    # Preserve complete RTL lines when a nearby boundary exists.
                    # Oversized physical lines still split at a UTF-8 boundary.
                    newline = data.rfind(b"\n", 0, count)
                    paragraph_end = 0
                    if prefer_paragraph_breaks:
                        for boundary in re.finditer(rb"\r?\n[ \t]*\r?\n", data[:count]):
                            paragraph_end = boundary.end()
                    if paragraph_end >= count // 2 and paragraph_end:
                        count = paragraph_end
                    elif newline >= count // 2:
                        count = newline + 1
                    elif count > 1 and data[count-1:count+1] == b"\r\n":
                        count -= 1
                if not count:
                    if segment_end - pos <= budget and segment_end < size:
                        raise ValueError("semantic boundary splits a UTF-8 character")
                    if remaining is not None and remaining <= max_slice_bytes:
                        stalled = True
                        break
                    raise ValueError("unable to advance source slice")
                end = pos + count
                add_slice(pos, end, data[:count])
                carry = data[count:]
                pos = end
            if max_total_bytes is not None and total >= max_total_bytes:
                break
            if stalled:
                break
        source.check(stream)
    check_cancelled()
    return ContextSliceSet(slices.finish(), size, total, total == size, strategy)


def rtl_context_slices(artifact_id, source, ast_index, *, max_slice_bytes=256 * 1024,
                       max_total_bytes=None, range_prefix="RTL", cancel_event=None, max_ranges=None):
    """Prefer complete AST module spans; split only modules larger than provider windows.

    The AST index is supplied by Core so indexing is not repeated during browsing.
    Non-module file regions are still included as bounded windows for package/import
    and compilation context. When AST is partial/unavailable, coverage is explicit and
    the returned strategy identifies the fixed-window fallback.
    """
    spans = ()
    strategy = "fixed_byte_fallback"
    if ast_index is not None and str(getattr(ast_index, "parseLevel", "")).startswith("L1"):
        raw_spans = sorted(((node["startByte"], node["endByte"]) for node in ast_index.nodes
                            if node.get("locator", {}).get("nodeKind") == "ModuleDeclaration"),
                           key=lambda item: (item[0], -item[1]))
        selected = []
        for start, end in raw_spans:
            if selected and start >= selected[-1][0] and end <= selected[-1][1]:
                continue
            if selected and start < selected[-1][1]:
                raise ValueError("overlapping non-nested AST module spans")
            selected.append((start, end))
        spans = tuple(selected)
        if spans:
            strategy = "ast_module_hybrid"
    return source_context_slices(artifact_id, source, max_slice_bytes=max_slice_bytes,
                                 max_total_bytes=max_total_bytes, range_prefix=range_prefix,
                                 semantic_spans=spans, strategy=strategy, cancel_event=cancel_event,
                                 max_ranges=max_ranges, prefer_line_breaks=True)


def _ordered_rtl_boundaries(units, cancel_event=None):
    """Check cancellation while collecting and consuming sorted module boundaries."""
    boundaries, count = [], 0
    for ranges in units.values():
        for start, end, _, _ in ranges:
            if count % 1024 == 0 and cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("RTL boundary sorting canceled")
            boundaries.append((start, end))
            count += 1
    # Python's native sort is substantially faster than merging Python
    # iterators. Check cancellation on both sides of the native sort.
    if cancel_event is not None and cancel_event.is_set():
        raise source_index.IndexCancelled("RTL boundary sorting canceled")
    boundaries.sort()
    for position, boundary in enumerate(boundaries):
        if position % 1024 == 0 and cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("RTL boundary sorting canceled")
        yield boundary


def rtl_unit_context_slices(artifact_id, source, units, *, max_slice_bytes=256 * 1024,
                            range_prefix="RTL", cancel_event=None, max_ranges=None):
    """Partition large RTL by indexed module boundaries without constructing an AST."""
    spans = []
    for start, end in _ordered_rtl_boundaries(units, cancel_event):
        if spans and start < spans[-1][1]:
            raise ValueError("overlapping RTL module boundaries")
        # Pack adjacent small modules and their intervening text together.
        # Otherwise a file with many tiny modules creates one request slice
        # per module and an oversized provider envelope.
        if spans and end - spans[-1][0] <= max_slice_bytes:
            spans[-1] = (spans[-1][0], end)
        else:
            spans.append((start, end))
    return source_context_slices(artifact_id, source, max_slice_bytes=max_slice_bytes,
        range_prefix=range_prefix, semantic_spans=spans, cancel_event=cancel_event, max_ranges=max_ranges,
        strategy="lexical_module_packed" if spans else "fixed_byte_fallback", prefer_line_breaks=True)


def rtl_search_words(requirements):
    words = set()
    def collect(value):
        if isinstance(value, str):
            words.update(re.findall(r"[A-Za-z_$][A-Za-z0-9_$]*", value))
        elif isinstance(value, dict):
            for item in value.values():
                collect(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                collect(item)
    for requirement in requirements:
        for field in ("title", "statement", "condition", "acceptance"):
            collect(requirement.get(field))
    prose_words = {"the", "and", "for", "with", "from", "that", "this", "when", "then", "must", "shall",
                   "true", "false", "not", "are", "can", "will", "into", "each", "only"}
    return {word for word in words if 3 <= len(word) <= 128 and word.lower() not in prose_words}


_RTL_IDENTIFIER = re.compile(rb"[A-Za-z_$][A-Za-z0-9_$]*")


def _source_ordered_slices(slices):
    """Reuse source-ordered task references without copying their objects."""
    if isinstance(slices, _PackedContextSlices) and slices._ordered:
        return slices
    previous = -1
    for item in slices:
        if item.start_byte < previous:
            return sorted(slices, key=attrgetter("start_byte"))
        previous = item.start_byte
    return slices


def _range_coordinate_digest(slices):
    import struct
    digest = sha256()
    ordered = _source_ordered_slices(slices)
    if isinstance(ordered, _PackedContextSlices):
        for start, end in zip(ordered._fields[0], ordered._fields[1]):
            digest.update(struct.pack(">QQ", start, end))
    else:
        for item in ordered:
            digest.update(struct.pack(">QQ", item.start_byte, item.end_byte))
    return digest.digest()


_rtl_search_lock = Lock()
_rtl_search_pending = {}


def large_rtl_search_hints(root, source, slices, words, cancel_event=None, *, coordinate_digest=None):
    """Share concurrent lexical scans without sharing caller cancellation."""
    if not words or not slices:
        return ()
    if cancel_event is not None and cancel_event.is_set():
        raise source_index.IndexCancelled("RTL search canceled")
    coordinates = coordinate_digest if coordinate_digest is not None else _range_coordinate_digest(slices)
    key = (ref(source), coordinates, frozenset(words))
    while True:
        if cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("RTL search canceled")
        with _rtl_search_lock:
            pending = _rtl_search_pending.get(key)
            owner = pending is None
            if owner:
                pending = _rtl_search_pending[key] = Future()
        if owner:
            break
        try:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise source_index.IndexCancelled("RTL search canceled")
                try:
                    result = pending.result(timeout=0.1)
                    break
                except FutureTimeout:
                    if pending.done():
                        result = pending.result()
                        break
            with source.path.open("rb") as stream:
                source.check(stream)
            return result
        except source_index.IndexCancelled:
            if cancel_event is not None and cancel_event.is_set():
                raise
            # The owner canceled. Retry for this still-active caller.
    try:
        result = _large_rtl_search_hints(root, source, slices, words, cancel_event,
                                         coordinate_digest=coordinates)
    except BaseException as exc:
        with _rtl_search_lock:
            _rtl_search_pending.pop(key, None)
            pending.set_exception(exc)
        raise
    with _rtl_search_lock:
        _rtl_search_pending.pop(key, None)
        pending.set_result(result)
    return result


def _large_rtl_search_hints(root, source, slices, words, cancel_event=None, *, coordinate_digest=None):
    """Find lexical matches in bounded blocks, retaining one hint per window."""
    import sqlite3
    from contextlib import closing
    if not words or not slices:
        return ()
    if cancel_event is not None and cancel_event.is_set():
        raise source_index.IndexCancelled("RTL search canceled")
    key_hash = sha256(b"rtl-lex-v3\0" + source.hash.encode())
    key_hash.update(json.dumps(sorted(words), separators=(",", ":")).encode())
    key_hash.update(coordinate_digest if coordinate_digest is not None else _range_coordinate_digest(slices))
    key = key_hash.hexdigest()
    database = None
    if root is not None:
        try:
            database = source_index.cache_dir(root) / "rtl-partitions-v1.sqlite"
            with closing(sqlite3.connect(database, timeout=2)) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS lexical_hints_v1 "
                           "(key TEXT PRIMARY KEY, data BLOB, checksum TEXT)")
                row = db.execute("SELECT data,checksum FROM lexical_hints_v1 "
                                 "WHERE key=? AND length(data)<=?", (key, _RTL_HINT_BYTES)).fetchone()
                if row and sha256(key.encode() + row[0]).hexdigest() == row[1]:
                    result = json.loads(row[0])
                    if isinstance(result, list) and all(
                        isinstance(n, str) and n in words and type(a) is int and type(b) is int
                        and 0 <= a < b <= source.stamp[2] for n, a, b in result
                    ):
                        with source.path.open("rb") as stream:
                            source.check(stream)
                        return result
        except (OSError, ValueError, TypeError, sqlite3.Error):
            database = None
    refs = _source_ordered_slices(slices)
    # Store offsets as packed integers rather than one Python object per
    # window. Source-ordered references are already retained by the task.
    starts = array("Q", (r.start_byte for r in refs))
    wanted = {word.encode("ascii"): word for word in words}
    if len(wanted) <= 128:
        alternatives = b"|".join(re.escape(word) for word in sorted(wanted, key=lambda w: (-len(w), w)))
        # Literal alternatives let the regex engine skip unrelated bytes.
        matcher = re.compile(rb"(?:" + alternatives + rb")")
    else:
        # Large alternations with common prefixes can spend most of the scan
        # retrying alternatives. Tokenize once and use the hash lookup instead.
        matcher = _RTL_IDENTIFIER
    identifier_bytes = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_$"
    found, seen, examined = [], {}, {}
    tail, total, processed = b"", 0, 0
    with source.path.open("rb") as stream:
        source.check(stream)
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("RTL search canceled")
            # Seek over unselected source regions. Keep one preceding byte
            # and 130 trailing bytes for identifier boundary validation.
            current = bisect_right(starts, processed) - 1
            if current < 0 or processed >= refs[current].end_byte:
                following = current + 1
                if following >= len(refs):
                    break
                offset = refs[following].start_byte
                stream.seek(max(0, offset - 1))
                tail = stream.read(1) if offset else b""
                total = processed = offset
                current = following
            read_size = min(256 * 1024, refs[current].end_byte + 130 - total)
            chunk = stream.read(max(1, read_size))
            base = total - len(tail)
            data = tail + chunk
            total += len(chunk)
            # Keep enough bytes for a 128-byte identifier and its boundary.
            safe_end = total if not chunk else max(processed, total - 130)
            position = max(0, processed - base)
            jump_to, finished = None, False
            while position < len(data):
                match = matcher.search(data, position)
                if match is None:
                    break
                position = match.end()
                start, end = base + match.start(), base + match.end()
                if start >= safe_end:
                    break
                if start < processed:
                    continue
                if (
                    (match.start() > 0 and data[match.start() - 1] in identifier_bytes)
                    or (match.end() < len(data) and data[match.end()] in identifier_bytes)
                ):
                    continue
                name = wanted.get(match.group())
                if name is None:
                    continue
                index = bisect_right(starts, start) - 1
                if index >= 0 and start < refs[index].end_byte:
                    names = seen.setdefault(index, set())
                    examined[index] = examined.get(index, 0) + 1
                    if name not in names:
                        found.append((name, start, end))
                        names.add(name)
                    if len(found) >= _RTL_HINT_COUNT:
                        break
                    # Bound work for a window containing a very common word.
                    if len(names) >= min(8, len(wanted)) or examined[index] >= 256:
                        if index + 1 < len(starts):
                            following = starts[index + 1]
                            if following >= total:
                                jump_to = following
                                break
                            position = max(position, following - base)
                        else:
                            finished = True
                            break
            if finished:
                break
            if jump_to is not None:
                # No further match in the saturated window can be retained.
                # Keep the preceding byte for identifier-boundary validation.
                stream.seek(jump_to - 1)
                tail = stream.read(1)
                total = processed = jump_to
                continue
            processed = safe_end
            if not chunk or len(found) >= _RTL_HINT_COUNT:
                break
            tail = data[-131:]
        source.check(stream)
    if database is not None:
        encoded = json.dumps(found, separators=(",", ":")).encode()
        if len(encoded) <= _RTL_HINT_BYTES:
            try:
                with closing(sqlite3.connect(database, timeout=2)) as db, db:
                    db.execute("INSERT OR REPLACE INTO lexical_hints_v1 VALUES(?,?,?)",
                               (key, encoded, sha256(key.encode() + encoded).hexdigest()))
                    db.execute("DELETE FROM lexical_hints_v1 WHERE key NOT IN "
                               "(SELECT key FROM lexical_hints_v1 ORDER BY rowid DESC LIMIT 8)")
            except sqlite3.Error:
                pass
    return found


def _unused_rtl_declarations(raw, seeds):
    """Prove seeds occur only as simple uninitialized net declarations.

    Anything outside this narrow syntax still goes through the SV parser.
    Strip line comments only when block comments and preprocessing are absent.
    Quotes or escapes in the remaining text force the normal parser.
    """
    if not seeds or len(seeds) > 64 or b'`' in raw or b'/*' in raw:
        return False
    raw = re.sub(rb"//[^\r\n]*", b"", raw)
    if b'"' in raw or b'\\' in raw:
        return False
    names = {name.encode("ascii") for name in seeds}
    missing = names.copy()
    for match in re.finditer(
            rb"(?m)^[ \t]*(?:wire|logic|reg)[ \t]+([A-Za-z_$][A-Za-z0-9_$]*)[ \t]*;[ \t]*(?://[^\r\n]*)?\r?$", raw):
        missing.discard(match.group(1))
        if not missing:
            break
    if missing:
        return False
    alternatives = b"|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    occurrences = re.compile(rb"(?<![A-Za-z0-9_$])(?:" + alternatives + rb")(?![A-Za-z0-9_$])")
    seen = set()
    for match in occurrences.finditer(raw):
        name = match.group()
        if name in seen:
            return False
        seen.add(name)
    return seen == names


def selected_module_dependency_hints(root, source, modules, lexical, words, cancel_event=None):
    """Expand lexical hits within a bounded number of syntax-parsed modules."""
    if not modules or not lexical or not words:
        return ()
    from sv_adapter import MAX_BYTES, parse_module
    if cancel_event is not None and cancel_event.is_set():
        raise source_index.IndexCancelled("RTL dependency search canceled")
    import sqlite3
    from contextlib import closing
    key = None
    database = None
    if root is not None:
        # Read the installed version without loading the native parser.
        # Most generated units have no seed dependencies to parse.
        try:
            from importlib.metadata import version, PackageNotFoundError
            parser_version = version("pyslang")
        except PackageNotFoundError:
            try:
                import pyslang
            except ImportError:
                return ()
            parser_version = pyslang.__version__
        key = sha256(json.dumps(["rtl-dependencies-v3", parser_version, source.hash,
                                 sorted(modules), list(lexical), sorted(words)],
                                separators=(",", ":")).encode()).hexdigest()
        try:
            database = source_index.cache_dir(root) / "rtl-partitions-v1.sqlite"
            with closing(sqlite3.connect(database, timeout=2)) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS dependency_hints_v1 "
                           "(key TEXT PRIMARY KEY, data BLOB, checksum TEXT)")
                row = db.execute("SELECT data,checksum FROM dependency_hints_v1 "
                                 "WHERE key=? AND length(data)<=?", (key, _RTL_HINT_BYTES)).fetchone()
                if row and sha256(key.encode() + row[0]).hexdigest() == row[1]:
                    cached = json.loads(row[0])
                    if isinstance(cached, list) and all(
                        isinstance(n, str) and n in words and type(a) is int and type(b) is int
                        and 0 <= a < b <= source.stamp[2] for n, a, b in cached
                    ):
                        with source.path.open("rb") as stream:
                            source.check(stream)
                        return cached
        except (OSError, ValueError, TypeError, sqlite3.Error):
            database = None
    units = sorted((start, end, name) for name, start, end in modules if start < end)
    starts = [start for start, _, _ in units]
    selected = {}
    for word, start, end in lexical:
        index = bisect_right(starts, start) - 1
        if index < 0:
            continue
        lo, hi, name = units[index]
        if start < hi and hi - lo <= MAX_BYTES:
            selected.setdefault((lo, hi, name), set()).add(word)
    result, budget = [], 16 * 1024**2
    # Spend the bounded parse budget on modules matching the most distinct
    # requirement terms. Source order alone favors unrelated early modules.
    ranked = sorted(selected.items(), key=lambda item: (-len(item[1]), item[0][1] - item[0][0], item[0][0]))
    for (lo, hi, name), seeds in ranked[:4]:
        if cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("RTL dependency search canceled")
        if hi - lo > budget:
            continue
        budget -= hi - lo
        # A generated unit may contain a declaration with no uses among
        # millions of unrelated assignments. Such a seed cannot enter the
        # assignment dependency graph. Avoid constructing an entire AST.
        with source.path.open("rb") as stream:
            source.check(stream)
            stream.seek(lo)
            raw = stream.read(hi - lo)
            source.check(stream)
        if len(raw) != hi - lo:
            raise ValueError("source changed during RTL dependency search")
        if cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("RTL dependency search canceled")
        if _unused_rtl_declarations(raw, seeds):
            continue
        del raw
        line, column = source.coordinate_at_byte(lo)
        index = parse_module(source, name, unit_ranges=[(lo, hi, line, column)], cancel=cancel_event)
        if index.parseLevel != "L1-selective":
            continue
        reads = {}
        from itertools import chain
        for signal, start, end in chain(index.assignment_reads, index.assignment_controls):
            reads.setdefault((start, end), set()).add(signal)
        assignments = []
        for node in index.nodes:
            locator = node["locator"]
            if locator["nodeKind"] not in ("AssignmentExpression", "NonblockingAssignmentExpression"):
                continue
            span = (node["startByte"], node["endByte"])
            lhs = locator["symbol"].rsplit(".", 1)[-1]
            assignments.append((lhs, reads.get(span, set()), span))
        frontier = set(sorted(seeds)[:64])
        visited = set(frontier)
        seed_label = min(frontier)
        for _ in range(2):
            following = set()
            for position, (lhs, rhs, (start, end)) in enumerate(assignments):
                if position % 1024 == 0 and cancel_event is not None and cancel_event.is_set():
                    raise source_index.IndexCancelled("RTL dependency search canceled")
                matched = frontier.intersection(rhs | {lhs})
                if not matched:
                    continue
                result.append((seed_label, start, end))
                following.update(sorted(rhs | {lhs})[:64])
                if len(following) > 128:
                    following = set(sorted(following)[:64])
                if len(result) >= 4096:
                    break
            if len(result) >= 4096:
                break
            frontier = set(sorted(following - visited)[:64])
            visited.update(frontier)
            if not frontier:
                break
    if database is not None:
        encoded = json.dumps(result, separators=(",", ":")).encode()
        if len(encoded) <= _RTL_HINT_BYTES:
            try:
                with closing(sqlite3.connect(database, timeout=2)) as db, db:
                    db.execute("INSERT OR REPLACE INTO dependency_hints_v1 VALUES(?,?,?)",
                               (key, encoded, sha256(key.encode() + encoded).hexdigest()))
                    db.execute("DELETE FROM dependency_hints_v1 WHERE key NOT IN "
                               "(SELECT key FROM dependency_hints_v1 ORDER BY rowid DESC LIMIT 8)")
            except sqlite3.Error:
                pass
    return result


def approved_rtl_spans(model, requirement_ids, artifact_ids, cancel_event=None):
    """Use current approved links as search hints without excluding other RTL."""
    wanted, artifacts = set(requirement_ids), set(artifact_ids)
    with _rtl_trace_index_lock:
        index = getattr(model, "_approved_rtl_trace_index", None)
        if index is None:
            index = {}
            for position, trace in enumerate(getattr(model, "by_kind", {}).get("Trace", ())):
                if position % 1024 == 0 and cancel_event is not None and cancel_event.is_set():
                    raise source_index.IndexCancelled("RTL planning canceled")
                if (trace.get("relation") == "implemented_by" and trace["id"] in model.valid_traces
                        and model.reviews.get(trace["id"], {}).get("decision") == "approved"):
                    index.setdefault(trace["from"]["id"], []).append(trace)
            model._approved_rtl_trace_index = index
    pending = {}
    for requirement in wanted:
        for trace in index.get(requirement, ()):
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("RTL planning canceled")
            artifact = trace["to"]["id"]
            if artifact not in artifacts:
                continue
            for ref in trace.get("anchors", ()):
                aid = ref["anchorId"]
                anchor = model.records.get(aid, {})
                span = model.anchor_spans.get(aid)
                if aid not in model.resolved or anchor.get("artifact") != artifact or not span:
                    continue
                pending.setdefault(artifact, {})[aid] = span
    spans = {}
    for artifact, anchors in pending.items():
        with source_index.ValidationReader(model.sources[artifact]) as reader:
            for span in anchors.values():
                if cancel_event is not None and cancel_event.is_set():
                    raise source_index.IndexCancelled("RTL planning canceled")
                try:
                    start = reader.byte_offset(span["startLine"], span["startColumn"])
                    end = reader.byte_offset(span["endLine"], span["endColumn"])
                except (KeyError, ValueError, OSError):
                    continue
                if start < end:
                    spans.setdefault(artifact, []).append((start, end))
    return spans


class _SliceView(Sequence):
    __slots__ = ()

    def __eq__(self, other):
        if self is other:
            return True
        if not isinstance(other, Sequence):
            return NotImplemented
        return len(self) == len(other) and all(a == b for a, b in zip(self, other))

    def __hash__(self):
        # Match tuple hashing when a caller explicitly requests a hash.
        return hash(tuple(self))


class _PackedContextSlices(_SliceView):
    """Read-only range sequence backed by integer columns and binary digests."""

    __slots__ = ("_artifact", "_prefix", "_fields", "_digests", "_ordered")

    def __init__(self, artifact, prefix, fields, digests):
        self._artifact, self._prefix = artifact, prefix
        self._fields = tuple(memoryview(field.tobytes()).cast("Q") for field in fields)
        self._digests = bytes(digests)
        from itertools import pairwise
        self._ordered = all(a <= b for a, b in pairwise(self._fields[0]))

    def identity_rows(self):
        artifact, prefix, digests = self._artifact, self._prefix, self._digests
        for i, (start, end, first, last) in enumerate(zip(*self._fields[:4])):
            digest = digests[i * 32:(i + 1) * 32].hex()
            identity = (f'{{"artifactId":"{artifact}","digest":"{digest}",'
                        f'"endByte":{end},"endLine":{last},"rangeId":"{prefix}-{i:08d}",'
                        f'"startByte":{start},"startLine":{first}}}').encode("ascii")
            yield identity, end - start

    def identity_at(self, i):
        start, end, first, last = (field[i] for field in self._fields[:4])
        digest = self._digests[i * 32:(i + 1) * 32].hex()
        identity = (f'{{"artifactId":"{self._artifact}","digest":"{digest}",'
                    f'"endByte":{end},"endLine":{last},"rangeId":"{self._prefix}-{i:08d}",'
                    f'"startByte":{start},"startLine":{first}}}').encode("ascii")
        return identity, end - start

    def planning_rows(self):
        for i, (start, end, first, last, text_bytes) in enumerate(zip(*self._fields)):
            range_id = f"{self._prefix}-{i:08d}"
            yield (self._artifact, range_id, end - start,
                   _planning_bytes(self._artifact, range_id, start, end, first, last, text_bytes))

    def __len__(self):
        return len(self._digests) // 32

    def __getitem__(self, index):
        if isinstance(index, slice):
            return tuple(self[i] for i in range(*index.indices(len(self))))
        index = integer_index(index)
        if index < 0:
            index += len(self)
        if not 0 <= index < len(self):
            raise IndexError(index)
        start, end, first, last, size = (field[index] for field in self._fields)
        digest = self._digests[index * 32:(index + 1) * 32].hex()
        # Every field was validated when the partition was built. Avoid
        # repeating regex validation on each traversal of a million ranges.
        result = object.__new__(ContextSlice)
        object.__setattr__(result, "artifact_id", self._artifact)
        object.__setattr__(result, "range_id", f"{self._prefix}-{index:08d}")
        object.__setattr__(result, "start_byte", start)
        object.__setattr__(result, "end_byte", end)
        object.__setattr__(result, "digest", digest)
        object.__setattr__(result, "start_line", first)
        object.__setattr__(result, "end_line", last)
        object.__setattr__(result, "json_text_bytes", size)
        return result


class _ConcatenatedSlices(_SliceView):
    """Join file partitions without copying their range objects."""
    __slots__ = ("_parts", "_ends")

    def __init__(self, parts):
        self._parts = tuple(parts)
        ends, total = [], 0
        for part in self._parts:
            total += len(part)
            ends.append(total)
        self._ends = tuple(ends)

    def __len__(self):
        return self._ends[-1] if self._ends else 0

    def __getitem__(self, index):
        if isinstance(index, slice):
            return tuple(self[i] for i in range(*index.indices(len(self))))
        index = integer_index(index)
        if index < 0:
            index += len(self)
        if not 0 <= index < len(self):
            raise IndexError(index)
        part = bisect_right(self._ends, index)
        return self._parts[part][index - (self._ends[part - 1] if part else 0)]

    def __iter__(self):
        return chain.from_iterable(self._parts)


class _OrderedSliceView(_SliceView):
    """Stable priority order over source slices, retaining only integer positions."""
    __slots__ = ("_slices", "_positions")

    def __init__(self, slices, positions):
        self._slices, self._positions = slices, positions

    def __len__(self):
        return len(self._positions)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return tuple(self._slices[self._positions[i]] for i in range(*index.indices(len(self))))
        return self._slices[self._positions[integer_index(index)]]

    def __iter__(self):
        return (self._slices[position] for position in self._positions)


def prioritize_rtl_slices(model, slices, requirements, cancel_event=None, hints=None, known_spans=None):
    """Order likely relevant windows first using existing symbols, retaining all windows."""
    words = rtl_search_words(requirements)
    if len(slices) >= 4096 and not words and not known_spans:
        if cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("RTL planning canceled")
        return slices
    spans = {}
    def prepare_artifact(artifact):
        if cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("RTL planning canceled")
        matches = []
        for name, start, end in (hints or {}).get(artifact, ()):
            if name in words:
                matches.append((start, end))
        index = None if hints is not None and artifact in hints else getattr(model, "sv_indexes", {}).get(artifact)
        for position, node in enumerate(getattr(index, "nodes", ())):
            if position % 1024 == 0 and cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("RTL planning canceled")
            symbol = node.get("locator", {}).get("symbol", "").rsplit(".", 1)[-1]
            if symbol in words and node["startByte"] < node["endByte"]:
                matches.append((node["startByte"], node["endByte"]))
        units_by_name = {} if hints is not None and artifact in hints else getattr(model, "sv_unit_ranges", {}).get(artifact, {})
        for name, units in units_by_name.items():
            if name in words:
                matches.extend((start, end) for start, end, _, _ in units)
        merged = []
        for start, end in sorted(matches):
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            else:
                merged.append((start, end))
        spans[artifact] = ([start for start, _ in merged], merged)
    known = {}
    for artifact, spans_for_artifact in (known_spans or {}).items():
        merged = []
        for start, end in sorted(spans_for_artifact):
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            else:
                merged.append((start, end))
        known[artifact] = ([a for a, _ in merged], merged)
    # Large plans keep positions instead of retaining every ContextSlice
    # produced by a lazy source. A million positions occupy about 4 MiB.
    compact = len(slices) >= 4096
    linked, preferred, remainder = (array('I') for _ in range(3)) if compact else ([], [], [])
    for position, ref in enumerate(slices):
        if position % 1024 == 0 and cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("RTL planning canceled")
        if ref.artifact_id not in spans:
            prepare_artifact(ref.artifact_id)
        starts, ranges = spans[ref.artifact_id]
        index = bisect_left(starts, ref.end_byte) - 1
        linked_starts, linked_ranges = known.get(ref.artifact_id, ((), ()))
        linked_index = bisect_left(linked_starts, ref.end_byte) - 1
        value = position if compact else ref
        if linked_index >= 0 and linked_ranges[linked_index][1] > ref.start_byte:
            linked.append(value)
        elif index >= 0 and ranges[index][1] > ref.start_byte:
            preferred.append(value)
        else:
            remainder.append(value)
    if compact:
        if sum(bool(bucket) for bucket in (linked, preferred, remainder)) <= 1:
            return slices
        # Extend in place to avoid a second full-size positions array.
        linked.extend(preferred)
        linked.extend(remainder)
        return _OrderedSliceView(slices, linked)
    return tuple(chain(linked, preferred, remainder))


def rtl_symbol_hints(root, source, units=None):
    """Persist bounded lexical module hints; cache failures never affect coverage."""
    import sqlite3
    from contextlib import closing
    limit = _RTL_HINT_BYTES
    try:
        database = source_index.cache_dir(root) / "rtl-partitions-v1.sqlite"
        with closing(sqlite3.connect(database, timeout=2)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS symbol_hints_v3 (hash TEXT PRIMARY KEY, data BLOB, checksum TEXT)")
            if units is not None:
                entries = []
                encoded_bytes = 2
                full = False
                for name, ranges in units.items():
                    if len(name) > 256:
                        continue
                    for start, end, _, _ in ranges:
                        if not 0 <= start < end <= source.stamp[2]:
                            continue
                        entry = (name, start, end)
                        size = len(json.dumps(entry, separators=(",", ":"))) + bool(entries)
                        if len(entries) >= _RTL_HINT_COUNT or encoded_bytes + size > limit:
                            full = True
                            break
                        entries.append(entry)
                        encoded_bytes += size
                    if full:
                        break
                data = json.dumps(entries, separators=(",", ":")).encode()
                if len(data) <= limit:
                    checksum = sha256(source.hash.encode() + data).hexdigest()
                    db.execute("INSERT OR REPLACE INTO symbol_hints_v3 VALUES(?,?,?)", (source.hash, data, checksum))
                    db.execute("DELETE FROM symbol_hints_v3 WHERE hash NOT IN "
                               "(SELECT hash FROM symbol_hints_v3 ORDER BY rowid DESC LIMIT 8)")
                return entries
            row = db.execute("SELECT data,checksum FROM symbol_hints_v3 WHERE hash=? AND length(data)<=?",
                             (source.hash, limit)).fetchone()
            if not row or sha256(source.hash.encode() + row[0]).hexdigest() != row[1]:
                return ()
            entries = json.loads(row[0])
            if not isinstance(entries, list) or len(entries) > _RTL_HINT_COUNT:
                return ()
            if any(not isinstance(n, str) or len(n) > 256 or type(a) is not int or type(b) is not int
                   or not 0 <= a < b <= source.stamp[2] for n, a, b in entries):
                return ()
            return entries
    except (OSError, ValueError, TypeError, sqlite3.Error):
        return ()


def _bounded_rtl_scans(jobs, scan, stop):
    """Yield ordered file scans with bounded lookahead and retained results."""
    if not jobs:
        return
    results = {}
    with ThreadPoolExecutor(max_workers=min(4, len(jobs)), thread_name_prefix="sael-rtl-scan") as pool:
        pending, submitted, consumed = {}, 0, 0
        try:
            while consumed < len(jobs):
                while len(pending) < 4 and submitted < min(len(jobs), consumed + 8):
                    pending[pool.submit(scan, jobs[submitted])] = submitted
                    submitted += 1
                done, _ = wait(pending, return_when=FIRST_COMPLETED)
                for future in done:
                    index = pending.pop(future)
                    results[index] = future.result()
                while consumed in results:
                    result = results.pop(consumed)
                    consumed += 1
                    yield result
        except BaseException:
            stop.set()
            for future in pending:
                future.cancel()
            raise


def _rtl_planning_units(model, artifact_id, cancel_event=None):
    """Reuse the model's single-flight index without caching failed scans."""
    indexed = getattr(model, "sv_units", None)
    if indexed is not None:
        return indexed(artifact_id, cancel_event)
    # Lightweight model adapters used by offline planning may supply only ranges.
    from sv_adapter import module_units
    units = model.sv_unit_ranges.get(artifact_id)
    if units is None:
        units = module_units(model.sources[artifact_id], cancel_event=cancel_event)
        model.sv_unit_ranges[artifact_id] = units
    return units


def prepare_rtl_task(model, artifact_id, task_id, requirement_ids, *, sensitivity="internal",
                     external_allowed=False, max_slice_bytes=256 * 1024, cancel_event=None):
    """Build a version-bound single- or multi-source RTL request from Core.

    Reuses the model's source offset index and SV AST cache. If needed, it parses
    each selected registered source once and stores that index on the model. A
    multi-source request keeps file identity on every range for cross-file RTL
    analysis without concatenating complete source files in memory.
    """
    artifact_ids = [artifact_id] if isinstance(artifact_id, str) else list(artifact_id)
    if type(max_slice_bytes) is not int or max_slice_bytes < 1:
        raise ValueError("max_slice_bytes must be positive")
    if not 1 <= len(artifact_ids) <= 64 or len(set(artifact_ids)) != len(artifact_ids):
        raise ValueError("RTL task requires 1..64 unique artifact IDs")
    artifacts = []
    for selected_id in artifact_ids:
        record = model.records.get(selected_id)
        if (not record or record.get("kind") != "Artifact" or record.get("artifactKind") != "rtl"
                or selected_id not in model.sources):
            raise ValueError("every target must be a registered RTL source in this snapshot")
        artifacts.append(record)
    minimum_ranges = sum((model.sources[key].stamp[2] + max_slice_bytes - 1) // max_slice_bytes
                         for key in artifact_ids)
    if minimum_ranges > MAX_RTL_PLAN_RANGES:
        raise ValueError("RTL plan range limit exceeded; select fewer files or increase maxSliceBytes")
    with ExitStack() as stack:
        readers, anchor_context = {}, {}
        requirement_context, seen_requirements = [], set()
        context_size = 0
        def encoded_size(value):
            return len(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf8"))
        for requirement_id in requirement_ids:
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("RTL planning canceled")
            if requirement_id in seen_requirements:
                continue
            seen_requirements.add(requirement_id)
            requirement = model.records.get(requirement_id)
            if not requirement or requirement.get("kind") != "Requirement":
                raise ValueError("task context includes an unknown requirement")
            applicable = requirement.get("applicability", {}).get("profiles", [])
            if applicable and model.profile not in applicable:
                raise ValueError("requirement is outside the loaded profile")
            item = {"requirementId": requirement_id,
                    "title": requirement.get("title", ""),
                    "statement": requirement.get("statement", ""),
                    "condition": requirement.get("applicability", {}).get("condition", ""),
                    "acceptance": requirement.get("acceptance", []),
                    "sourceAnchors": []}
            # Reject oversized structured context before scanning any RTL or reading
            # further excerpts. The complete envelope is checked again below.
            context_size += encoded_size(item) + 1
            if context_size > 256 * 1024:
                raise ValueError("requirement and source manifest context exceeds 256 KiB; create smaller tasks")
            for anchor_id in requirement.get("sourceAnchors", []):
                if cancel_event is not None and cancel_event.is_set():
                    raise source_index.IndexCancelled("RTL planning canceled")
                if anchor_id in anchor_context:
                    entry, entry_size = anchor_context[anchor_id]
                    context_size += entry_size
                    if context_size > 256 * 1024:
                        raise ValueError("requirement and source manifest context exceeds 256 KiB; create smaller tasks")
                    item["sourceAnchors"].append(entry)
                    continue
                anchor = model.records.get(anchor_id)
                if not anchor or anchor.get("kind") != "Anchor":
                    continue
                anchor_artifact = anchor.get("artifact")
                source = model.sources.get(anchor_artifact)
                span = model.anchor_spans.get(anchor_id) if anchor_id in model.resolved else None
                excerpt = ""
                truncated = False
                if source is not None and span:
                    try:
                        if anchor_artifact not in readers and len(readers) < 16:
                            readers[anchor_artifact] = stack.enter_context(source_index.ValidationReader(source))
                        excerpt, truncated = _span_excerpt(readers.get(anchor_artifact, source), span)
                    except (OSError, UnicodeError, ValueError):
                        excerpt = ""
                entry = {"anchorId": anchor_id,
                                             "artifactId": anchor_artifact,
                                             "contentHash": model.sources[anchor_artifact].hash
                                             if anchor_artifact in model.sources else None,
                                             "span": span, "excerpt": excerpt,
                                             "excerptTruncated": truncated}
                entry_size = encoded_size(entry) + 1
                anchor_context[anchor_id] = entry, entry_size
                context_size += entry_size
                if context_size > 256 * 1024:
                    raise ValueError("requirement and source manifest context exceeds 256 KiB; create smaller tasks")
                item["sourceAnchors"].append(entry)
            requirement_context.append(item)
    if not requirement_context:
        raise ValueError("RTL link task requires at least one applicable requirement")
    # Reject an impossible envelope before parsing or scanning potentially large
    # RTL files. Strategy names may add bytes later, so this is a lower bound;
    # the exact envelope is still checked after planning.
    minimum_manifest = [{"artifactId": record["id"],
                         "path": record.get("path", record["id"]),
                         "contentHash": model.sources[record["id"]].hash,
                         "sourceBytes": model.sources[record["id"]].stamp[2],
                         "coveredBytes": 0, "strategy": "", "complete": True}
                        for record in artifacts]
    minimum_envelope = {"contextVersion": 1, "projectId": model.config["projectId"],
                        "snapshotId": model.snapshot_id, "profileId": model.profile,
                        "sourceFiles": minimum_manifest, "requirements": requirement_context}
    if encoded_size(minimum_envelope) > 256 * 1024:
        raise ValueError("requirement and source manifest context exceeds 256 KiB; create smaller tasks")
    contexts = []
    priority_hints = {}
    routing_spans = {}
    scan_jobs = []
    search_words = rtl_search_words(requirement_context)
    source_manifest = []
    remaining_ranges = MAX_RTL_PLAN_RANGES
    for record in artifacts:
        if cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("RTL planning canceled")
        selected_id = record["id"]
        source = model.sources[selected_id]
        from sv_adapter import MAX_BYTES
        stream_threshold = min(MAX_BYTES, RTL_STREAM_PLAN_BYTES)
        prefix = "RTL-" + str(len(contexts) + 1)
        # Cache partitions under one canonical prefix. A source can appear at
        # different positions in different multi-file tasks without rescanning it.
        canonical_prefix = "RTL-1"
        def build_context():
            if source.stamp[2] > stream_threshold:
                try:
                    units = _rtl_planning_units(model, selected_id, cancel_event)
                except (ValueError, UnicodeError):
                    # Keep byte coverage without publishing an incomplete index.
                    units = {}
                return rtl_unit_context_slices(selected_id, source, units,
                    max_slice_bytes=max_slice_bytes, range_prefix=canonical_prefix, cancel_event=cancel_event,
                    max_ranges=remaining_ranges)
            ast_index = model.sv_indexes.get(selected_id)
            if ast_index is None:
                ast_index = model.sv_index(selected_id, cancel_event)
            return rtl_context_slices(selected_id, source, ast_index,
                max_slice_bytes=max_slice_bytes, range_prefix=canonical_prefix, cancel_event=cancel_event,
                max_ranges=remaining_ranges)

        def load_or_build():
            root = getattr(model, "root", None)
            if root is None:
                return build_context()
            return _persistent_rtl_context(root, source, selected_id, max_slice_bytes, canonical_prefix, build_context)

        context = _cached_rtl_context(source, selected_id, max_slice_bytes, canonical_prefix, load_or_build,
                                      max_ranges=remaining_ranges, cancel_event=cancel_event)
        if getattr(model, "root", None) is not None:
            hints = rtl_symbol_hints(model.root, source)
            units = model.sv_unit_ranges.get(selected_id)
            ast = model.sv_indexes.get(selected_id)
            # A persisted partition can outlive the in-memory parser index.
            # Rebuild missing hints once so cache hits use the same ordering.
            if not hints and units is None and ast is None:
                if source.stamp[2] > stream_threshold:
                    try:
                        units = _rtl_planning_units(model, selected_id, cancel_event)
                    except (ValueError, UnicodeError):
                        units = {}
                else:
                    ast = model.sv_index(selected_id, cancel_event)
            if not hints and not units and ast is not None:
                units = {}
                for node in getattr(ast, "nodes", ()):
                    name = node.get("locator", {}).get("symbol", "").rsplit(".", 1)[-1]
                    if name:
                        units.setdefault(name, []).append((node["startByte"], node["endByte"], 0, 0))
                for name, start, end in getattr(ast, "assignment_reads", ()):
                    units.setdefault(name, []).append((start, end, 0, 0))
                for name, start, end in getattr(ast, "assignment_controls", ()):
                    units.setdefault(name, []).append((start, end, 0, 0))
            if not hints and units:
                hints = rtl_symbol_hints(model.root, source, units)
            priority_hints[selected_id] = hints
        if source.stamp[2] > stream_threshold:
            module_hints = list(priority_hints.get(selected_id, ()))
            if not module_hints:
                module_hints = [(name, start, end)
                                for name, ranges in model.sv_unit_ranges.get(selected_id, {}).items()
                                for start, end, _, _ in ranges]
            scan_jobs.append((selected_id, source, context, module_hints))
        if len(context.slices) > remaining_ranges:
            raise ValueError("RTL plan range limit exceeded; select fewer files or increase maxSliceBytes")
        remaining_ranges -= len(context.slices)
        if prefix != canonical_prefix:
            # Reordered multi-file tasks reuse the same canonical partition.
            # Cache the task-local projection as well, so repeated plans do
            # not allocate and validate every range again.
            original = context
            context = _cached_rtl_context(source, selected_id, max_slice_bytes, prefix,
                lambda: _rekey_rtl_context(original, canonical_prefix, prefix, cancel_event),
                max_ranges=remaining_ranges, cancel_event=cancel_event)
        contexts.append(context)
        source_manifest.append({"artifactId": selected_id, "path": record.get("path", selected_id),
            "contentHash": source.hash, "sourceBytes": context.source_bytes,
            "coveredBytes": context.covered_bytes, "strategy": context.strategy,
            "complete": context.complete})
    # Independent files can be searched concurrently. Preserve input order
    # when publishing hints, and stop other scans if any worker fails.
    stop_scans = Event()
    class ScanCancellation:
        def is_set(self):
            return stop_scans.is_set() or (cancel_event is not None and cancel_event.is_set())
    scan_cancel = ScanCancellation()
    def scan_file(job):
        selected_id, source, context, module_hints = job
        root = getattr(model, "root", None)
        lexical = large_rtl_search_hints(root, source, context.slices, search_words, scan_cancel,
                                         coordinate_digest=context.coordinate_digest)
        dependencies = selected_module_dependency_hints(root, source, module_hints, lexical,
                                                        search_words, scan_cancel)
        spans = ([(start, end) for name, start, end in module_hints if name in search_words]
                 + [(start, end) for _, start, end in lexical]
                 + [(start, end) for _, start, end in dependencies])
        return selected_id, spans, [*module_hints, *lexical, *dependencies]
    if scan_jobs:
        for selected_id, spans, hints in _bounded_rtl_scans(scan_jobs, scan_file, stop_scans):
            routing_spans[selected_id] = spans
            priority_hints[selected_id] = hints
    if len(contexts) == 1:
        combined = contexts[0]
    else:
        combined = ContextSliceSet(_ConcatenatedSlices(context.slices for context in contexts),
            sum(context.source_bytes for context in contexts),
            sum(context.covered_bytes for context in contexts),
            all(context.complete for context in contexts), "multi_artifact_module_hybrid")
    if not combined.complete:
        raise ValueError("failed to cover every registered RTL source")
    known_spans = approved_rtl_spans(model, seen_requirements, artifact_ids, cancel_event)
    ordered = prioritize_rtl_slices(model, combined.slices, requirement_context, cancel_event,
                                    priority_hints, known_spans)
    routing_indexes = {}
    for selected_id, spans in routing_spans.items():
        spans = sorted([*spans, *known_spans.get(selected_id, ())])
        starts, ends, maximum = [], [], 0
        for start, end in spans:
            maximum = max(maximum, end)
            starts.append(start)
            ends.append(maximum)
        routing_indexes[selected_id] = starts, ends
    # Unknown files remain with Astra. Represent that policy once per file
    # instead of allocating a (file, range) tuple for every source window.
    heavy_artifacts = (frozenset(key for key in artifact_ids if not routing_indexes.get(key, ((), ()))[0])
                       if routing_spans else frozenset())
    def selected_heavy_ranges():
        for position, ref in enumerate(ordered):
            if position % 1024 == 0 and cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("RTL routing canceled")
            if ref.artifact_id in heavy_artifacts:
                continue
            starts, ends = routing_indexes.get(ref.artifact_id, ((), ()))
            index = bisect_left(starts, ref.end_byte) - 1
            # Unknown context stays with Astra. Other windows can be delegated
            # for an independent first pass without dropping any source bytes.
            if not starts or index >= 0 and ends[index] > ref.start_byte:
                yield ref.artifact_id, ref.range_id
    heavy_ranges = compact_heavy_ranges(selected_heavy_ranges()) if routing_spans else None
    combined = replace(combined, slices=ordered)
    preamble = json.dumps({"contextVersion": 1, "projectId": model.config["projectId"],
                           "snapshotId": model.snapshot_id, "profileId": model.profile,
                           "sourceFiles": source_manifest,
                           "requirements": requirement_context}, sort_keys=True,
                          separators=(",", ":"), ensure_ascii=False).encode("utf8")
    if len(preamble) > 256 * 1024:
        raise ValueError("requirement and source manifest context exceeds 256 KiB; create smaller tasks")
    request = TaskRequest(task_id, "propose_rtl_links", model.config["projectId"],
                         model.snapshot_id, model.profile, combined.slices,
                         sensitivity, external_allowed, preamble,
                         heavy_ranges,
                         heavy_artifacts, cancel_event=cancel_event)
    return request, combined


def _pattern_context_index(model, cancel_event=None):
    """Build one profile-specific lookup per immutable model, shared by planning jobs."""
    def check_cancelled():
        if cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("pattern planning canceled")

    while True:
        check_cancelled()
        with _pattern_context_index_lock:
            future = getattr(model, "_pattern_context_index", None)
            owner = future is None
            if owner:
                future = model._pattern_context_index = Future()
        if owner:
            try:
                obligations, patterns = {}, {}
                for index, item in enumerate(model.by_kind.get("VerificationObligation", ())):
                    if index % 1024 == 0:
                        check_cancelled()
                    if item.get("profileId") == model.profile and item.get("applicability") == "applicable":
                        obligations.setdefault(item.get("requirementId"), []).append(item)
                for index, item in enumerate(model.by_kind.get("VerificationPattern", ())):
                    if index % 1024 == 0:
                        check_cancelled()
                    if model.profile in item.get("profiles", ()):
                        for key in dict.fromkeys(item.get("requirements", ())):
                            patterns.setdefault(key, []).append((index, item))
                check_cancelled()
                future.set_result((obligations, patterns))
            except BaseException as error:
                with _pattern_context_index_lock:
                    if getattr(model, "_pattern_context_index", None) is future:
                        del model._pattern_context_index
                future.set_exception(error)
                raise
        try:
            while True:
                check_cancelled()
                try:
                    return future.result(timeout=0.1)
                except FutureTimeout:
                    if future.done():
                        return future.result()
        except source_index.IndexCancelled:
            # A canceled owner must not cancel other callers waiting for the index.
            check_cancelled()


def prepare_pattern_task(model, task_id, requirement_ids, *, sensitivity="internal",
                         external_allowed=False, max_context_bytes=400_000, batch_start=0, cancel_event=None):
    """Build a bounded, snapshot-bound task for verification-pattern candidates."""
    if not isinstance(requirement_ids, (list, tuple)) or not 1 <= len(requirement_ids) <= 32:
        raise ValueError("pattern task requires 1..32 requirement IDs")
    def check_cancelled():
        if cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("pattern planning canceled")
    check_cancelled()
    obligations_by_requirement, existing_by_requirement = _pattern_context_index(model, cancel_event)
    check_cancelled()
    selected = []
    for requirement_id in dict.fromkeys(requirement_ids):
        check_cancelled()
        requirement = model.records.get(requirement_id)
        if not requirement or requirement.get("kind") != "Requirement":
            raise ValueError("task context includes an unknown requirement")
        if model.profile not in requirement.get("applicability", {}).get("profiles", []):
            raise ValueError("requirement is outside the loaded profile")
        acceptance_ids = {item["id"] for item in requirement.get("acceptance", [])}
        obligations = [item for item in obligations_by_requirement.get(requirement_id, ())
                       if item.get("acceptanceId") in acceptance_ids]
        source_anchors = []
        for anchor_id in requirement.get("sourceAnchors", []):
            anchor = model.records.get(anchor_id)
            if not anchor:
                continue
            artifact_id = anchor.get("artifact")
            source = model.sources.get(artifact_id)
            span = model.anchor_spans.get(anchor_id) if anchor_id in model.resolved else None
            excerpt = ""
            truncated = False
            if source is not None and span:
                try:
                    excerpt, truncated = _span_excerpt(source, span)
                except (OSError, UnicodeError, ValueError):
                    excerpt = ""
            source_anchors.append({"anchorId": anchor_id, "artifactId": artifact_id,
                                   "span": span, "excerpt": excerpt, "excerptTruncated": truncated})
        selected.append({"requirementId": requirement_id, "title": requirement.get("title", ""),
                         "statement": requirement.get("statement", ""),
                         "acceptance": requirement.get("acceptance", []),
                         "sourceAnchors": source_anchors,
                         "obligations": [{"obligationId": item["id"],
                                          "acceptanceId": item["acceptanceId"],
                                          "viewpoint": item["viewpoint"],
                                          "condition": item["condition"]}
                                         for item in obligations]})
    if not any(item["obligations"] for item in selected):
        raise ValueError("selected requirements have no applicable verification obligations")
    if not isinstance(max_context_bytes, int) or isinstance(max_context_bytes, bool) or max_context_bytes < 1:
        raise ValueError("invalid pattern context byte limit")
    batches, batch, count = [], [], 0
    for requirement in selected:
        obligations = requirement["obligations"]
        for start in range(0, len(obligations), 50):
            part = obligations[start:start + 50]
            if batch and count + len(part) > 50:
                batches.append(batch)
                batch, count = [], 0
            batch.append(dict(requirement, obligations=part))
            count += len(part)
    if batch:
        batches.append(batch)

    def encode_batch(batch):
        batch_ids = {item["requirementId"] for item in batch}
        relevant = {index: item for key in batch_ids for index, item in existing_by_requirement.get(key, ())}
        context = {"requirements": batch, "existingPatterns": [
            {"id": item["id"], "title": item["title"], "requirements": item["requirements"]}
            for _, item in sorted(relevant.items())]}
        return json.dumps(context, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf8")

    def fit_batch(batch):
        check_cancelled()
        # Split only oversized batches. Preserve every obligation and its
        # requirement context, so cursors remain deterministic for this limit.
        if len(encode_batch(batch)) <= max_context_bytes:
            return [batch]
        count = sum(len(item["obligations"]) for item in batch)
        if count <= 1:
            raise ValueError("single pattern obligation context exceeds configured byte limit")
        midpoint = count // 2
        left, right = [], []
        for item in batch:
            obligations = item["obligations"]
            take = min(midpoint, len(obligations))
            if take:
                left.append(dict(item, obligations=obligations[:take]))
            if take < len(obligations):
                right.append(dict(item, obligations=obligations[take:]))
            midpoint -= take
        return fit_batch(left) + fit_batch(right)

    layout_key = (tuple(item["requirementId"] for item in selected), max_context_bytes)
    with _pattern_context_index_lock:
        layouts = getattr(model, "_pattern_batch_layouts", None)
        if layouts is None:
            layouts = model._pattern_batch_layouts = OrderedDict()
        layout = layouts.get(layout_key)
        if layout is not None:
            layouts.move_to_end(layout_key)
    if layout is None:
        layout = tuple(tuple(sum(len(item["obligations"]) for item in part) for part in fit_batch(batch))
                       for batch in batches)
        # Bound retained metadata; the immutable snapshot owns this cache.
        if sum(map(len, layout)) <= 10_000:
            with _pattern_context_index_lock:
                layouts[layout_key] = layout
                layouts.move_to_end(layout_key)
                while len(layouts) > 8:
                    layouts.popitem(last=False)

    total_batches = sum(map(len, layout))
    if not isinstance(batch_start, int) or isinstance(batch_start, bool) or not 0 <= batch_start < total_batches:
        raise ValueError("invalid pattern batchStart")

    def fitted_page():
        # The layout is shared across pages. Skip earlier batches by count and
        # materialize only the requested page, stopping at the byte budget.
        position = 0
        for batch, sizes in zip(batches, layout):
            check_cancelled()
            if position + len(sizes) <= batch_start:
                position += len(sizes)
                continue
            item_index = obligation_offset = 0
            for size in sizes:
                emit = position >= batch_start
                part = []
                while size:
                    item = batch[item_index]
                    obligations = item["obligations"]
                    take = min(size, len(obligations) - obligation_offset)
                    if emit:
                        part.append(dict(item, obligations=obligations[obligation_offset:obligation_offset + take]))
                    size -= take
                    obligation_offset += take
                    if obligation_offset == len(obligations):
                        item_index += 1
                        obligation_offset = 0
                position += 1
                if emit:
                    yield part

    ranges, refs, total = {}, [], 0
    for index, batch in enumerate(fitted_page(), batch_start + 1):
        payload = encode_batch(batch)
        if total + len(payload) > max_context_bytes:
            break
        total += len(payload)
        range_id = f"RANGE-PATTERN-{index:04d}"
        ranges[range_id] = payload
        # Pattern contexts are JSON embedded in a provider JSON string. Account
        # for escaping and range metadata before choosing a provider budget.
        refs.append(ContextSlice("ART-VERIF-CONTEXT", range_id, 0, len(payload),
                                 sha256(payload).hexdigest(), json_text_bytes=_json_text_bytes(payload)))
    if not refs:
        raise ValueError("pattern context exceeds configured byte limit; create smaller tasks")
    next_batch = batch_start + len(refs)
    preamble = json.dumps({"contextVersion": 1, "projectId": model.config["projectId"],
                           "snapshotId": model.snapshot_id, "profileId": model.profile,
                           "taskKind": "propose_pattern",
                           "batchStart": batch_start, "totalBatches": total_batches,
                           "nextBatchStart": next_batch if next_batch < total_batches else None,
                           "unplannedRequirementIds": sorted(item["requirementId"] for item in selected
                                                             if not item["obligations"])}, sort_keys=True,
                          separators=(",", ":")).encode("utf8")
    request = TaskRequest(task_id, "propose_pattern", model.config["projectId"],
                          model.snapshot_id, model.profile, tuple(refs), sensitivity,
                          external_allowed, preamble, cancel_event=cancel_event)
    return request, ranges


def pattern_candidate_key(candidate):
    """Identify identical proposed behavior independently of generated record IDs."""
    if not all(key in candidate for key in ("requirements", "viewpoints", "method", "stimulus", "expected")):
        return ("id", candidate.get("id"))
    stimuli = candidate["stimulus"]
    positions = {item["id"]: i for i, item in enumerate(stimuli)}
    normalized_stimuli = [{k: v for k, v in item.items() if k != "id"} for item in stimuli]
    checkpoints = []
    for item in candidate["expected"]:
        checkpoint = {k: v for k, v in item.items() if k != "id"}
        checkpoint["stimulusRef"] = positions.get(item.get("stimulusRef"), item.get("stimulusRef"))
        for key in ("obligationRefs", "observables"):
            if key in checkpoint:
                checkpoint[key] = sorted(checkpoint[key])
        checkpoints.append(checkpoint)
    content = dict(requirements=sorted(candidate["requirements"]), viewpoints=sorted(candidate["viewpoints"]),
                   method=candidate["method"], preconditions=candidate.get("preconditions", []),
                   stimulus=normalized_stimuli, expected=checkpoints)
    return ("behavior", sha256(json.dumps(content, sort_keys=True, ensure_ascii=False,
                                          separators=(",", ":")).encode()).hexdigest())


def pattern_obligation_coverage(context_ranges, candidates):
    """Report assigned obligations without a retained draft checkpoint."""
    obligations = set()
    for payload in context_ranges.values():
        context = json.loads(payload)
        obligations.update(ob['obligationId'] for req in context['requirements'] for ob in req['obligations'])
    covered = {oid for candidate in candidates for checkpoint in candidate.get('expected', [])
               for oid in checkpoint.get('obligationRefs', [])} & obligations
    return {"total": len(obligations), "covered": len(covered),
            "uncoveredObligationIds": sorted(obligations - covered)}


def prepare_requirement_task(model, artifact_id, task_id, *, sensitivity="internal",
                             external_allowed=False, max_slice_bytes=128 * 1024, cancel_event=None):
    """Prepare streaming, digest-bound specification extraction without loading the file."""
    artifact = model.records.get(artifact_id)
    source = model.sources.get(artifact_id)
    if not artifact or artifact.get("kind") != "Artifact" or artifact.get("artifactKind") != "spec" or source is None:
        raise ValueError("requirement extraction requires a registered specification artifact")
    if max_slice_bytes < 1 or (source.stamp[2] + max_slice_bytes - 1) // max_slice_bytes > MAX_RTL_PLAN_RANGES:
        raise ValueError("specification plan range limit exceeded; increase maxSliceBytes")
    context = source_context_slices(artifact_id, source, max_slice_bytes=max_slice_bytes,
                                    range_prefix="SPEC", max_ranges=MAX_RTL_PLAN_RANGES, cancel_event=cancel_event,
                                    prefer_line_breaks=True, prefer_paragraph_breaks=True)
    preamble = json.dumps({"contextVersion": 1, "projectId": model.config["projectId"],
                           "snapshotId": model.snapshot_id, "profileId": model.profile,
                           "taskKind": "extract_requirement", "artifactId": artifact_id,
                           "contentHash": source.hash, "coverageComplete": context.complete}, sort_keys=True,
                          separators=(",", ":")).encode("utf8")
    task = TaskRequest(task_id, "extract_requirement", model.config["projectId"],
                       model.snapshot_id, model.profile, context.slices, sensitivity,
                       external_allowed, preamble)
    return task, context


class _ValidationSources:
    """Reuse bounded source readers during one response validation."""
    def __init__(self, sources, stack, limit=8):
        self.sources, self.stack, self.limit = sources, stack, limit
        self.readers = {}
        self.overflow_key = None
        self.overflow = None
        self.overflow_stack = None
        # Keep one additional reader for consecutive accesses beyond the fixed
        # cache. Its lease is closed and checked when the source changes.
        stack.push(self)

    def __exit__(self, exc_type, exc, tb):
        if self.overflow_stack is not None:
            self.overflow_stack.__exit__(exc_type, exc, tb)
            self.overflow_stack = None
        return False

    def get(self, key):
        source = self.sources.get(key)
        if source is None:
            return None
        if key not in self.readers and len(self.readers) < self.limit:
            self.readers[key] = self.stack.enter_context(source_index.ValidationReader(source))
        if key in self.readers:
            return self.readers[key]
        if key != self.overflow_key:
            if self.overflow_stack is not None:
                self.overflow_stack.close()
                self.overflow_stack = None
                self.overflow_key = None
            lease = ExitStack()
            try:
                reader = lease.enter_context(source_index.ValidationReader(source))
            except BaseException:
                lease.close()
                raise
            self.overflow_stack, self.overflow = lease, reader
            self.overflow_key = key
        return self.overflow


def validate_requirement_response(model, task, plan, assignment, materialized, response):
    with ExitStack() as stack:
        readers = _ValidationSources(model.sources, stack)
        return _validate_requirement_response(model, task, plan, assignment, materialized, response, readers)


def _validate_requirement_response(model, task, plan, assignment, materialized, response, readers):
    """Validate extracted requirement records against exact assigned source spans."""
    if task.kind != "extract_requirement":
        raise ValueError("task is not specification extraction")
    _check_materialized_binding(model, task, plan, assignment, materialized)
    expected = {"taskId", "snapshotId", "profileId", "templateVersion", "generatedAt", "candidates", "unresolved"}
    if not isinstance(response, dict) or set(response) != expected:
        raise ValueError("invalid extraction response envelope")
    if (response["taskId"] != task.task_id or response["snapshotId"] != task.snapshot_id
            or response["profileId"] != task.profile_id or not _utf8_bounded(response["templateVersion"], 256)
            or not response["templateVersion"].strip() or not isinstance(response["generatedAt"], str)
            or not DATE_TIME.fullmatch(response["generatedAt"])):
        raise ValueError("extraction response identity or metadata mismatch")
    try:
        generated = datetime.fromisoformat(response["generatedAt"].upper().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("invalid response generation time") from exc
    if (generated.tzinfo is None or not isinstance(response["candidates"], list) or len(response["candidates"]) > 100
            or not isinstance(response["unresolved"], list) or len(response["unresolved"]) > 500):
        raise ValueError("invalid extraction response collections")
    unresolved_seen = set()
    assigned_ids = {ref.range_id for ref, _ in materialized.contexts}
    for item in response["unresolved"]:
        if (not isinstance(item, dict) or set(item) != {"rangeId", "reason"}
                or not isinstance(item["rangeId"], str) or item["rangeId"] not in assigned_ids
                or not _utf8_bounded(item["reason"], 1000) or not item["reason"].strip()
                or item["rangeId"] in unresolved_seen):
            raise ValueError("invalid unresolved extraction result")
        unresolved_seen.add(item["rangeId"])
    source_id = json.loads(task.preamble)["artifactId"]
    source = readers.get(source_id)
    assigned = {ref.range_id: (ref, payload.decode("utf8")) for ref, payload in materialized.contexts}
    result = []
    import model_loader
    for candidate in response["candidates"]:
        keys = {"title", "statement", "verificationScope", "requiredRelations", "acceptance", "applicability", "rangeId", "span", "quote"}
        if not isinstance(candidate, dict) or set(candidate) != keys:
            raise ValueError("invalid extracted requirement candidate fields")
        ref_pair = assigned.get(candidate["rangeId"])
        span = candidate["span"]
        if not ref_pair or not isinstance(span, dict) or set(span) != {"startLine", "startColumn", "endLine", "endColumn"}:
            raise ValueError("candidate source location is outside assigned ranges")
        ref, text = ref_pair
        if (not ref.start_line or any(not isinstance(span[k], int) or isinstance(span[k], bool) for k in span)
                or span["startLine"] < ref.start_line or span["endLine"] > ref.end_line
                or span["endLine"] < span["startLine"] or span["startColumn"] < 1 or span["endColumn"] < 1):
            raise ValueError("candidate span is invalid or outside assigned lines")
        source_text = _span_text(source, span)
        start, end = source.byte_offset(span["startLine"], span["startColumn"]), source.byte_offset(span["endLine"], span["endColumn"])
        if not ref.start_byte <= start < end <= ref.end_byte or candidate["quote"] != source_text:
            raise ValueError("candidate quote does not exactly match the source snapshot")
        if candidate["quote"] not in text.replace("\r\n", "\n").replace("\r", "\n"):
            raise ValueError("candidate quote was not present in its assigned range")
        nonce = uuid.uuid4().hex.upper()
        anchor_id = "AI-ANC-" + nonce
        record = {"schemaVersion": 1, "id": "AI-REQ-" + nonce, "title": candidate["title"],
                  "revision": 1, "lifecycle": "draft", "owner": "AI candidate", "kind": "Requirement",
                  "authority": "source_document", "sourceAnchors": [anchor_id], "parent": None,
                  "verificationScope": candidate["verificationScope"], "statement": candidate["statement"],
                  "applicability": candidate["applicability"], "requiredRelations": candidate["requiredRelations"],
                  "acceptance": candidate["acceptance"], "extensions": {"aiProposal": {"taskId": task.task_id,
                      "modelId": assignment.model_id, "templateVersion": response["templateVersion"],
                      "generatedAt": response["generatedAt"], "inputDigest": assignment.input_digest,
                      "snapshotId": task.snapshot_id,
                      "status": "candidate", "sourceQuote": candidate["quote"]}}}
        anchor = {"schemaVersion": 1, "id": anchor_id, "title": "AI specification evidence", "revision": 1,
                  "lifecycle": "draft", "owner": "AI candidate", "kind": "Anchor", "artifact": source_id,
                  "anchorKind": "range", "locator": {"type": "range", "textHash": sha256(source_text.encode("utf8")).hexdigest()},
                  "snapshot": {"contentHash": source.hash, "span": span}}
        model_loader.validate(record); model_loader.validate(anchor)
        result.append({"record": record, "anchor": anchor, "quote": source_text, "rangeId": ref.range_id, "span": span})
    reported = unresolved_seen | {item["rangeId"] for item in result}
    missing = [{"artifactId": ref.artifact_id, "rangeId": ref.range_id, "startByte": ref.start_byte,
                "endByte": ref.end_byte, "digest": ref.digest}
               for ref in assignment.slices if ref.range_id not in reported]
    return {"taskId": task.task_id, "snapshotId": task.snapshot_id, "profileId": task.profile_id,
            "inputDigest": assignment.input_digest, "status": "incomplete_search" if missing else
                "proposed" if result else "needs_input",
            "proposals": result, "unresolved": response["unresolved"], "unprocessedRanges": missing,
            "diagnostics": ["provider omitted assigned source ranges"] if missing else []}


def execute_requirement_assignment(model, task, plan, assignment, read_range, adapter: ProviderAdapter, *,
                                   external_send_enabled=False, ai_policy=NO_GATE):
    if (getattr(adapter, "provider_id", None) != assignment.provider_id
            or getattr(adapter, "model_id", None) != assignment.model_id
            or getattr(adapter, "is_local", None) != assignment.is_local):
        raise ValueError("provider adapter does not match assigned route")
    require_ai_policy(ai_policy, task, adapter, external_send_enabled)
    materialized = TaskRouter.materialize(task, plan, assignment, read_range,
        external_send_enabled=external_send_enabled)
    response = adapter.generate(task, materialized)
    return validate_requirement_response(model, task, plan, assignment, materialized, response)


def prepare_conflict_review_task(model, trace_id, task_id, *, sensitivity="internal",
                                 external_allowed=False, max_slice_bytes=128 * 1024,
                                 max_context_bytes=1024 * 1024):
    """Build an independent, rationale-blind review from requirement and linked source evidence."""
    trace = model.records.get(trace_id)
    if (not trace or trace.get("kind") != "Trace" or trace.get("relation") != "implemented_by"
            or trace_id not in model.valid_traces or trace.get("from", {}).get("id") not in model.records):
        raise ValueError("conflict review requires a valid requirement-to-RTL trace")
    requirement = model.records[trace["from"]["id"]]
    artifact_id = trace["to"]["id"]
    artifact = model.records.get(artifact_id)
    source = model.sources.get(artifact_id)
    if not artifact or artifact.get("artifactKind") != "rtl" or source is None:
        raise ValueError("conflict review target is not registered RTL")
    if (not isinstance(max_slice_bytes, int) or isinstance(max_slice_bytes, bool)
            or not 1024 <= max_slice_bytes <= 256 * 1024
            or not isinstance(max_context_bytes, int) or isinstance(max_context_bytes, bool)
            or not max_slice_bytes <= max_context_bytes <= 2 * 1024 * 1024):
        raise ValueError("invalid conflict-review context limits")

    evidence = []
    for anchor_id in requirement.get("sourceAnchors", [])[:8]:
        anchor = model.records.get(anchor_id)
        if not anchor or anchor_id not in model.resolved:
            continue
        spec_source = model.sources.get(anchor["artifact"])
        span = model.anchor_spans.get(anchor_id)
        excerpt = ""
        truncated = False
        if spec_source and span:
            try: excerpt, truncated = _span_excerpt(spec_source, span)
            except (OSError, UnicodeError, ValueError): excerpt = ""
        evidence.append({"anchorId": anchor_id, "artifactId": anchor["artifact"],
                         "contentHash": spec_source.hash if spec_source else None, "span": span, "quote": excerpt,
                         "quoteTruncated": truncated})
    if not evidence:
        raise ValueError("independent review requires resolved specification evidence")

    contexts, refs, range_roles = {}, [], {}
    total = 0
    for target in trace.get("anchors", [])[:8]:
        anchor_id = target["anchorId"]
        anchor = model.records.get(anchor_id)
        span = model.anchor_spans.get(anchor_id)
        if (not anchor or not span or anchor_id not in model.resolved
                or anchor.get("artifact") != artifact_id):
            raise ValueError("conflict review requires every linked RTL anchor to resolve")
        # Read only the linked span, bounded by the task budget. If it is large,
        # split at physical line boundaries so every provider citation has a
        # direct 1-based line/column mapping.
        start = source.byte_offset(span["startLine"], 1)
        end = source.byte_offset(span["endLine"], span["endColumn"])
        if end <= start or end - start > max_context_bytes - total:
            raise ValueError("linked RTL span exceeds the independent review context limit")
        with source.path.open("rb") as stream:
            source.check(stream); stream.seek(start); raw = stream.read(end-start); source.check(stream)
        if len(raw) != end - start:
            raise ValueError("linked RTL range changed while preparing independent review")
        pieces, piece = [], bytearray()
        piece_start_line = span["startLine"]
        consumed_lines = 0
        lines = [part + b"\n" for part in raw.split(b"\n")[:-1]]
        if not raw.endswith(b"\n"):
            lines.append(raw.split(b"\n")[-1])
        for line in lines:
            if len(line) > max_slice_bytes:
                raise ValueError("physical RTL line exceeds the independent review slice limit")
            if piece and len(piece) + len(line) > max_slice_bytes:
                pieces.append((bytes(piece), piece_start_line))
                consumed_lines += piece.count(b"\n")
                piece_start_line = span["startLine"] + consumed_lines
                piece = bytearray()
            piece.extend(line)
        if piece: pieces.append((bytes(piece), piece_start_line))
        for payload, first_line in pieces:
            range_id = f"REVIEW-{len(refs)+1:04d}"
            line_count = payload.count(b"\n")
            last_line = first_line + line_count - (1 if payload.endswith(b"\n") else 0)
            ref = ContextSlice(artifact_id, range_id, start, start + len(payload), sha256(payload).hexdigest(),
                               first_line, max(first_line, last_line), _json_text_bytes(payload))
            refs.append(ref); contexts[range_id] = payload; range_roles[range_id] = target["role"]
            total += len(payload); start += len(payload)
    if not refs:
        raise ValueError("independent review has no resolved RTL source ranges")
    identity = {"contextVersion": 1, "taskKind": "review_conflict", "projectId": model.config["projectId"],
        "snapshotId": model.snapshot_id, "profileId": model.profile,
        "reviewTarget": {"traceId": trace_id, "requirementId": requirement["id"],
            "rtlArtifactId": artifact_id, "relation": "implemented_by",
            "anchors": [{"rangeId": ref.range_id, "role": range_roles[ref.range_id]}
                        for ref in refs]},
        "requirement": {"id": requirement["id"], "title": requirement["title"],
            "statement": requirement["statement"], "acceptance": requirement.get("acceptance", []),
            "sourceEvidence": evidence}}
    preamble = json.dumps(identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf8")
    task = TaskRequest(task_id, "review_conflict", model.config["projectId"], model.snapshot_id,
        model.profile, tuple(refs), sensitivity, external_allowed, preamble)
    return task, contexts


def prepare_checkpoint_link_task(model, pattern_id, artifact_id, task_id, *,
                                 sensitivity="internal", external_allowed=False,
                                 max_slice_bytes=128 * 1024, max_context_bytes=1024 * 1024):
    """Build a small checkpoint-to-source task; large files stay byte-range backed."""
    pattern = model.records.get(pattern_id)
    artifact = model.records.get(artifact_id)
    source = model.sources.get(artifact_id)
    if (not pattern or pattern.get("kind") != "VerificationPattern"
            or model.profile not in pattern.get("profiles", [])
            or not artifact or artifact.get("kind") != "Artifact"
            or artifact.get("artifactKind") not in {"sva", "checker", "coverage", "test", "uvm"}
            or source is None):
        raise ValueError("checkpoint linking requires a current verification pattern and source artifact")
    if (not isinstance(max_slice_bytes, int) or isinstance(max_slice_bytes, bool)
            or not 1024 <= max_slice_bytes <= 256 * 1024
            or not isinstance(max_context_bytes, int) or isinstance(max_context_bytes, bool)
            or not max_slice_bytes <= max_context_bytes <= 1024 * 1024):
        raise ValueError("invalid checkpoint link context limits")
    source_fields = artifact.get("artifactKind")
    checkpoints = [{"id": cp["id"], "stimulusRef": cp["stimulusRef"],
                    "timing": cp["timing"], "expected": cp["expected"],
                    "observables": cp["observables"], "obligationRefs": cp["obligationRefs"]}
                   for cp in pattern.get("expected", [])]
    stimuli = {item["id"]: {"event": item["event"], "action": item["action"]}
               for item in pattern.get("stimulus", [])}
    if not checkpoints:
        raise ValueError("verification pattern has no checkpoints")
    payload = json.dumps({"patternId": pattern_id, "title": pattern["title"],
        "method": pattern["method"], "sourceKind": source_fields,
        "checkpoints": checkpoints, "stimuli": stimuli}, ensure_ascii=False,
        sort_keys=True, separators=(",", ":")).encode("utf8")
    if len(payload) + 4096 > max_context_bytes:
        raise ValueError("checkpoint context exceeds configured byte limit")
    source_budget = min(256 * 1024, max_context_bytes - len(payload) - 4096)
    if source_budget < 1024:
        raise ValueError("checkpoint pattern context leaves too little source budget")
    context = sampled_source_context_slices(artifact_id, source, max_slice_bytes=max_slice_bytes,
        max_total_bytes=source_budget, range_prefix="CHK")
    if not context.slices:
        raise ValueError("source artifact has no bounded context")
    preamble = json.dumps({"contextVersion": 1, "projectId": model.config["projectId"],
        "snapshotId": model.snapshot_id, "profileId": model.profile,
        "taskKind": "propose_checkpoint_links", "patternId": pattern_id,
        "artifactId": artifact_id, "sourceKind": source_fields,
        "sourceBytes": source.stamp[2],
        "coverageComplete": context.complete, "samplingStrategy": context.strategy,
        "pattern": json.loads(payload)}, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False).encode("utf8")
    task = TaskRequest(task_id, "propose_checkpoint_links", model.config["projectId"],
        model.snapshot_id, model.profile, context.slices, sensitivity, external_allowed, preamble)
    return task, source


def validate_checkpoint_link_response(model, task, plan, assignment, materialized, response):
    """Accept only exact source-bound evidence for an allowed pattern field/relation."""
    if task.kind != "propose_checkpoint_links":
        raise ValueError("task is not a checkpoint link proposal")
    _check_materialized_binding(model, task, plan, assignment, materialized)
    fields = {"taskId", "snapshotId", "profileId", "templateVersion", "generatedAt", "proposals", "unresolved"}
    if not isinstance(response, dict) or set(response) != fields:
        raise ValueError("invalid checkpoint response envelope")
    if (response["taskId"] != task.task_id or response["snapshotId"] != task.snapshot_id
            or response["profileId"] != task.profile_id
            or not _utf8_bounded(response["templateVersion"], 256)
            or not response["templateVersion"].strip()
            or not isinstance(response["generatedAt"], str)
            or not DATE_TIME.fullmatch(response["generatedAt"])
            or not isinstance(response["proposals"], list) or len(response["proposals"]) > 200
            or not isinstance(response["unresolved"], list) or len(response["unresolved"]) > 500):
        raise ValueError("invalid checkpoint response identity or collections")
    try:
        generated = datetime.fromisoformat(response["generatedAt"].upper().replace("Z", "+00:00"))
        identity = json.loads(task.preamble.decode("utf8"))
    except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid checkpoint metadata") from exc
    if generated.tzinfo is None or (identity.get("snapshotId") != task.snapshot_id
            or identity.get("projectId") != task.project_id or identity.get("profileId") != task.profile_id):
        raise ValueError("checkpoint task context is stale")
    pattern = model.records.get(identity.get("patternId"))
    source_kind = identity.get("sourceKind")
    target_source = model.sources.get(identity.get("artifactId"))
    if (not pattern or pattern.get("kind") != "VerificationPattern" or target_source is None
            or identity.get("sourceBytes") != target_source.stamp[2]
            or model.records.get(identity.get("artifactId"), {}).get("artifactKind") != source_kind):
        raise ValueError("checkpoint pattern is unavailable")
    checkpoints = {cp["id"]: cp for cp in pattern.get("expected", [])}
    source_id = identity.get("artifactId")
    assigned = {ref.range_id: (ref, payload) for ref, payload in materialized.contexts}
    seen, proposals = set(), []
    for item in response["unresolved"]:
        if (not isinstance(item, dict) or set(item) != {"checkpointId", "reason"}
                or item["checkpointId"] not in checkpoints
                or not _utf8_bounded(item["reason"], 1000) or not item["reason"].strip()):
            raise ValueError("invalid unresolved checkpoint result")
    for item in response["proposals"]:
        required = {"checkpointId", "relation", "targetArtifactId", "rangeId", "span", "quote", "role", "rationale", "limitations"}
        if not isinstance(item, dict) or set(item) != required:
            raise ValueError("invalid checkpoint proposal fields")
        cp = checkpoints.get(item["checkpointId"])
        relation, target_id = item["relation"], item["targetArtifactId"]
        if (cp is None or target_id != source_id or relation != "observed_by"
                or (relation == "observed_by" and source_kind not in {"sva", "checker", "coverage", "test", "uvm"})
                or not _utf8_bounded(item["role"], 128) or not item["role"].strip()
                or not _utf8_bounded(item["rationale"], 4000) or not item["rationale"].strip()
                or not isinstance(item["limitations"], list) or len(item["limitations"]) > 100
                or any(not _utf8_bounded(value, 1000) for value in item["limitations"])):
            raise ValueError("checkpoint proposal is outside its pattern or artifact")
        pair = assigned.get(item["rangeId"])
        span = item["span"]
        if not pair or pair[0].artifact_id != target_id or pair[0].start_line is None:
            raise ValueError("checkpoint source range is not assigned")
        ref, payload = pair
        if (not isinstance(span, dict) or set(span) != {"startLine", "startColumn", "endLine", "endColumn"}
                or any(not isinstance(span[k], int) or isinstance(span[k], bool) for k in span)
                or span["startLine"] < ref.start_line or span["endLine"] > ref.end_line
                or span["startColumn"] < 1 or span["endColumn"] < 1
                or (span["startLine"], span["startColumn"]) >= (span["endLine"], span["endColumn"])):
            raise ValueError("checkpoint source span is outside the assigned range")
        source = model.sources[target_id]
        actual = _span_text(source, span)
        begin, end = source.byte_offset(span["startLine"], span["startColumn"]), source.byte_offset(span["endLine"], span["endColumn"])
        normalized = payload.decode("utf8").replace("\r\n", "\n").replace("\r", "\n")
        if (item["quote"] != actual or actual not in normalized
                or not ref.start_byte <= begin < end <= ref.end_byte):
            raise ValueError("checkpoint quote does not match the assigned source snapshot")
        key = (item["checkpointId"], relation, tuple(span.values()))
        if key in seen:
            raise ValueError("duplicate checkpoint proposal")
        seen.add(key)
        nonce = uuid.uuid4().hex.upper(); anchor_id = "AI-ANC-" + nonce
        trace = {"schemaVersion": 1, "id": "AI-TR-" + nonce,
            "title": f"{pattern['title']} · {item['checkpointId']} → {model.records[target_id].get('title', target_id)}",
            "revision": 1, "lifecycle": "draft", "owner": "AI candidate", "kind": "Trace",
            "from": {"id": pattern["id"], "fieldId": item["checkpointId"]},
            "relation": relation, "to": {"id": target_id},
            "anchors": [{"anchorId": anchor_id, "role": item["role"], "order": 0}],
            "role": item["role"], "rationale": item["rationale"], "scope": [task.profile_id],
            "origin": "ai", "proposalMetadata": {"model": assignment.model_id,
                "templateVersion": response["templateVersion"], "generatedAt": response["generatedAt"],
                "inputDigest": assignment.input_digest, "searchedArtifacts": [target_id]},
            "extensions": {"taskId": task.task_id, "rangeId": item["rangeId"],
                "limitations": item["limitations"], "sourceQuote": actual,
                "newAnchors": [{"schemaVersion": 1,
                    "id": anchor_id, "title": f"AI candidate: {item['role']}", "revision": 1,
                    "lifecycle": "draft", "owner": "AI candidate", "kind": "Anchor",
                    "artifact": target_id, "anchorKind": "range",
                    "locator": {"type": "range", "textHash": sha256(actual.encode("utf8")).hexdigest()},
                    "snapshot": {"contentHash": source.hash, "span": span}}]}}
        import reviews
        reviews._proposal(model, trace, allow_ast_upgrade=False)
        proposals.append(trace)
    return {"taskId": task.task_id, "snapshotId": task.snapshot_id, "profileId": task.profile_id,
        "inputDigest": assignment.input_digest, "status": "proposed" if proposals else "needs_input",
        "proposals": proposals, "unresolved": response["unresolved"],
        "unprocessedRanges": [], "diagnostics": []}


def execute_checkpoint_link_assignment(model, task, plan, assignment, read_range, adapter: ProviderAdapter, *,
                                       external_send_enabled=False, ai_policy=NO_GATE):
    if (getattr(adapter, "provider_id", None) != assignment.provider_id
            or getattr(adapter, "model_id", None) != assignment.model_id
            or getattr(adapter, "is_local", None) != assignment.is_local):
        raise ValueError("provider adapter does not match assigned route")
    require_ai_policy(ai_policy, task, adapter, external_send_enabled)
    materialized = TaskRouter.materialize(task, plan, assignment, read_range,
        external_send_enabled=external_send_enabled)
    response = adapter.generate(task, materialized)
    return validate_checkpoint_link_response(model, task, plan, assignment, materialized, response)


def validate_change_impact_response(model, task, plan, assignment, materialized, response):
    """Return advisory impact findings only when their evidence and graph IDs are bound."""
    if task.kind != "review_change_impact":
        raise ValueError("task is not a change impact review")
    _check_materialized_binding(model, task, plan, assignment, materialized)
    required = {"taskId", "snapshotId", "profileId", "templateVersion", "generatedAt", "summary", "findings", "unresolved"}
    if not isinstance(response, dict) or set(response) != required:
        raise ValueError("invalid change impact response envelope")
    if (response["taskId"] != task.task_id or response["snapshotId"] != task.snapshot_id
            or response["profileId"] != task.profile_id
            or not _utf8_bounded(response["templateVersion"], 256) or not response["templateVersion"].strip()
            or not _utf8_bounded(response["summary"], 4000) or not response["summary"].strip()
            or not isinstance(response["generatedAt"], str) or not DATE_TIME.fullmatch(response["generatedAt"])
            or not isinstance(response["findings"], list) or len(response["findings"]) > 500
            or not isinstance(response["unresolved"], list) or len(response["unresolved"]) > 500):
        raise ValueError("invalid change impact identity or collections")
    try:
        generated = datetime.fromisoformat(response["generatedAt"].upper().replace("Z", "+00:00"))
        identity = json.loads(task.preamble.decode("utf8"))
    except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid change impact metadata") from exc
    if (generated.tzinfo is None or identity.get("snapshotId") != task.snapshot_id
            or identity.get("profileId") != task.profile_id or identity.get("projectId") != task.project_id):
        raise ValueError("change impact task context is stale")
    evidence_artifacts = set(identity.get("evidenceArtifacts", []))
    changes = {item["id"] for item in identity.get("changedArtifacts", [])}
    graph_ids = changes | evidence_artifacts | {item["id"] for item in identity.get("changedRecords", [])}
    graph_ids |= {item["id"] for item in identity.get("impactedTraces", [])}
    graph_ids |= {item["id"] for item in identity.get("requirements", [])}
    graph_ids |= {item["id"] for item in identity.get("patterns", [])}
    assigned = {ref.range_id: (ref, payload) for ref, payload in materialized.contexts}
    seen, findings, unresolved_ids = set(), [], set()
    for item in response["unresolved"]:
        if (not isinstance(item, dict) or set(item) != {"artifactId", "reason"}
                or item["artifactId"] not in evidence_artifacts or not _utf8_bounded(item["reason"], 1000)
                or not item["reason"].strip() or item["artifactId"] in unresolved_ids):
            raise ValueError("invalid unresolved impact result")
        unresolved_ids.add(item["artifactId"])
    for item in response["findings"]:
        fields = {"artifactId", "rangeId", "span", "quote", "relatedIds", "risk", "concern", "recommendedChecks"}
        if not isinstance(item, dict) or set(item) != fields:
            raise ValueError("invalid change impact finding fields")
        pair = assigned.get(item["rangeId"]); span = item["span"]
        if (item["artifactId"] not in evidence_artifacts or not pair or pair[0].artifact_id != item["artifactId"]
                or item["risk"] not in {"high", "medium", "low", "uncertain"}
                or not _utf8_bounded(item["concern"], 2000) or not item["concern"].strip()
                or not isinstance(item["relatedIds"], list) or not item["relatedIds"]
                or any(not isinstance(rid, str) or rid not in graph_ids for rid in item["relatedIds"])
                or len(set(item["relatedIds"])) != len(item["relatedIds"])
                or not isinstance(item["recommendedChecks"], list) or len(item["recommendedChecks"]) > 32
                or any(not _utf8_bounded(text, 500) or not text.strip() for text in item["recommendedChecks"])):
            raise ValueError("invalid or out-of-scope change impact finding")
        ref, payload = pair
        if (not isinstance(span, dict) or set(span) != {"startLine", "startColumn", "endLine", "endColumn"}
                or any(not isinstance(span[k], int) or isinstance(span[k], bool) for k in span)
                or span["startLine"] < ref.start_line or span["endLine"] > ref.end_line
                or span["startColumn"] < 1 or span["endColumn"] < 1
                or (span["startLine"], span["startColumn"]) >= (span["endLine"], span["endColumn"])):
            raise ValueError("change impact span is outside its assigned source range")
        source = model.sources[item["artifactId"]]
        actual = _span_text(source, span)
        begin, end = source.byte_offset(span["startLine"], span["startColumn"]), source.byte_offset(span["endLine"], span["endColumn"])
        normalized = payload.decode("utf8").replace("\r\n", "\n").replace("\r", "\n")
        if (item["quote"] != actual or actual not in normalized or not ref.start_byte <= begin < end <= ref.end_byte):
            raise ValueError("change impact quote does not match the assigned current-source snapshot")
        signature = (item["artifactId"], item["rangeId"], span["startLine"], span["startColumn"], item["risk"])
        if signature in seen: raise ValueError("duplicate change impact finding")
        seen.add(signature); findings.append(dict(item))
    coverage = identity.get("sourceCoverage", {})
    complete = all(value.get("complete") for value in coverage.values())
    return {"taskId": task.task_id, "snapshotId": task.snapshot_id, "profileId": task.profile_id,
        "baselineSnapshotId": identity["baselineSnapshotId"], "inputDigest": assignment.input_digest,
        "summary": response["summary"], "findings": findings, "unresolved": response["unresolved"],
        "sourceCoverage": coverage, "limitations": identity["limitations"],
        "modelId": assignment.model_id, "templateVersion": response["templateVersion"],
        "generatedAt": response["generatedAt"], "status": "impact_review" if complete else "incomplete_search"}


def execute_change_impact_assignment(model, task, plan, assignment, read_range, adapter: ProviderAdapter, *,
                                     external_send_enabled=False, ai_policy=NO_GATE):
    if (getattr(adapter, "provider_id", None) != assignment.provider_id
            or getattr(adapter, "model_id", None) != assignment.model_id
            or getattr(adapter, "is_local", None) != assignment.is_local):
        raise ValueError("provider adapter does not match assigned route")
    require_ai_policy(ai_policy, task, adapter, external_send_enabled)
    materialized = TaskRouter.materialize(task, plan, assignment, read_range,
        external_send_enabled=external_send_enabled)
    response = adapter.generate(task, materialized)
    return validate_change_impact_response(model, task, plan, assignment, materialized, response)


def prepare_change_impact_task(baseline, current, task_id, *, artifact_ids=None,
                               sensitivity="internal", external_allowed=False,
                               max_slice_bytes=64 * 1024, max_context_bytes=512 * 1024):
    """Compare immutable graph/hash manifests, then expose only bounded current-source windows."""
    if (baseline.root != current.root or baseline.profile != current.profile
            or baseline.snapshot_id == current.snapshot_id):
        raise ValueError("change review needs two distinct snapshots of the same project and profile")
    if artifact_ids is not None and (not isinstance(artifact_ids, (list, tuple)) or not 1 <= len(artifact_ids) <= 32
            or any(not isinstance(item, str) or not ID.fullmatch(item) for item in artifact_ids)
            or len(set(artifact_ids)) != len(artifact_ids)):
        raise ValueError("artifactIds must contain 1..32 unique artifact IDs")
    if (not isinstance(max_slice_bytes, int) or isinstance(max_slice_bytes, bool)
            or not 1024 <= max_slice_bytes <= 128 * 1024
            or not isinstance(max_context_bytes, int) or isinstance(max_context_bytes, bool)
            or not max_slice_bytes <= max_context_bytes <= 1024 * 1024):
        raise ValueError("invalid change impact context limits")
    import model_loader
    artifact_kinds = {"spec", "rtl", "sva", "checker", "coverage", "test", "uvm", "constraint"}
    changed_artifacts = []
    for artifact_id in sorted(set(baseline.sources) | set(current.sources)):
        before, after = baseline.sources.get(artifact_id), current.sources.get(artifact_id)
        if (before.hash if before else None) == (after.hash if after else None):
            continue
        record = current.records.get(artifact_id) or baseline.records.get(artifact_id)
        if not record or record.get("kind") != "Artifact" or record.get("artifactKind") not in artifact_kinds:
            continue
        changed_artifacts.append({"id": artifact_id, "path": record.get("path", artifact_id),
            "artifactKind": record.get("artifactKind"),
            "beforeHash": before.hash if before else None,
            "afterHash": after.hash if after else None,
            "change": "added" if before is None else "removed" if after is None else "content_changed"})
    if artifact_ids is not None:
        requested = set(artifact_ids)
        missing = requested - {item["id"] for item in changed_artifacts}
        if missing:
            raise ValueError("selected artifacts are not changed between these snapshots: " + ", ".join(sorted(missing)))
        changed_artifacts = [item for item in changed_artifacts if item["id"] in requested]
    changed_records = []
    for rid in sorted(set(baseline.records) | set(current.records)):
        before, after = baseline.records.get(rid), current.records.get(rid)
        # Incremental Core loads reuse validated immutable records. Their
        # identity proves equality without serializing each unchanged record.
        if before is after:
            continue
        before_digest = model_loader.digest(before) if before else None
        after_digest = model_loader.digest(after) if after else None
        if before_digest != after_digest:
            changed_records.append({"id": rid, "kind": (after or before).get("kind"),
                "beforeDigest": before_digest, "afterDigest": after_digest,
                "change": "added" if before is None else "removed" if after is None else "record_changed"})
    if artifact_ids is not None and not changed_artifacts:
        raise ValueError("selected artifacts are not changed between these snapshots")
    if len(changed_artifacts) > 32:
        raise ValueError("more than 32 sources changed; select artifactIds to create a bounded review")
    changed_ids = {item["id"] for item in changed_artifacts}
    changed_record_ids = {item["id"] for item in changed_records}
    if not changed_artifacts and not changed_records:
        raise ValueError("no source or graph changes were found between these snapshots")
    traces = {t["id"]: t for model in (baseline, current) for t in model.by_kind.get("Trace", [])}
    impacted_traces = []
    requirement_ids, pattern_ids = set(), set()
    for trace in traces.values():
        target = trace.get("to", {}).get("id")
        changed_anchor = any((baseline.records.get(a["anchorId"]) or current.records.get(a["anchorId"], {})).get("artifact") in changed_ids
                             for a in trace.get("anchors", []))
        if target not in changed_ids and not changed_anchor:
            continue
        impacted_traces.append({"id": trace["id"], "from": trace.get("from"),
            "relation": trace.get("relation"), "to": trace.get("to"),
            "origin": trace.get("origin"), "lifecycle": trace.get("lifecycle")})
        source_id = trace.get("from", {}).get("id")
        if source_id in current.records:
            source_record = current.records[source_id]
            if source_record.get("kind") == "Requirement": requirement_ids.add(source_id)
            elif source_record.get("kind") == "VerificationPattern": pattern_ids.add(source_id)
    for pattern in current.by_kind.get("VerificationPattern", []):
        if set(pattern.get("requirements", [])) & requirement_ids:
            pattern_ids.add(pattern["id"])
    for pattern_id in pattern_ids:
        pattern = current.records.get(pattern_id)
        if pattern: requirement_ids.update(pattern.get("requirements", []))
    # A requirement/pattern-only edit can still affect unchanged RTL. Include
    # source artifacts from its before/after traces as bounded current evidence.
    evidence_ids = set(changed_ids)
    if not changed_artifacts:
        for trace in traces.values():
            if (trace.get("from", {}).get("id") in changed_record_ids
                    or trace.get("to", {}).get("id") in changed_record_ids
                    or trace["id"] in changed_record_ids):
                target_id = trace.get("to", {}).get("id")
                source_id = trace.get("from", {}).get("id")
                for candidate in (target_id, source_id):
                    record = current.records.get(candidate) or baseline.records.get(candidate, {})
                    artifact_id = candidate if record.get("kind") == "Artifact" else record.get("artifact")
                    artifact = current.records.get(artifact_id, {})
                    if artifact_id in current.sources and artifact.get("artifactKind") in artifact_kinds:
                        evidence_ids.add(artifact_id)
        if not evidence_ids:
            raise ValueError("graph-only changes have no related current source artifacts")
    for trace in traces.values():
        endpoints = {trace.get("from", {}).get("id"), trace.get("to", {}).get("id")}
        if endpoints & changed_ids or trace["id"] in changed_record_ids:
            impacted_traces.append({"id": trace["id"], "from": trace.get("from"),
                "relation": trace.get("relation"), "to": trace.get("to"),
                "origin": trace.get("origin"), "lifecycle": trace.get("lifecycle")})
            source_id = trace.get("from", {}).get("id")
            source_record = current.records.get(source_id) or baseline.records.get(source_id, {})
            if source_record.get("kind") == "Requirement": requirement_ids.add(source_id)
            elif source_record.get("kind") == "VerificationPattern": pattern_ids.add(source_id)

    impacted_traces = list({item["id"]: item for item in impacted_traces}.values())
    requirement_context = []
    for rid in sorted(requirement_ids)[:128]:
        record = current.records.get(rid) or baseline.records.get(rid)
        if record and record.get("kind") == "Requirement":
            requirement_context.append({"id": rid, "title": record.get("title", ""),
                "statement": record.get("statement", "")[:4000],
                "acceptance": record.get("acceptance", [])[:32]})
    pattern_context = []
    for rid in sorted(pattern_ids)[:128]:
        record = current.records.get(rid) or baseline.records.get(rid)
        if record and record.get("kind") == "VerificationPattern":
            pattern_context.append({"id": rid, "title": record.get("title", ""),
                "method": record.get("method"), "requirements": record.get("requirements", []),
                "stimulus": record.get("stimulus", [])[:32],
                "expected": record.get("expected", [])[:64]})
    overhead = {"contextVersion": 1, "projectId": current.config["projectId"],
        "taskKind": "review_change_impact", "baselineSnapshotId": baseline.snapshot_id,
        "snapshotId": current.snapshot_id, "profileId": current.profile,
        "changedArtifacts": changed_artifacts, "evidenceArtifacts": sorted(evidence_ids),
        "changedRecords": changed_records[:256],
        "changedRecordCount": len(changed_records), "impactedTraces": impacted_traces[:256],
        "requirements": requirement_context, "patterns": pattern_context,
        "limitations": ["The previous source body is not retained; compare recorded hashes and current source evidence only.",
            "Impact recommendations are advisory; no simulation, formal run, or approval is performed."]}
    contexts, refs, context_bytes = {}, [], 0
    evidence_artifacts = sorted(evidence_ids)
    for index, artifact_id in enumerate(sorted(evidence_ids)):
        source = current.sources.get(artifact_id)
        if source is None:
            continue
        remaining = max_context_bytes - context_bytes
        if remaining < 1024:
            continue
        sample = sampled_source_context_slices(artifact_id, source,
            max_slice_bytes=min(max_slice_bytes, remaining),
            max_total_bytes=min(64 * 1024, remaining), range_prefix=f"CHG{index:02d}")
        for ref in sample.slices:
            refs.append(ref); context_bytes += ref.size_bytes
            # The worker re-reads each range by offset and verifies this digest.
            contexts[ref.range_id] = ref
    if not refs:
        raise ValueError("no current source context can be loaded for impact review")
    overhead["evidenceArtifacts"] = evidence_artifacts
    overhead["changedSourceBytes"] = [current.sources[item].stamp[2] for item in evidence_artifacts
                                       if item in current.sources]
    covered = {}
    for ref in refs:
        covered[ref.artifact_id] = covered.get(ref.artifact_id, 0) + ref.size_bytes
    overhead["sourceCoverage"] = {item: {"coveredBytes": covered.get(item, 0),
        "sourceBytes": current.sources[item].stamp[2],
        "complete": (covered.get(item, 0) >= current.sources[item].stamp[2]
                     and current.sources[item].stamp[2] <= 64 * 1024)}
        for item in evidence_artifacts if item in current.sources}
    preamble = json.dumps(overhead, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf8")
    if len(preamble) > 256 * 1024:
        raise ValueError("impact graph context exceeds 256 KiB; select fewer changed artifacts")
    task = TaskRequest(task_id, "review_change_impact", current.config["projectId"],
        current.snapshot_id, current.profile, tuple(refs), sensitivity, external_allowed, preamble)
    return task, contexts


def validate_conflict_review_response(model, task, plan, assignment, materialized, response):
    """Verify independent review findings against the assigned source, never persist approval."""
    if task.kind != "review_conflict": raise ValueError("task is not an independent conflict review")
    _check_materialized_binding(model, task, plan, assignment, materialized)
    fields = {"taskId", "snapshotId", "profileId", "templateVersion", "generatedAt", "verdict", "summary", "findings", "limitations"}
    if not isinstance(response, dict) or set(response) != fields:
        raise ValueError("invalid independent review response envelope")
    if (response["taskId"] != task.task_id or response["snapshotId"] != task.snapshot_id
            or response["profileId"] != task.profile_id or response["verdict"] not in {"supported", "contradicted", "insufficient"}
            or not _utf8_bounded(response["templateVersion"], 256) or not response["templateVersion"].strip()
            or not _utf8_bounded(response["summary"], 4000)
            or not isinstance(response["limitations"], list) or len(response["limitations"]) > 100
            or any(not _utf8_bounded(x, 1000) for x in response["limitations"])):
        raise ValueError("invalid independent review identity or text")
    try: generated = datetime.fromisoformat(response["generatedAt"].upper().replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc: raise ValueError("invalid review timestamp") from exc
    if generated.tzinfo is None or not isinstance(response["findings"], list) or len(response["findings"]) > 100:
        raise ValueError("invalid independent review collections")
    identity = json.loads(task.preamble.decode("utf8"))
    spec_evidence = {item["anchorId"]: item for item in identity["requirement"]["sourceEvidence"]}
    by_range = {ref.range_id: (ref, payload) for ref, payload in materialized.contexts}
    findings, seen = [], set()
    for item in response["findings"]:
        keys = {"sourceKind", "rangeId", "anchorId", "span", "quote", "category", "severity", "issue", "impact"}
        if not isinstance(item, dict) or set(item) != keys or item["sourceKind"] not in {"rtl", "spec"}:
            raise ValueError("invalid independent review finding fields")
        span = item["span"]
        if (not isinstance(span, dict) or set(span) != {"startLine", "startColumn", "endLine", "endColumn"}
                or any(not isinstance(v, int) or isinstance(v, bool) for v in span.values())):
            raise ValueError("invalid independent review finding span")
        if (not _utf8_bounded(item["quote"], 4000) or not item["quote"].strip()
                or not _utf8_bounded(item["category"], 128) or not item["category"].strip()
                or item["severity"] not in {"high", "medium", "low"}
                or not _utf8_bounded(item["issue"], 2000) or not item["issue"].strip()
                or not _utf8_bounded(item["impact"], 2000) or not item["impact"].strip()):
            raise ValueError("invalid independent review finding text")
        if item["sourceKind"] == "rtl":
            ref_payload = by_range.get(item["rangeId"])
            if not ref_payload or item["anchorId"] is not None:
                raise ValueError("RTL finding is outside assigned source ranges")
            ref, payload = ref_payload
            if (span["startLine"] < ref.start_line or span["endLine"] > ref.end_line
                    or (span["startLine"], span["startColumn"]) >= (span["endLine"], span["endColumn"])):
                raise ValueError("RTL finding span is outside assigned source range")
            source = model.sources[ref.artifact_id]
            start, end = source.byte_offset(span["startLine"], span["startColumn"]), source.byte_offset(span["endLine"], span["endColumn"])
            actual = _span_text(source, span)
            normalized_payload = payload.decode("utf8").replace("\r\n", "\n").replace("\r", "\n")
            if not ref.start_byte <= start < end <= ref.end_byte or item["quote"] != actual or actual not in normalized_payload:
                raise ValueError("RTL finding quote does not match assigned source")
            artifact_id = ref.artifact_id
        else:
            evidence = spec_evidence.get(item["anchorId"])
            if not evidence or item["rangeId"] is not None:
                raise ValueError("spec finding is outside supplied source evidence")
            source = model.sources[evidence["artifactId"]]
            artifact_id = evidence["artifactId"]
            actual = _span_text(source, span)
            original = evidence["span"]
            if ((span["startLine"], span["startColumn"]) < (original["startLine"], original["startColumn"])
                    or (span["endLine"], span["endColumn"]) > (original["endLine"], original["endColumn"])
                    or item["quote"] != actual or actual not in evidence["quote"]):
                raise ValueError("spec finding quote does not match supplied source evidence")
        signature = (item["sourceKind"], item["rangeId"], item["anchorId"], tuple(span.values()), item["category"])
        if signature in seen: raise ValueError("duplicate independent review finding")
        seen.add(signature)
        findings.append(dict(item, artifactId=artifact_id, quoteCheck="exact_match",
                             semanticSupport="not_evaluated", humanApproval="not_reviewed"))
    if response["verdict"] == "supported" and findings:
        raise ValueError("supported verdict cannot include unresolved findings")
    if response["verdict"] == "contradicted" and not findings:
        raise ValueError("contradicted verdict requires source-bound findings")
    return {"taskId": task.task_id, "snapshotId": task.snapshot_id, "profileId": task.profile_id,
        "inputDigest": assignment.input_digest, "targetId": identity["reviewTarget"]["traceId"],
        "requirementId": identity["reviewTarget"]["requirementId"],
        "verdict": response["verdict"], "summary": response["summary"], "findings": findings,
        "limitations": response["limitations"], "modelId": assignment.model_id,
        "templateVersion": response["templateVersion"], "generatedAt": response["generatedAt"],
        "status": "candidate_review"}


def execute_conflict_review_assignment(model, task, plan, assignment, read_range, adapter: ProviderAdapter, *,
                                       external_send_enabled=False, ai_policy=NO_GATE):
    if (getattr(adapter, "provider_id", None) != assignment.provider_id
            or getattr(adapter, "model_id", None) != assignment.model_id
            or getattr(adapter, "is_local", None) != assignment.is_local):
        raise ValueError("provider adapter does not match assigned route")
    require_ai_policy(ai_policy, task, adapter, external_send_enabled)
    materialized = TaskRouter.materialize(task, plan, assignment, read_range,
        external_send_enabled=external_send_enabled)
    response = adapter.generate(task, materialized)
    return validate_conflict_review_response(model, task, plan, assignment, materialized, response)


def _check_materialized_binding(model, task, plan, assignment, materialized):
    if (task.project_id != model.config.get("projectId") or task.snapshot_id != model.snapshot_id
            or task.profile_id != model.profile):
        raise ValueError("task is stale or belongs to another project")
    if (plan.task_id != task.task_id or plan.snapshot_id != task.snapshot_id
            or plan.task_digest != task.digest
            or plan.status not in {"queued", "incomplete_search", "needs_input"}
            or not plan.contains_assignment(assignment)):
        raise ValueError("route assignment is stale or incomplete")
    if not task.contains_slices(assignment.slices):
        raise ValueError("assignment includes ranges outside the current task")
    if (materialized.task_id != task.task_id or materialized.snapshot_id != task.snapshot_id
            or materialized.provider_id != assignment.provider_id
            or materialized.model_id != assignment.model_id
            or materialized.input_digest != assignment.input_digest
            or materialized.preamble != task.preamble
            or tuple(ref for ref, _ in materialized.contexts) != assignment.slices):
        raise ValueError("materialized assignment does not match route plan")
    if sha256(materialized.preamble).hexdigest() != assignment.preamble_digest:
        raise ValueError("structured task context digest mismatch")
    for ref, payload in materialized.contexts:
        if (not isinstance(payload, bytes) or len(payload) != ref.size_bytes
                or sha256(payload).hexdigest() != ref.digest):
            raise ValueError("materialized source range digest mismatch")


def validate_pattern_response(model, task, plan, assignment, materialized, response):
    """Validate model-authored verification patterns and return draft records only."""
    if task.kind != "propose_pattern":
        raise ValueError("task is not a verification-pattern proposal")
    _check_materialized_binding(model, task, plan, assignment, materialized)
    fields = {"taskId", "snapshotId", "profileId", "templateVersion", "generatedAt",
              "candidates", "unresolved"}
    if not isinstance(response, dict) or set(response) != fields:
        raise ValueError("invalid pattern response envelope")
    if (response["taskId"] != task.task_id or response["snapshotId"] != task.snapshot_id
            or response["profileId"] != task.profile_id):
        raise ValueError("pattern response task, snapshot or profile mismatch")
    if (not _utf8_bounded(response["templateVersion"], 256)
            or not response["templateVersion"].strip()):
        raise ValueError("missing prompt template version")
    if not isinstance(response["generatedAt"], str) or not DATE_TIME.fullmatch(response["generatedAt"]):
        raise ValueError("invalid response generation time")
    try:
        generated = datetime.fromisoformat(response["generatedAt"].upper().replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("invalid response generation time") from exc
    if generated.tzinfo is None:
        raise ValueError("generation time must include a timezone")
    if (not isinstance(response["candidates"], list) or len(response["candidates"]) > 100
            or not isinstance(response["unresolved"], list) or len(response["unresolved"]) > 500):
        raise ValueError("invalid pattern response collections")
    context_by_range = {ref.range_id: payload for ref, payload in materialized.contexts}
    try:
        context = json.loads(context_by_range[assignment.slices[0].range_id].decode("utf8"))
        identity = json.loads(task.preamble.decode("utf8"))
    except (KeyError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid pattern task context") from exc
    selected = {item["requirementId"]: item for item in context.get("requirements", [])}
    if (identity.get("snapshotId") != task.snapshot_id
            or identity.get("profileId") != task.profile_id
            or identity.get("projectId") != task.project_id or not selected):
        raise ValueError("pattern task context is stale")
    obligations = {ob["obligationId"]: dict(ob, requirementId=item["requirementId"])
                   for item in selected.values() for ob in item.get("obligations", [])}
    unresolved_ids = set()
    for item in response["unresolved"]:
        if (not isinstance(item, dict) or set(item) != {"requirementId", "reason"}
                or item["requirementId"] not in selected
                or not _utf8_bounded(item["reason"], 1000) or not item["reason"].strip()
                or item["requirementId"] in unresolved_ids):
            raise ValueError("invalid unresolved pattern result")
        unresolved_ids.add(item["requirementId"])

    import model_loader
    candidates, ids = [], set()
    for candidate in response["candidates"]:
        required = {"title", "description", "requirements", "viewpoints", "method",
                    "preconditions", "stimulus", "expected"}
        if not isinstance(candidate, dict) or set(candidate) != required:
            raise ValueError("invalid verification-pattern candidate fields")
        reqs = candidate["requirements"]
        if (not isinstance(reqs, list) or not reqs
                or any(not isinstance(req, str) or not ID.fullmatch(req) for req in reqs)
                or len(set(reqs)) != len(reqs)
                or not set(reqs).issubset(selected)
                or not _utf8_bounded(candidate["title"], 256) or not candidate["title"].strip()
                or not _utf8_bounded(candidate["description"], 4000)
                or not isinstance(candidate["method"], str)
                or candidate["method"] not in {"simulation", "formal", "static", "inspection", "performance"}
                or not isinstance(candidate["viewpoints"], list) or not candidate["viewpoints"]
                or any(not isinstance(viewpoint, str) or not ID.fullmatch(viewpoint)
                       for viewpoint in candidate["viewpoints"])
                or len(set(candidate["viewpoints"])) != len(candidate["viewpoints"])
                or not set(candidate["viewpoints"]).issubset(model_loader.VIEWPOINTS)):
            raise ValueError("invalid verification-pattern identity or scope")
        allowed_viewpoints = {ob["viewpoint"] for req in reqs
                              for ob in selected[req].get("obligations", [])}
        if not set(candidate["viewpoints"]).issubset(allowed_viewpoints):
            raise ValueError("pattern viewpoint is outside assigned obligations")
        if any(req in unresolved_ids for req in reqs):
            raise ValueError("candidate references a requirement reported unresolved")
        if (not isinstance(candidate["preconditions"], list) or len(candidate["preconditions"]) > 100
                or not isinstance(candidate["stimulus"], list) or not candidate["stimulus"]
                or len(candidate["stimulus"]) > 100
                or not isinstance(candidate["expected"], list) or not candidate["expected"]
                or len(candidate["expected"]) > 100):
            raise ValueError("invalid verification-pattern field collections")
        record_id = "AI-VP-" + uuid.uuid4().hex.upper()
        record = {"schemaVersion": 1, "id": record_id, "title": candidate["title"].strip(),
                  "description": candidate["description"], "revision": 1, "lifecycle": "draft",
                  "owner": "AI candidate", "kind": "VerificationPattern", "requirements": reqs,
                  "viewpoints": candidate["viewpoints"], "profiles": [task.profile_id],
                  "method": candidate["method"], "preconditions": candidate["preconditions"],
                  "stimulus": candidate["stimulus"], "expected": candidate["expected"],
                  "extensions": {"aiProposal": {"taskId": task.task_id,
                      "modelId": assignment.model_id, "templateVersion": response["templateVersion"],
                      "generatedAt": response["generatedAt"], "inputDigest": assignment.input_digest,
                      "snapshotId": task.snapshot_id, "profileId": task.profile_id,
                      "status": "candidate"}}}
        if record_id in ids:
            raise ValueError("duplicate generated candidate ID")
        ids.add(record_id)
        model_loader.validate(record)
        trial = copy(model)
        trial.records = dict(model.records)
        trial.records[record_id] = record
        trial.diagnostics = []
        trial.check_pattern(record)
        if trial.diagnostics:
            raise ValueError(trial.diagnostics[0]["message"])
        used_obligations = {oid for cp in record["expected"] for oid in cp["obligationRefs"]}
        if not used_obligations or not used_obligations.issubset(obligations):
            raise ValueError("pattern references obligations outside its assigned requirements")
        if {obligations[oid]["requirementId"] for oid in used_obligations} != set(reqs):
            raise ValueError("pattern obligation coverage does not match candidate requirements")
        candidates.append(record)
    return {"taskId": task.task_id, "snapshotId": task.snapshot_id, "profileId": task.profile_id,
            "inputDigest": assignment.input_digest,
            "status": "proposed" if candidates else "needs_input", "proposals": candidates,
            "unresolved": response["unresolved"],
            "searchedArtifactIds": ["ART-VERIF-CONTEXT"], "unprocessedRanges": [], "diagnostics": []}


def execute_pattern_assignment(model, task, plan, assignment, read_range, adapter: ProviderAdapter, *,
                              external_send_enabled=False, ai_policy=NO_GATE):
    if (getattr(adapter, "provider_id", None) != assignment.provider_id
            or getattr(adapter, "model_id", None) != assignment.model_id
            or getattr(adapter, "is_local", None) != assignment.is_local):
        raise ValueError("provider adapter does not match assigned route")
    require_ai_policy(ai_policy, task, adapter, external_send_enabled)
    materialized = TaskRouter.materialize(task, plan, assignment, read_range,
                                          external_send_enabled=external_send_enabled)
    response = adapter.generate(task, materialized)
    return validate_pattern_response(model, task, plan, assignment, materialized, response)


def validate_rtl_response(model, task, plan, assignment, materialized, response):
    with ExitStack() as stack:
        readers = _ValidationSources(model.sources, stack)
        return _validate_rtl_response(model, task, plan, assignment, materialized, response, readers)


def _validate_rtl_response(model, task, plan, assignment, materialized, response, readers):
    """Validate model output and return API-ready draft Trace records.

    Every proposed span must fall inside a materialized range and match the
    current source text. Drafts pass the same semantic checks as manual proposals;
    this function never writes sidecars or approves a record.
    """
    if (task.kind != "propose_rtl_links" or task.project_id != model.config.get("projectId")
            or task.snapshot_id != model.snapshot_id or task.profile_id != model.profile):
        raise ValueError("task is stale or not an RTL link task")
    if (plan.task_id != task.task_id or plan.snapshot_id != task.snapshot_id
            or plan.task_digest != task.digest
            or plan.status not in {"queued", "incomplete_search", "needs_input"}
            or not plan.contains_assignment(assignment)):
        raise ValueError("route assignment is stale or incomplete")
    if not task.contains_slices(assignment.slices):
        raise ValueError("assignment includes ranges outside the current task")
    if (materialized.task_id != task.task_id or materialized.snapshot_id != task.snapshot_id
            or materialized.provider_id != assignment.provider_id
            or materialized.model_id != assignment.model_id
            or materialized.input_digest != assignment.input_digest
            or materialized.preamble != task.preamble
            or tuple(ref for ref, _ in materialized.contexts) != assignment.slices):
        raise ValueError("materialized assignment does not match route plan")
    if sha256(materialized.preamble).hexdigest() != assignment.preamble_digest:
        raise ValueError("materialized requirement context digest mismatch")
    for ref, payload in materialized.contexts:
        if (not isinstance(payload, bytes) or len(payload) != ref.size_bytes
                or sha256(payload).hexdigest() != ref.digest):
            raise ValueError("materialized source range digest mismatch")
    expected_fields = {"taskId", "snapshotId", "profileId", "templateVersion", "generatedAt",
                       "proposals", "unresolved", "searchedArtifactIds"}
    if not isinstance(response, dict) or set(response) != expected_fields:
        raise ValueError("invalid RTL link response envelope")
    if (response["taskId"] != task.task_id or response["snapshotId"] != task.snapshot_id
            or response["profileId"] != task.profile_id):
        raise ValueError("response task, snapshot or profile mismatch")
    if (not _utf8_bounded(response["templateVersion"], 256)
            or not response["templateVersion"].strip()):
        raise ValueError("missing prompt template version")
    if not isinstance(response["generatedAt"], str) or not DATE_TIME.fullmatch(response["generatedAt"]):
        raise ValueError("invalid response generation time")
    try:
        generated = datetime.fromisoformat(response["generatedAt"].upper().replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("invalid response generation time") from exc
    if generated.tzinfo is None:
        raise ValueError("generation time must include a timezone")
    if (not isinstance(response["proposals"], list) or len(response["proposals"]) > 500
            or not isinstance(response["unresolved"], list) or len(response["unresolved"]) > 500
            or not isinstance(response["searchedArtifactIds"], list)
            or any(not isinstance(item, str) or not ID.fullmatch(item)
                   for item in response["searchedArtifactIds"])):
        raise ValueError("invalid response collection")

    assigned = {(ref.artifact_id, ref.range_id): (ref, payload)
                for ref, payload in materialized.contexts}
    assigned_artifacts = {ref.artifact_id for ref, _ in materialized.contexts}
    searched = response["searchedArtifactIds"]
    if len(set(searched)) != len(searched) or not set(searched).issubset(assigned_artifacts):
        raise ValueError("response claims artifacts outside its assigned context")
    try:
        preamble = json.loads(task.preamble.decode("utf8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid task requirement context") from exc
    if (preamble.get("snapshotId") != task.snapshot_id or preamble.get("profileId") != task.profile_id
            or preamble.get("projectId") != task.project_id):
        raise ValueError("requirement context is stale")
    requirements = {item["requirementId"]: item for item in preamble.get("requirements", [])}
    if not requirements:
        raise ValueError("task has no requirement context")
    existing_anchors = _existing_rtl_anchors(model)
    for unresolved in response["unresolved"]:
        if (not isinstance(unresolved, dict) or set(unresolved) != {"requirementId", "reason"}
                or not isinstance(unresolved["requirementId"], str)
                or unresolved["requirementId"] not in requirements
                or not _utf8_bounded(unresolved["reason"], 1000)
                or not unresolved["reason"].strip()):
            raise ValueError("invalid unresolved task result")

    proposal_fields = {"requirementId", "acceptanceId", "relation", "targetArtifactId", "rangeId",
                       "span", "role", "rationale", "limitations", "confidence"}
    candidates, seen = [], set()
    normalized_ranges = {}
    for proposal in response["proposals"]:
        if not isinstance(proposal, dict) or set(proposal) != proposal_fields:
            raise ValueError("invalid proposal fields")
        req_id, acceptance_id = proposal["requirementId"], proposal["acceptanceId"]
        if (not isinstance(req_id, str) or not ID.fullmatch(req_id)
                or not isinstance(acceptance_id, str) or not ID.fullmatch(acceptance_id)
                or not isinstance(proposal["targetArtifactId"], str)
                or not ID.fullmatch(proposal["targetArtifactId"])
                or not isinstance(proposal["rangeId"], str) or not ID.fullmatch(proposal["rangeId"])
                or not isinstance(proposal["relation"], str)
                or not _utf8_bounded(proposal["role"], 128) or not proposal["role"].strip()
                or not _utf8_bounded(proposal["rationale"], 4000) or not proposal["rationale"].strip()
                or proposal["confidence"] != "candidate"
                or not isinstance(proposal["limitations"], list) or len(proposal["limitations"]) > 100
                or any(not _utf8_bounded(item, 1000) for item in proposal["limitations"])):
            raise ValueError("invalid proposal identity or text fields")
        requirement = requirements.get(req_id)
        if not requirement or proposal["relation"] != "implemented_by":
            raise ValueError("proposal references an unrequested requirement or relation")
        if acceptance_id not in {item.get("id") for item in requirement.get("acceptance", [])}:
            raise ValueError("proposal references an unknown acceptance condition")
        target_id, range_id = proposal["targetArtifactId"], proposal["rangeId"]
        if target_id not in assigned_artifacts or target_id not in searched or (target_id, range_id) not in assigned:
            raise ValueError("proposal target is outside searched context")
        ref, context_bytes = assigned[(target_id, range_id)]
        if ref.artifact_id != target_id or ref.start_line is None:
            raise ValueError("proposal range has no compatible source coordinates")
        span = proposal["span"]
        if (not isinstance(span, dict) or set(span) != {"startLine", "startColumn", "endLine", "endColumn"}
                or any(not isinstance(span[k], int) or isinstance(span[k], bool) for k in span)
                or span["startLine"] < ref.start_line or span["endLine"] > ref.end_line
                or span["startColumn"] < 1 or span["endColumn"] < 1
                or (span["startLine"], span["startColumn"]) >= (span["endLine"], span["endColumn"])):
            raise ValueError("proposal span is outside its assigned range")
        line_count = span["endLine"] - span["startLine"] + 1
        if line_count > 192:
            raise ValueError("proposal span exceeds the verification window")
        source = readers.get(target_id)
        if source is None or target_id not in model.records or model.records[target_id].get("artifactKind") != "rtl":
            raise ValueError("proposal target is not registered RTL")
        text = _span_text(source, span)
        start_offset = source.byte_offset(span["startLine"], span["startColumn"])
        end_offset = source.byte_offset(span["endLine"], span["endColumn"])
        if not ref.start_byte <= start_offset < end_offset <= ref.end_byte:
            raise ValueError("proposal byte span is outside its assigned source range")
        if not text.strip():
            raise ValueError("proposal span is empty")
        context_key = (target_id, range_id)
        if context_key not in normalized_ranges:
            normalized_ranges[context_key] = context_bytes.decode("utf8").replace("\r\n", "\n").replace("\r", "\n")
        normalized_context = normalized_ranges[context_key]
        if text not in normalized_context:
            raise ValueError("proposal source text was not present in assigned context")
        key = (req_id, acceptance_id, target_id, span["startLine"], span["startColumn"],
               span["endLine"], span["endColumn"], proposal["role"])
        if key in seen:
            raise ValueError("duplicate proposal")
        seen.add(key)
        nonce = uuid.uuid4().hex.upper()
        trace_id = "AI-TR-" + nonce
        span_key = tuple(span[key] for key in ("startLine", "startColumn", "endLine", "endColumn"))
        existing_anchor = existing_anchors.get((target_id, span_key))
        if existing_anchor:
            anchor_id, new_anchors = existing_anchor["id"], []
        else:
            anchor_id = "AI-ANC-" + nonce
            new_anchors = [{"schemaVersion": 1, "id": anchor_id,
                            "title": f"AI candidate: {proposal['role']}", "revision": 1,
                            "lifecycle": "draft", "owner": "AI candidate", "kind": "Anchor",
                            "artifact": target_id, "anchorKind": "range",
                            "locator": {"type": "range", "textHash": sha256(text.encode("utf8")).hexdigest()},
                            "snapshot": {"contentHash": source.hash, "span": span}}]
        record = {"schemaVersion": 1, "id": trace_id,
                  "title": f"{requirement.get('title', req_id)} → {model.records[target_id].get('title', target_id)}",
                  "revision": 1, "lifecycle": "draft", "owner": "AI candidate", "kind": "Trace",
                  "from": {"id": req_id}, "relation": "implemented_by", "to": {"id": target_id},
                  "anchors": [{"anchorId": anchor_id, "role": proposal["role"], "order": 0}],
                  "role": proposal["role"], "rationale": proposal["rationale"],
                  "scope": [task.profile_id], "origin": "ai",
                  "proposalMetadata": {"model": assignment.model_id,
                                       "templateVersion": response["templateVersion"],
                                       "generatedAt": response["generatedAt"],
                                       "inputDigest": assignment.input_digest,
                                       "searchedArtifacts": sorted(set(searched))},
                  "extensions": {"taskId": task.task_id, "acceptanceId": acceptance_id,
                                 "limitations": proposal["limitations"],
                                 "confidence": "candidate", "rangeId": range_id,
                                 "newAnchors": new_anchors}}
        # Reuse the same schema and semantic validation as the manual proposal API.
        import reviews
        reviews._proposal(model, record, allow_ast_upgrade=False)
        candidates.append(record)

    return {"taskId": task.task_id, "snapshotId": task.snapshot_id,
            "profileId": task.profile_id, "inputDigest": assignment.input_digest,
            "status": (plan.status if plan.status != "queued" else
                       "proposed" if candidates else "needs_input"),
            "proposals": candidates, "unresolved": response["unresolved"],
            "searchedArtifactIds": sorted(set(searched)),
            "unprocessedRanges": [{"artifactId": ref.artifact_id, "rangeId": ref.range_id,
                                   "startByte": ref.start_byte, "endByte": ref.end_byte,
                                   "digest": ref.digest} for ref in plan.unprocessed],
            "diagnostics": (list(plan.diagnostics) if plan.status != "queued" else
                            [] if candidates else ["model returned no validated proposals"])}


def execute_assignment(model, task, plan, assignment, read_range, adapter: ProviderAdapter, *,
                       external_send_enabled=False, cancelled=None, ai_policy=NO_GATE):
    """Run one routed batch through an injected adapter and validate its draft output.

    This function contains no transport or credential logic. It verifies that the
    injected adapter is the one selected by the immutable plan before materializing
    source data, then applies all response checks before returning candidates.
    """
    if (getattr(adapter, "provider_id", None) != assignment.provider_id
            or getattr(adapter, "model_id", None) != assignment.model_id
            or getattr(adapter, "is_local", None) != assignment.is_local):
        raise ValueError("provider adapter does not match assigned route")
    require_ai_policy(ai_policy, task, adapter, external_send_enabled)
    def check_cancelled():
        if cancelled is not None and cancelled():
            raise source_index.IndexCancelled("RTL assignment canceled before dispatch")
    def checked_read(ref):
        check_cancelled()
        data = read_range(ref)
        check_cancelled()
        return data
    check_cancelled()
    materialized = TaskRouter.materialize(task, plan, assignment, checked_read,
                                          external_send_enabled=external_send_enabled)
    check_cancelled()
    response = adapter.generate(task, materialized)
    check_cancelled()
    return validate_rtl_response(model, task, plan, assignment, materialized, response)


def prepare_change_scope(project, base_commit, target_paths, *, evidence_paths=(), non_targets=()):
    """Pin only explicitly requested files before editing."""
    import change_scope
    targets = [dict(path=p, version=change_scope.file_version(project, p)) for p in target_paths]
    evidence = [dict(path=p, version=change_scope.file_version(project, p)) for p in evidence_paths]
    return change_scope.build_manifest(base_commit, targets, required_evidence=evidence, non_targets=non_targets)


def prepare_bound_change_scope(project, descriptor, target_paths, *, evidence_paths=(), non_targets=()):
    """Prepare an explicitly scoped session without collecting additional files."""
    from sael.analysis.change_session import prepare_session
    return prepare_session(project, descriptor, target_paths, evidence_paths, non_targets)


def check_generated_edit(project, changes, *, allowed_paths=None, base_tree_digest=None, timeout=120,
                         scope_manifest=None, current_base=None, current_context=None, trusted_handoff=None):
    """Check an AI edit only with a host-prepared handoff. Never apply it."""
    from sael.core.candidate_check_handoff import check_handoff
    return check_handoff(project, dict(changes=changes), trusted_handoff,
                         current_base=current_base, timeout=timeout)


def check_legacy_generated_edit(project, changes, *, allowed_paths, base_tree_digest, timeout=120,
                         scope_manifest=None, current_base=None, current_context=None, trusted_handoff=None):
    """Legacy caller-scoped check. Not an authorized AI edit handoff."""
    import ai_change_gate
    if trusted_handoff is not None:
        from sael.core.candidate_check_handoff import check_handoff
        return check_handoff(project, dict(changes=changes), trusted_handoff,
                             current_base=current_base, timeout=timeout)
    if isinstance(scope_manifest, dict) and scope_manifest.get("schema") in ("change-session/1", "change-session/2"):
        from sael.analysis.change_session import verify_session
        check = verify_session(scope_manifest, project, current_context)
        if check["status"] != "verified":
            return dict(status=check["status"], scopeCheck=check, eligible=False, sourceModified=False)
        current_base = current_context["baseCommit"]
        scope_manifest = scope_manifest["manifest"]
    if scope_manifest is not None:
        import change_scope
        check = change_scope.verify_inputs(scope_manifest, project, current_base)
        if check['status'] != 'verified':
            return dict(status=check['status'], scopeCheck=check, eligible=False, sourceModified=False)
        targets = {t['path'] for t in scope_manifest['targets']}
        if any(p not in targets for p in allowed_paths):
            return dict(status='blocked', reason='allowed path outside pinned targets', eligible=False,
                        sourceModified=False)
    return ai_change_gate.gate_candidate(project, dict(changes=changes, allowedPaths=allowed_paths,
                                                      baseTreeDigest=base_tree_digest), timeout=timeout)
