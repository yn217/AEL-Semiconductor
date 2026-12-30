"""EXT-146 candidate: per-unit incremental L1 RTL analysis (additive; MVP paths untouched).

Each top-level design unit is analysed independently, as sv_adapter does for
large files. A unit result is reused only when its exact raw bytes, start
column, adapter version and implementation digest match. Reused results are
rebased to the current byte/line position, so units after an edit keep their
cache entries. Units with preprocessing, diagnostics or a truncated index are
never cached or reused. The result is projected canonically so it can be
compared with a cache-free full analysis.
"""
import copy
import hashlib
import sys
from collections import OrderedDict
from pathlib import Path

from sael.parsers import sv_adapter

_IMPLEMENTATION = hashlib.sha256(
    Path(sv_adapter.__file__).read_bytes() + Path(__file__).read_bytes()).hexdigest()


def _adapter_version():
    import pyslang
    return pyslang.__version__


def _retained_bytes(value):
    seen, pending, size = set(), [value], 0
    while pending:
        item = pending.pop()
        if id(item) in seen:
            continue
        seen.add(id(item))
        size += sys.getsizeof(item)
        if isinstance(item, dict):
            pending.extend(item.keys())
            pending.extend(item.values())
        elif isinstance(item, (list, tuple)):
            pending.extend(item)
    return size


class UnitCache:
    def __init__(self, max_units=10_000, max_bytes=64 * 1024**2):
        if type(max_units) is not int or max_units < 1:
            raise ValueError("max_units must be a positive integer")
        if type(max_bytes) is not int or max_bytes < 1:
            raise ValueError("max_bytes must be a positive integer")
        self.max_units = max_units
        self.max_bytes = max_bytes
        self.entries = OrderedDict()
        self.sizes = {}
        self.bytes = 0

    def get(self, key):
        value = self.entries.get(key)
        if value is not None:
            self.entries.move_to_end(key)
        return value

    def put(self, key, value):
        size = _retained_bytes((key, value))
        if key in self.entries:
            self.bytes -= self.sizes.pop(key)
            del self.entries[key]
        if size > self.max_bytes:
            return
        while self.entries and (len(self.entries) >= self.max_units or self.bytes + size > self.max_bytes):
            oldest, _ = self.entries.popitem(last=False)
            self.bytes -= self.sizes.pop(oldest)
        self.entries[key] = value
        self.sizes[key] = size
        self.bytes += size
        self.entries.move_to_end(key)


def _analyze_unit(source, stream, syntax, start, end, line, column, cancel=None):
    index = sv_adapter.Index(source)
    ok = sv_adapter._parse_unit(index, source, stream, syntax, start, end, line, column, cancel)
    nodes = [dict(locator=dict(n["locator"]), span=dict(n["span"]),
                  startByte=n["startByte"], endByte=n["endByte"]) for n in index.nodes]
    return dict(
        ok=ok, parseLevel=index.parseLevel, diagnostics=list(index.diagnostics),
        nodes=nodes, reads=list(index.assignment_reads), controls=list(index.assignment_controls),
        truncated=index.dependency_hints_truncated, origin=(start, line))


def _rebase(entry, start, line):
    dbyte, dline = start - entry["origin"][0], line - entry["origin"][1]
    result = copy.deepcopy(entry)
    result["origin"] = (start, line)
    for node in result["nodes"]:
        node["startByte"] += dbyte
        node["endByte"] += dbyte
        node["span"]["startLine"] += dline
        node["span"]["endLine"] += dline
    result["reads"] = [(n, a + dbyte, b + dbyte) for n, a, b in result["reads"]]
    result["controls"] = [(n, a + dbyte, b + dbyte) for n, a, b in result["controls"]]
    return result


def analyze(source, cache=None, cancel=None):
    """Return {'units': [...], 'stats': {...}}. cache=None means full analysis."""
    import pyslang  # noqa: F401
    from pyslang import syntax
    version = _adapter_version()
    units, reused, recomputed, uncacheable = [], 0, 0, 0
    with source.path.open("rb") as stream, source.path.open("rb") as scan:
        source.check(stream)
        source.check(scan)
        for start, end, line, column in sv_adapter._large_units(scan, source, cancel):
            stream.seek(start)
            remaining, hasher, cacheable = end - start, hashlib.sha256(), True
            while remaining:
                if cancel is not None and cancel.is_set():
                    raise sv_adapter.IndexCancelled("RTL analysis canceled")
                chunk = stream.read(min(1024 * 1024, remaining))
                if not chunk:
                    raise ValueError("RTL unit ended before its indexed boundary")
                hasher.update(chunk)
                cacheable = cacheable and b"`" not in chunk
                remaining -= len(chunk)
            source.check(stream)
            digest = hasher.hexdigest()
            key = (version, _IMPLEMENTATION, digest, column)
            entry = cache.get(key) if cache is not None and cacheable else None
            if entry is not None:
                entry = _rebase(entry, start, line)
                reused += 1
            else:
                entry = _analyze_unit(source, stream, syntax, start, end, line, column, cancel)
                recomputed += 1
                if not cacheable:
                    uncacheable += 1
                elif cache is not None and entry["ok"] and not entry["diagnostics"] and not entry["truncated"]:
                    cache.put(key, copy.deepcopy(entry))
            units.append(dict(entry, digest=digest, start=start, end=end, line=line, column=column))
    return dict(units=units, stats=dict(
        reused=reused, recomputed=recomputed, uncacheable=uncacheable, total=len(units)))


def projection(result):
    """Canonical comparison form: everything except cache statistics."""
    return [{k: v for k, v in unit.items() if k != "origin"} for unit in result["units"]]
