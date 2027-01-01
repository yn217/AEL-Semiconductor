"""Loopback-only SAEL workbench. Run with python serve.py."""
import json
import os
import hashlib
import gzip
import zlib
import getpass
import base64
import sqlite3
from array import array
from itertools import chain
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor, as_completed, wait, FIRST_COMPLETED
from contextlib import closing, nullcontext, contextmanager, ExitStack
from dataclasses import replace
import re
import secrets
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from sael.source.source_index import version
import sael.integration.security_confidentiality as security_confidentiality
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import sael.source.model_loader as model_loader
from sael.project.project_write_lock import publication_lock
from sael.ai.task_dispatch_budget import TaskBudgetExhausted
import sael.review.reviews as reviews
import sael.ai.task_router as task_router
import sael.source.source_index as source_index
from sael.server.browse import (BrowseIndex, EAGER_LIMIT, IMPLEMENTATION_REF_WINDOW_LIMIT,
                    PATTERN_LINK_DEFER, TRACE_WIRE_LIMIT, TRACE_WINDOW_REF_BUDGET,
                    VERIFIED_WINDOW_LIMIT, SelectionBuildError)
from sael.combination.matrix_index import MatrixBusy, MatrixCancelled, MatrixSearches
from sael.verification.pattern_checkpoint import PatternCheckpoints
from sael.analysis.rtl_result_store import RtlResultStore
from sael.ai.assignment_progress import AssignmentProgress
from sael.source.source_index import Changed, PAGE
from sael.server.wire_cache import WireBusy


@contextmanager
def source_range_reader(sources, limit=8, *, root=None):
    """Reuse bounded file handles within one provider assignment.

    Readers are assignment-local and must not be shared between workers.
    Source identity is checked on both sides of every read.
    """
    if limit < 1:
        raise ValueError("invalid source handle limit")
    opened = OrderedDict()
    positions = {}
    def read_range(ref):
        source = sources.get(ref.artifact_id)
        if source is None:
            raise Changed("source is unavailable")
        stream = opened.get(ref.artifact_id)
        if stream is None:
            if len(opened) >= limit:
                key, oldest = opened.popitem(last=False)
                positions.pop(key, None)
                oldest.close()
            stream = (security_confidentiality.open_under([root], source.path)
                      if root is not None else source.path.open("rb"))
            opened[ref.artifact_id] = stream
        else:
            opened.move_to_end(ref.artifact_id)
        source.check(stream)
        # Buffered seeks can discard read-ahead data. Adjacent ranges already
        # share the correct cursor, while nonsequential requests still seek.
        if positions.get(ref.artifact_id) != ref.start_byte:
            positions.pop(ref.artifact_id, None)
            stream.seek(ref.start_byte)
        positions.pop(ref.artifact_id, None)
        data = stream.read(ref.size_bytes)
        positions[ref.artifact_id] = ref.start_byte + len(data)
        source.check(stream)
        if len(data) != ref.size_bytes:
            raise Changed("source range is incomplete")
        return data
    try:
        yield read_range
    finally:
        for stream in opened.values():
            stream.close()

_repository_root = Path(__file__).resolve().parents[3]
ROOT = (_repository_root if (_repository_root / "viewer" / "app" / "index.html").is_file()
        else Path(__file__).resolve().parents[2])
from sael.server.viewer_paths import resolve_static, CANONICAL_URLS, LEGACY_URLS
PROJECT = ROOT / "examples/sync_fifo"
STATIC = {"/"} | CANONICAL_URLS | LEGACY_URLS
INIT = threading.Lock()


class SourceUnavailable(ValueError):
    """A previously published, still registered source cannot be indexed."""
ELABORATION_SLOT = threading.BoundedSemaphore(1)
IMPACT_PATH_LIMIT = 100
MAX_PARALLEL_ASSIGNMENTS_PER_JOB = 2
MAX_PROVIDER_PARALLELISM_PER_JOB = 16


class _PatternCanceled(Exception):
    pass
PLAN_CHUNK_BYTES = 256 * 1024
MAX_PLAN_BYTES = 512 * 1024 * 1024
MAX_CHECKPOINT_BYTES = 16 * 1024 * 1024


def _store_chunked_plan(db, job_id, task, plan):
    """Store a compressed plan in bounded SQLite rows within the caller's transaction."""
    compressor = zlib.compressobj()
    digest, pending, total, count = hashlib.sha256(), bytearray(), 0, 0
    db.execute("DELETE FROM rtl_job_plan_chunks WHERE job_id=?", (job_id,))

    def emit(data):
        nonlocal count
        pending.extend(data)
        while len(pending) >= PLAN_CHUNK_BYTES:
            db.execute("INSERT INTO rtl_job_plan_chunks VALUES(?,?,?)",
                       (job_id, count, bytes(pending[:PLAN_CHUNK_BYTES])))
            del pending[:PLAN_CHUNK_BYTES]
            count += 1

    def write(raw):
        nonlocal total
        total += len(raw)
        if total > MAX_PLAN_BYTES:
            raise ValueError("RTL plan exceeds the 512 MiB logical size limit")
        digest.update(raw)
        emit(compressor.compress(raw))
    for part in _iter_task_plan_json(task, plan):
        write(part.encode("utf8"))
    emit(compressor.flush())
    if pending:
        db.execute("INSERT INTO rtl_job_plan_chunks VALUES(?,?,?)", (job_id, count, bytes(pending)))
        count += 1
    return json.dumps({"storage": "zlib-chunks-v1", "bytes": total, "chunks": count,
                       "sha256": digest.hexdigest()}, separators=(",", ":"))


def _task_slice_position_lookup(task):
    """Reuse the task's compact dense index for checkpoint serialization."""
    groups = task._dense_slice_index
    if groups is None:
        ordered = task.__dict__.get("_sorted_slice_index")
        if ordered is not None:
            def position_of(ref):
                group = ordered.get(ref.artifact_id)
                index = group.position(ref.range_id) if group is not None else None
                if index is None or task.slices[index] != ref:
                    raise KeyError(ref)
                return index
            return position_of
        positions = {item: index for index, item in enumerate(task.slices)}
        return positions.__getitem__

    def position_of(ref):
        group = groups.get(ref.artifact_id)
        prefix, separator, suffix = ref.range_id.rpartition("-")
        if (group is None or not separator or prefix != group[0] or len(suffix) != 8
                or not suffix.isascii() or not suffix.isdecimal()):
            raise KeyError(ref)
        number = int(suffix)
        positions = group[1]
        if number >= len(positions) or not positions[number]:
            raise KeyError(ref)
        index = positions[number] - 1
        if task.slices[index] != ref:
            raise KeyError(ref)
        return index
    return position_of


def _iter_task_plan_json(task, plan):
    """Stream the compact v3 wire format without copying all ranges."""
    from itertools import islice
    dump = lambda value: json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    position_of = _task_slice_position_lookup(task)

    def array(values):
        yield "["
        iterator, first = iter(values), True
        while batch := list(islice(iterator, 256)):
            if not first:
                yield ","
            yield dump(batch)[1:-1]
            first = False
        yield "]"

    header = {"task_id": task.task_id, "kind": task.kind, "project_id": task.project_id,
              "snapshot_id": task.snapshot_id, "profile_id": task.profile_id}
    yield '{"formatVersion":3,"task":' + dump(header)[:-1] + ',"slices":'
    yield from array(_pack_context_slice(item) for item in task.slices)
    yield ',"sensitivity":' + dump(task.sensitivity) + ',"external_allowed":' + dump(task.external_allowed)
    yield ',"preamble":' + dump(base64.b64encode(task.preamble).decode("ascii"))
    if task.heavy_ranges is not None:
        yield ',"heavyIndices":'
        yield from array(i for i, ref in enumerate(task.slices)
                         if (ref.artifact_id, ref.range_id) in task.heavy_ranges)
    if task.heavy_artifacts:
        yield ',"heavyArtifacts":' + dump(sorted(task.heavy_artifacts))
    yield '},"plan":'
    yield dump({"task_id": plan.task_id, "snapshot_id": plan.snapshot_id, "status": plan.status})[:-1] + ',"assignments":'
    yield "["
    for index, item in enumerate(plan.assignments):
        if index:
            yield ","
        header = {"provider_id": item.provider_id, "model_id": item.model_id}
        yield dump(header)[:-1] + ',"sliceIndices":'
        yield from array(position_of(ref) for ref in item.slices)
        tail = {"context_bytes": item.context_bytes, "input_digest": item.input_digest,
                "preamble_digest": item.preamble_digest, "is_local": item.is_local}
        yield "," + dump(tail)[1:]
    yield "]"
    yield ',"unprocessedIndices":'
    yield from array(position_of(item) for item in plan.unprocessed)
    yield ',"diagnostics":' + dump(list(plan.diagnostics)) + ',"task_digest":' + dump(plan.task_digest) + '}}'


class _DecodedContextSlices:
    def __init__(self, slices):
        self.slices = slices


def _read_checkpoint_slices(items):
    """Keep canonical sequential v3 ranges compact during JSON decoding."""
    from itertools import chain
    iterator = iter(items)
    first = next(iterator, None)
    if first is None:
        return []
    if not isinstance(first, list) or len(first) != 8 or not isinstance(first[1], str):
        return list(chain((first,), iterator))
    prefix, sep, suffix = first[1].rpartition("-")
    if (not sep or suffix != "00000000" or any(type(first[i]) is not int for i in (2, 3, 5, 6, 7))):
        return list(chain((first,), iterator))
    builder = task_router._ContextSliceBuilder(first[0], prefix)
    for index, row in enumerate(chain((first,), iterator)):
        if (not isinstance(row, list) or len(row) != 8 or row[0] != first[0]
                or row[1] != f"{prefix}-{index:08d}"
                or any(type(row[i]) is not int or not 0 <= row[i] < 2**64 for i in (2, 3, 5, 6, 7))):
            return list(chain((_pack_context_slice(ref) for ref in builder.finish()), (row,), iterator))
        builder.append(task_router.ContextSlice(*row))
    return _DecodedContextSlices(builder.finish())


def _load_chunked_plan(db, job_id, descriptor):
    size, count = descriptor.get("bytes"), descriptor.get("chunks")
    if (type(size) is not int or not 0 < size <= MAX_PLAN_BYTES or type(count) is not int
            or not 0 < count <= MAX_PLAN_BYTES // PLAN_CHUNK_BYTES + 1):
        raise ValueError("invalid RTL plan descriptor")
    def chunks():
        decompressor, digest, seen, total = zlib.decompressobj(), hashlib.sha256(), 0, 0
        for ordinal, chunk in db.execute("SELECT ordinal,payload FROM rtl_job_plan_chunks WHERE job_id=? ORDER BY ordinal", (job_id,)):
            if ordinal != seen or not isinstance(chunk, bytes) or len(chunk) > PLAN_CHUNK_BYTES or seen >= count:
                raise ValueError("invalid RTL plan chunk")
            seen += 1
            while chunk:
                part = decompressor.decompress(chunk, min(PLAN_CHUNK_BYTES, size - total + 1))
                chunk = decompressor.unconsumed_tail
                total += len(part)
                if total > size or decompressor.unused_data:
                    raise ValueError("invalid compressed RTL plan")
                digest.update(part)
                if part:
                    yield part
        if not decompressor.eof or seen != count or total != size or digest.hexdigest() != descriptor.get("sha256"):
            raise ValueError("RTL plan checksum mismatch")

    from sael.server.checkpoint_stream import CheckpointReader
    return CheckpointReader(chunks(), _read_checkpoint_slices).document()


def _pack_checkpoint_data(data, task):
    """Store repeated unprocessed range metadata as indices into the immutable task."""
    if not isinstance(data, dict) or "unprocessedRanges" not in data:
        return data, None
    ranges = data["unprocessedRanges"]
    indices = task.range_positions((item.get("artifactId"), item.get("rangeId"))
                                   for item in ranges) if ranges else []
    for item, index in zip(ranges, indices):
        ref = task.slices[index]
        if item != {"artifactId": ref.artifact_id, "rangeId": ref.range_id, "startByte": ref.start_byte,
                    "endByte": ref.end_byte, "digest": ref.digest}:
            raise ValueError("unprocessed range does not match the task")
    packed = dict(data)
    del packed["unprocessedRanges"]
    return packed, indices


def _unpack_checkpoint_data(data, indices, task):
    if indices is None:
        return data
    if (not isinstance(data, dict) or not isinstance(indices, list)
            or any(type(i) is not int or not 0 <= i < len(task.slices) for i in indices)):
        raise ValueError("invalid checkpoint range indices")
    return dict(data, unprocessedRanges=[{"artifactId": task.slices[i].artifact_id,
        "rangeId": task.slices[i].range_id, "startByte": task.slices[i].start_byte,
        "endByte": task.slices[i].end_byte, "digest": task.slices[i].digest} for i in indices])


def _checkpoint_ref_indices(refs, task):
    """Encode internal immutable ranges without expanding wire dictionaries."""
    refs = refs if isinstance(refs, (tuple, list)) else tuple(refs)
    if not refs:
        return []
    indices = task.range_positions((ref.artifact_id, ref.range_id) for ref in refs)
    if any(task.slices[index] != ref for index, ref in zip(indices, refs)):
        raise ValueError("unprocessed range does not match the task")
    return indices


def _range_wire(ref):
    return {"artifactId": ref.artifact_id, "rangeId": ref.range_id,
            "startByte": ref.start_byte, "endByte": ref.end_byte, "digest": ref.digest}


def _rtl_job_range_page(job, start, size):
    if not 0 <= start <= 10**9 or not 1 <= size <= 100:
        raise ValueError("invalid range page")
    if job["state"] not in {"completed", "canceled", "stale"}:
        raise Changed("range results are not ready")
    refs = job.get("_unprocessedRefs")
    if refs is not None:
        return dict(start=start, total=len(refs), items=[dict(_range_wire(r), startLine=r.start_line,
            endLine=r.end_line) for r in refs[start:start+size]])
    # Older checkpoints may already contain expanded ranges.
    rows = (job.get("data") or {}).get("unprocessedRanges", [])
    return dict(start=start, total=len(rows), items=rows[start:start+size])


def rtl_checkpoint_due(completed_since_write, elapsed_seconds):
    """Bound replay after a crash while batching fast assignment checkpoints."""
    return completed_since_write >= 8 or elapsed_seconds >= 1.0


def order_rtl_proposals(proposals, slices, *, task=None):
    """Restore task order after provider batches group non-adjacent ranges."""
    def key(item):
        return (item.get("to", {}).get("id"), item.get("extensions", {}).get("rangeId"))
    dense = task._dense_slice_index if task is not None else None
    if dense is not None:
        def dense_position(item):
            artifact, range_id = key(item)
            group = dense.get(artifact)
            if group is None or not isinstance(range_id, str):
                return len(slices)
            prefix, separator, suffix = range_id.rpartition("-")
            if (not separator or prefix != group[0] or len(suffix) != 8
                    or not suffix.isascii() or not suffix.isdecimal()):
                return len(slices)
            number = int(suffix)
            positions = group[1]
            return positions[number] - 1 if number < len(positions) and positions[number] else len(slices)
        proposals.sort(key=dense_position)
        return
    wanted = {key(item) for item in proposals}
    positions = {}
    for position, ref in (enumerate(slices) if wanted else ()):
        identity = ref.artifact_id, ref.range_id
        if identity in wanted:
            positions[identity] = position
            if len(positions) == len(wanted):
                break
    proposals.sort(key=lambda item: positions.get(key(item), len(slices)))


def bounded_assignments(pool, execute, assignments, limit=MAX_PARALLEL_ASSIGNMENTS_PER_JOB, before_submit=None,
                        stop_requested=None):
    """Yield completed work with at most limit submitted futures retained."""
    if limit < 1:
        raise ValueError("assignment concurrency must be positive")
    work = iter(enumerate(assignments))
    pending = {}
    exhausted = False
    while pending or not exhausted:
        if stop_requested is not None and stop_requested():
            exhausted = True
        while len(pending) < limit and not exhausted:
            try:
                index, assignment = next(work)
            except StopIteration:
                exhausted = True
            else:
                if before_submit is not None:
                    before_submit()
                pending[pool.submit(execute, assignment)] = index
        if pending:
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                yield pending.pop(future), future


def ordered_assignment_batches(pool, execute, assignments, limit=MAX_PARALLEL_ASSIGNMENTS_PER_JOB,
                               before_submit=None, stop_requested=None):
    """Refill idle workers while yielding contiguous results in source order.

    Bound both submitted work and completed replies behind a slow assignment.
    """
    if limit < 1:
        raise ValueError("assignment concurrency must be positive")
    pending, ready = {}, {}
    assignments = iter(assignments)
    exhausted = False
    submitted = offset = 0
    stopping = False
    while not exhausted or offset < submitted:
        if stop_requested is not None and stop_requested():
            stopping = True
        while (offset not in ready and len(pending) < limit
               and not stopping and not exhausted and submitted < offset + 2 * limit):
            if stop_requested is not None and stop_requested():
                stopping = True
                break
            try:
                assignment = next(assignments)
            except StopIteration:
                exhausted = True
                break
            if before_submit is not None:
                before_submit()
            pending[pool.submit(execute, assignment)] = submitted
            submitted += 1
        if (stopping or exhausted) and offset == submitted:
            return
        if offset not in ready:
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                ready[pending.pop(future)] = future
            continue
        batch = []
        while offset in ready:
            batch.append((offset, ready.pop(offset)))
            offset += 1
        yield offset, batch


class IndexedAssignments:
    """A compact view of unfinished assignments, preserving their original indices."""

    def __init__(self, assignments, indices):
        self.assignments = assignments
        self.indices = indices

    def __len__(self):
        return len(self.indices)

    def __getitem__(self, index):
        return self.assignments[self.indices[index]]


def provider_ordered_batches(pool, execute, assignments, capacities, limit, before_submit=None, stop_requested=None):
    """Schedule an indexed plan across providers and yield results in plan order.

    Compact provider queues prevent a long run of one provider from hiding
    another. Completed replies waiting for an earlier result are bounded.
    """
    if limit < 1 or any(value < 1 for value in capacities.values()):
        raise ValueError("assignment concurrency must be positive")
    queues = {}
    position_type = 'I' if len(assignments) < 2**32 else 'Q'
    for index, assignment in enumerate(assignments):
        provider = assignment.provider_id
        if provider not in queues:
            queues[provider] = array(position_type)
        queues[provider].append(index)
    cursors = dict.fromkeys(queues, 0)
    active = dict.fromkeys(queues, 0)
    pending, ready = {}, {}
    offset = outstanding = 0
    while offset < len(assignments):
        stopping = stop_requested is not None and stop_requested()
        if stopping and not pending:
            if ready:
                yield len(assignments), sorted(ready.items())
            return
        while not stopping and len(pending) < limit:
            eligible = []
            for provider, queue in queues.items():
                cursor = cursors[provider]
                if cursor < len(queue) and active[provider] < capacities.get(provider, 1):
                    index = queue[cursor]
                    if outstanding < 2 * limit or index == offset:
                        eligible.append((index, provider))
            if not eligible:
                break
            index, provider = min(eligible)
            if before_submit is not None:
                before_submit()
            cursors[provider] += 1
            active[provider] += 1
            outstanding += 1
            pending[pool.submit(execute, assignments[index])] = (index, provider)
        if offset not in ready:
            if not pending:
                return
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                index, provider = pending.pop(future)
                active[provider] -= 1
                ready[index] = future
            continue
        batch = []
        while offset in ready:
            batch.append((offset, ready.pop(offset)))
            offset += 1
            outstanding -= 1
        yield offset, batch


def stop_on_task_budget(execute, stopped):
    def guarded(assignment):
        try:
            return execute(assignment)
        except TaskBudgetExhausted:
            stopped.set()
            raise
    return guarded


def _pack_context_slice(item):
    return [item.artifact_id, item.range_id, item.start_byte, item.end_byte, item.digest,
            item.start_line, item.end_line, item.json_text_bytes]


def _serialize_task_plan(task, plan):
    position_of = _task_slice_position_lookup(task)
    return {
        "formatVersion": 3,
        "task": {"task_id": task.task_id, "kind": task.kind, "project_id": task.project_id,
            "snapshot_id": task.snapshot_id, "profile_id": task.profile_id,
            "slices": [_pack_context_slice(item) for item in task.slices], "sensitivity": task.sensitivity,
            "external_allowed": task.external_allowed,
            "preamble": base64.b64encode(task.preamble).decode("ascii"),
            **({"heavyIndices": [i for i, ref in enumerate(task.slices)
                if (ref.artifact_id, ref.range_id) in task.heavy_ranges]}
               if task.heavy_ranges is not None else {}),
            **({"heavyArtifacts": sorted(task.heavy_artifacts)} if task.heavy_artifacts else {})},
        "plan": {"task_id": plan.task_id, "snapshot_id": plan.snapshot_id,
            "status": plan.status, "assignments": [{"provider_id": item.provider_id,
                "model_id": item.model_id, "sliceIndices": [position_of(ref) for ref in item.slices],
                "context_bytes": item.context_bytes, "input_digest": item.input_digest,
                "preamble_digest": item.preamble_digest, "is_local": item.is_local}
                for item in plan.assignments],
            "unprocessedIndices": [position_of(item) for item in plan.unprocessed],
            "diagnostics": list(plan.diagnostics), "task_digest": plan.task_digest}}


def _rtl_plan_page(plan, adapters, start=0, size=50, assignment=None, unprocessed=False):
    if not 0 <= start <= 10**9 or not 1 <= size <= 100:
        raise ValueError("invalid plan page")
    if unprocessed and assignment is not None:
        raise ValueError("choose assignment or unprocessed ranges")
    if unprocessed or assignment is not None:
        if unprocessed:
            ranges = plan.unprocessed
        else:
            if not 0 <= assignment < len(plan.assignments):
                raise ValueError("invalid assignment index")
            ranges = plan.assignments[assignment].slices
        return {"start": start, "total": len(ranges), "items": [
            {"artifactId": r.artifact_id, "rangeId": r.range_id, "startByte": r.start_byte,
             "endByte": r.end_byte, "startLine": r.start_line, "endLine": r.end_line,
             "digest": r.digest} for r in ranges[start:start + size]]}
    return {"start": start, "total": len(plan.assignments), "items": [
        {"index": i, "providerId": a.provider_id, "modelId": a.model_id,
         "isLocal": a.is_local, "contextBytes": a.context_bytes, "inputDigest": a.input_digest,
         "rangeCount": len(a.slices), "executionAvailable": a.provider_id in adapters}
        for i, a in enumerate(plan.assignments[start:start + size], start)]}


def _deserialize_task_plan(value):
    task_value, plan_value = value["task"], value["plan"]
    context_slice = task_router.ContextSlice
    version = value.get("formatVersion", 1)
    if type(version) is not int or version not in (1, 2, 3):
        raise ValueError("unsupported task checkpoint format")
    artifact_ids = {}
    def decode_slice(item):
        if version == 3:
            if not isinstance(item, list) or len(item) != 8:
                raise ValueError("invalid compact checkpoint slice")
            artifact = item[0]
            # JSON decoding creates a separate string for each occurrence.
            # Share bounded artifact IDs across restored ranges.
            if isinstance(artifact, str) and len(artifact) <= 256:
                if artifact in artifact_ids:
                    artifact = artifact_ids[artifact]
                elif len(artifact_ids) < 4096:
                    artifact_ids[artifact] = artifact
            return context_slice(artifact, *item[1:])
        return context_slice(**item)
    raw_slices = task_value["slices"]
    packed = False
    if version == 3 and isinstance(raw_slices, list) and len(raw_slices) > 4096:
        first = raw_slices[0]
        if isinstance(first, list) and len(first) == 8 and isinstance(first[1], str):
            prefix, sep, suffix = first[1].rpartition("-")
            if sep and suffix == "00000000":
                packed = all(isinstance(row, list) and len(row) == 8 and row[0] == first[0]
                             and row[1] == f"{prefix}-{i:08d}"
                             and all(type(n) is int and 0 <= n < 2**64 for n in
                                     (row[2], row[3], row[5], row[6], row[7]))
                             for i, row in enumerate(raw_slices))
    if isinstance(raw_slices, _DecodedContextSlices):
        if version != 3:
            raise ValueError("invalid compact checkpoint format")
        slices = raw_slices.slices
    elif packed:
        builder = task_router._ContextSliceBuilder(first[0], prefix)
        for item in raw_slices:
            builder.append(decode_slice(item))
        slices = builder.finish()
    else:
        slices = tuple(decode_slice(item) for item in raw_slices)
    heavy = task_value.get("heavyIndices")
    if heavy is not None:
        if not isinstance(heavy, (list, array)):
            raise ValueError("invalid checkpoint routing indices")
        seen = bytearray(len(slices))
        for i in heavy:
            if type(i) is not int or not 0 <= i < len(slices) or seen[i]:
                raise ValueError("invalid checkpoint routing indices")
            seen[i] = 1
        del seen
        def routing_keys():
            return ((slices[i].artifact_id, slices[i].range_id) for i in heavy)
        try:
            heavy = task_router.compact_heavy_ranges(routing_keys())
        except ValueError:
            # Older checkpoints can contain arbitrary, non-generated range IDs.
            heavy = frozenset(routing_keys())
    artifacts = task_value.get("heavyArtifacts", [])
    if (not isinstance(artifacts, list) or any(not isinstance(a, str) for a in artifacts)
            or len(set(artifacts)) != len(artifacts) or artifacts and version < 3):
        raise ValueError("invalid checkpoint routing artifacts")
    task = task_router.TaskRequest(task_value["task_id"], task_value["kind"],
        task_value["project_id"], task_value["snapshot_id"], task_value["profile_id"],
        slices,
        task_value["sensitivity"], task_value["external_allowed"],
        base64.b64decode(task_value["preamble"], validate=True), heavy, frozenset(artifacts))
    def indexed_slices(indices):
        if not isinstance(indices, (list, array)) or any(type(i) is not int or not 0 <= i < len(task.slices)
                                                for i in indices):
            raise ValueError("invalid checkpoint slice index")
        if len(indices) >= 4096:
            positions = array("I" if len(task.slices) < 2**32 else "Q", indices)
            return task_router._OrderedSliceView(task.slices, positions)
        return tuple(task.slices[i] for i in indices)
    def assignment_slices(item):
        return (indexed_slices(item["sliceIndices"]) if version >= 2 else
                tuple(context_slice(**ref) for ref in item["slices"]))
    assignments = tuple(task_router.Assignment(item["provider_id"], item["model_id"],
        assignment_slices(item), item["context_bytes"],
        item["input_digest"], item["preamble_digest"], item["is_local"])
        for item in plan_value["assignments"])
    plan = task_router.RoutePlan(plan_value["task_id"], plan_value["snapshot_id"],
        plan_value["status"], assignments,
        (indexed_slices(plan_value["unprocessedIndices"]) if version >= 2 else
         tuple(context_slice(**item) for item in plan_value["unprocessed"])),
        tuple(plan_value["diagnostics"]), plan_value["task_digest"])
    if task.digest != plan.task_digest or task.snapshot_id != plan.snapshot_id:
        raise ValueError("persisted task checkpoint digest is invalid")
    return task, plan


def requires_trace_windows(rows):
    """Bound eager payloads when a small project has many trace ranges."""
    counts = {}
    total_refs = 0
    for row in rows:
        if row.get("kind") != "Trace":
            continue
        if row.get("reviewState") in ("rejected", "stale"):
            continue
        # The eager snapshot includes every trace, even if each owner is small.
        total_refs += len(row.get("anchors", ()))
        if total_refs > TRACE_WINDOW_REF_BUDGET:
            return True
        relation = row.get("relation")
        if relation in ("observed_by", "realized_by"):
            group, limit = "pattern", PATTERN_LINK_DEFER
        elif relation == "implemented_by":
            group, limit = "implementation", IMPLEMENTATION_REF_WINDOW_LIMIT
        elif relation == "verified_by":
            owner = row.get("from", {}).get("id")
            if len(row.get("anchors", ())) > TRACE_WIRE_LIMIT:
                return True
            count_key = "verification_edges", owner
            counts[count_key] = counts.get(count_key, 0) + 1
            if counts[count_key] > VERIFIED_WINDOW_LIMIT:
                return True
            group, limit = "verification_ranges", TRACE_WINDOW_REF_BUDGET
        else:
            continue
        owner = row.get("from", {}).get("id")
        key = group, owner
        counts[key] = counts.get(key, 0) + len(row.get("anchors", ()))
        if counts[key] > limit:
            return True
    return False


def excluded_rtl_links(records, profile):
    """Count direct implementation links outside the selected profile."""
    counts = {}
    for record in records.values():
        if (record.get("kind") == "Trace" and record.get("relation") == "implemented_by"
                and profile not in record.get("scope", [])):
            owner = record["from"]["id"]
            counts[owner] = counts.get(owner, 0) + 1
    return counts


def display_records(model, *, compact_reviews=False):
    inline_budget = 512 * 1024
    excluded = excluded_rtl_links(model.records, model.profile) if len(model.profiles) > 1 else {}
    for key, record in model.records.items():
        # Most record kinds are already immutable snapshot data and need no
        # display-only fields. Share those dictionaries with the model rather
        # than duplicating every row while building a large BrowseIndex.
        item = record
        kind = record["kind"]
        if kind == "Artifact":
            src = model.sources.get(key)
            if not src:
                continue
            item = record.copy()
            item.update(hash=src.hash, lines=src.lines)
            if src.lines <= PAGE and src.stamp[2] <= min(65536, inline_budget) and item["artifactKind"] in ("rtl","spec","sva"):
                inline_budget -= src.stamp[2]
                item["text"] = "\n".join(src.read(1, src.lines))
        elif kind == "Anchor":
            artifact = model.records.get(record["artifact"])
            if artifact and artifact.get("kind") == "Artifact" and model.profile not in artifact.get("profiles", []):
                # Anchors belonging to another profile are absent from this
                # snapshot's source set and cannot be navigated here.
                continue
            item = record.copy()
            item["valid"] = key in model.resolved
            if key in model.anchor_spans:
                item["snapshot"] = dict(item["snapshot"], span=model.anchor_spans[key])
        elif kind == "Trace":
            if model.profile not in item["scope"]:
                continue
            item = record.copy()
            item.update(reviews.describe(model, item, include_digest=not compact_reviews))
        elif kind == "VerificationPattern":
            item = record.copy()
            item.update(reviews.describe(model, item, include_digest=not compact_reviews))
        elif kind == "Requirement":
            if model.profile not in item["applicability"]["profiles"]:
                continue
            item = record.copy()
            item["execution"] = getattr(model,"execution",{}).get(key,"not_run")
            item["executionAudit"] = getattr(model, "execution_audit", {}).get(key)
            if key in excluded:
                item["outOfProfileRtlLinkCount"] = excluded[key]
        elif kind == "EvidenceRun":
            item = record.copy()
            item["freshness"] = getattr(model,"runs",{}).get(key,"unknown")
        elif kind == "VerificationObligation" and model_loader.approved_na(model, record):
            item = dict(record, naApproved=True)
        elif kind == "Component":
            if model.profile not in record.get("profiles", []):
                continue
            compiled = model.typed_components.get(key)
            if compiled is not None:
                item = record.copy()
                item["typedComponent"] = compiled
        yield item


def review_wire_records(model, rows):
    """Restore review digests only for the bounded page sent to a client."""
    return [dict(row, targetDigest=model.target_digest(row["id"]))
            if row.get("kind") in {"Trace", "VerificationPattern"} and "targetDigest" not in row
            else row for row in rows]


def review_wire_page(model, page):
    return dict(page, records=review_wire_records(model, page["records"]))


def snapshot(project=PROJECT):
    model = model_loader.load(project)
    return list(display_records(model)), model.sources


class RestoredJobStore(OrderedDict):
    """Load persisted RTL plans only when a specific job is requested."""
    def __init__(self, loader):
        super().__init__()
        self.loader = loader
        self.load_lock = threading.RLock()

    def __getitem__(self, key):
        with self.load_lock:
            item = super().__getitem__(key)
            if item.get("_restorePending") or item.get("_restorePatternPending"):
                item = self.loader(key)
                if item is None:
                    OrderedDict.__delitem__(self, key)
                    raise KeyError(key)
                super().__setitem__(key, item)
            return item

    def get(self, key, default=None):
        try:
            return self[key]
        except KeyError:
            return default


class SnapshotTaskAdapter:
    """Recheck the published snapshot immediately before provider dispatch."""
    def __init__(self, adapter, check, budget=None, ai_policy=None, policy_approval_authority=None):
        self._adapter = adapter
        self._check = check
        self._budget = budget
        self.ai_policy = ai_policy if ai_policy is not None else getattr(adapter, 'ai_policy', None)
        self.policy_approval_authority = policy_approval_authority or getattr(adapter, 'policy_approval_authority', None)

    def __getattr__(self, name):
        return getattr(self._adapter, name)

    def generate(self, *args, **kwargs):
        self._check()
        if self._budget is not None:
            task = args[0] if args else kwargs["task"]
            # Reserve the maximum number of HTTP attempts, including retries.
            attempts = 1 + getattr(self._adapter, "max_retries", 0)
            tokens = getattr(self._adapter, "max_output_tokens", None)
            self._budget.reserve(task, attempts, tokens * attempts if type(tokens) is int and tokens > 0 else None)
        return self._adapter.generate(*args, **kwargs)


class State:
    def __init__(self, server):
        from sael.server.wire_cache import WireCache
        self.project = server.project
        self.source_wire_cache = WireCache(max_bytes=16 * 1024**2, max_entries=256)
        self.relocation_slots = threading.BoundedSemaphore(2)
        self.task_wire_cache = WireCache(max_bytes=8 * 1024**2, max_entries=16)
        from sael.source.source_archive import SourceArchive
        self.archive = SourceArchive(self.project)
        self.profile = getattr(server, "profile", None)
        self.token = secrets.token_urlsafe(32)
        # Public lifecycle identifier. Never derive this from the write token.
        self.instance_id = secrets.token_hex(16)
        self.lock = threading.Lock()
        self.index_commit_lock = threading.Lock()
        # Snapshot-local API views can be initialized while a new index is
        # being built under the write lock.
        self.view_lock = threading.Lock()
        self.timeline_index_lock = threading.Lock()
        self.timeline_indexes = OrderedDict()
        self.impact_report_lock = threading.Lock()
        self.verification_inventory_lock = threading.Lock()
        self.verification_inventories = OrderedDict()
        self.registered_coverage_indexes = OrderedDict()
        self.impact_reports = OrderedDict()
        self.impact_builds = {}
        self.impact_build_slots = threading.BoundedSemaphore(2)
        self.global_catalog_lock = threading.Lock()
        self.versions = ()
        self.retired_snapshot_ids = []
        self.busy = False
        self.problem = False
        self.checked = 0
        self.content_checked = time.monotonic()
        self.index_job_id = None
        self.index_state = "idle"
        self.index_cancel = None
        self.index_thread = None
        self.probe_thread = None
        self.probing = False
        self.index_jobs = OrderedDict()
        self.suppressed_signature = None
        self.task_providers = tuple(getattr(server, "task_providers", ()))
        self.task_adapters = dict(getattr(server, "task_adapters", {}))
        self.ai_work_policy = getattr(server, "ai_work_policy", None)
        self.policy_approval_authority = getattr(server, "policy_approval_authority", None)
        self.send_policy = getattr(server, "send_policy", None)
        # Injected local adapters may wrap non-thread-safe in-process models.
        # Remote HTTP adapters are stateless and can use the bounded worker pool.
        self.local_adapter_locks = {spec.provider_id: threading.Lock()
                                    for spec in self.task_providers if spec.is_local}
        self.provider_slots = {spec.provider_id: threading.BoundedSemaphore(spec.max_concurrent_requests)
                               for spec in self.task_providers if not spec.is_local}
        self.provider_load_lock = threading.Lock()
        self.provider_load = {}
        self.external_send_enabled = getattr(server, "external_send_enabled", False) is True
        self.task_lock = threading.RLock()
        self.task_slots = threading.BoundedSemaphore(2)
        self.search_slots = threading.BoundedSemaphore(4)
        self.source_searches = MatrixSearches()
        self.definition_slots = threading.BoundedSemaphore(2)
        from sael.ai.definition_jobs import DefinitionJobs
        self.definition_jobs = DefinitionJobs()
        from sael.ai.elaboration_jobs import ElaborationJobs
        self.elaboration_jobs = ElaborationJobs(ELABORATION_SLOT)
        self.task_plans = OrderedDict()
        self._attached_task_model = None
        self.task_jobs = RestoredJobStore(self._restore_one_job)
        self.plan_jobs = OrderedDict()
        self.plan_job_slots = threading.BoundedSemaphore(1)
        configured_task_cache = getattr(server, "task_cache", None)
        self.task_cache = (Path(configured_task_cache) if configured_task_cache else
                           source_index.cache_dir(self.project) / "task-jobs-v1.sqlite")
        self.task_cache.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        import os
        from sael.ai.task_dispatch_budget import TaskDispatchBudget
        request_limit = os.environ.get("SAEL_MAX_TASK_REQUESTS")
        output_limit = os.environ.get("SAEL_MAX_TASK_OUTPUT_TOKENS")
        self.task_dispatch_budget = TaskDispatchBudget(
            self.task_cache, int(request_limit) if request_limit is not None else None,
            int(output_limit) if output_limit is not None else None)
        with closing(connect_cache(self.task_cache)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS rtl_jobs (job_id TEXT PRIMARY KEY, updated REAL NOT NULL, payload TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS rtl_job_plans (job_id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS rtl_job_plan_chunks (job_id TEXT NOT NULL, ordinal INTEGER NOT NULL, payload BLOB NOT NULL, PRIMARY KEY(job_id,ordinal))")
            db.execute("CREATE TABLE IF NOT EXISTS rtl_job_summaries (job_id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        self.pattern_checkpoints = PatternCheckpoints(self.task_cache)
        self.rtl_results = RtlResultStore(self.task_cache)
        self._restore_task_jobs()
        for job_id, summary in self.pattern_checkpoints.summaries():
            if job_id not in self.task_jobs:
                self.task_jobs[job_id] = dict(summary, _restorePatternPending=True)
        for spec in self.task_providers:
            adapter = self.task_adapters.get(spec.provider_id)
            if adapter is not None and (getattr(adapter, "provider_id", None) != spec.provider_id
                    or getattr(adapter, "model_id", None) != spec.model_id
                    or getattr(adapter, "is_local", None) != spec.is_local):
                raise ValueError("provider adapter does not match its registered specification")

    def timeline_index(self, model, axis):
        from sael.analysis.transaction_timeline import KINDS, TimelineIndex
        key = (model.snapshot_id, model.profile, axis)
        with self.timeline_index_lock:
            if key not in self.timeline_indexes:
                records = (r for kind in KINDS for r in model.by_kind.get(kind, []))
                self.timeline_indexes[key] = TimelineIndex(model.snapshot_id, model.profile, records, axis)
                while len(self.timeline_indexes) > 4:
                    self.timeline_indexes.popitem(last=False)
            self.timeline_indexes.move_to_end(key)
            return self.timeline_indexes[key]

    def routing_providers(self):
        # Preserve offline planning when no adapters are installed. If execution
        # is available, never allocate work to an unregistered adapter.
        with self.provider_load_lock:
            load = dict(self.provider_load)
        return tuple(replace(spec, in_flight=load.get(spec.provider_id, 0)) for spec in self.task_providers
                     if not self.task_adapters or spec.provider_id in self.task_adapters)

    def planned_provider_capacities(self, plan):
        """Return the execution capacity of each provider used by this plan."""
        providers = {assignment.provider_id for assignment in plan.assignments}
        return {spec.provider_id: 1 if spec.is_local else spec.max_concurrent_requests
                for spec in self.task_providers if spec.provider_id in providers}

    def provider_parallelism(self, plan):
        """Bound a job by the capacities of providers actually in its plan."""
        capacity = sum(self.planned_provider_capacities(plan).values())
        return max(1, min(MAX_PROVIDER_PARALLELISM_PER_JOB, capacity))

    @contextmanager
    def provider_execution(self, provider_id, cancelled=lambda: False):
        """Count waiting and running work; enforce provider-wide concurrency."""
        slot = self.local_adapter_locks.get(provider_id) or self.provider_slots.get(provider_id)
        acquired = False
        with self.provider_load_lock:
            self.provider_load[provider_id] = self.provider_load.get(provider_id, 0) + 1
        try:
            if slot is not None:
                while not cancelled():
                    if slot.acquire(timeout=0.1):
                        acquired = True
                        break
                if not acquired:
                    raise source_index.IndexCancelled("provider wait canceled")
            if cancelled():
                raise source_index.IndexCancelled("provider execution canceled")
            yield
        finally:
            if acquired:
                slot.release()
            with self.provider_load_lock:
                self.provider_load[provider_id] -= 1
                if not self.provider_load[provider_id]:
                    del self.provider_load[provider_id]

    def global_source_catalog(self, model):
        with self.global_catalog_lock:
            catalog = getattr(model, "global_source_catalog", None)
            if catalog is None:
                kinds = {"spec", "rtl", "sva", "checker", "coverage", "test", "uvm"}
                catalog = tuple(sorted((dict(id=key, path=model.records[key]["path"], hash=src.hash,
                                         artifactKind=model.records[key]["artifactKind"])
                    for key, src in model.sources.items() if key in model.records
                    and model.records[key].get("artifactKind") in kinds),
                    key=lambda item: (item["path"].casefold(), item["path"], item["id"])))
                model.global_source_catalog = catalog
            return catalog

    def source_for(self, artifact, digest):
        current = self.versions[0].sources.get(artifact) if self.versions else None
        if current and current.hash == digest:
            try:
                if source_index.version(current.path.stat()) == current.stamp:
                    return current
            except FileNotFoundError:
                pass
        try:
            archived = self.archive.get(artifact, digest)
        except ValueError:
            return None
        if archived:
            return archived
        for model in self.versions:
            src = model.sources.get(artifact)
            if src and src.hash == digest:
                try:
                    if source_index.version(src.path.stat()) == src.stamp:
                        return src
                except FileNotFoundError:
                    pass
        return None

    def source_lines(self, source, first):
        # Check the backing file even on cache hits. Encoded pages are shared
        # across requests and snapshots only when the raw content hash matches.
        def check_stamp():
            if source_index.version(source.path.stat()) != source.stamp:
                raise source_index.Changed
        check_stamp()
        result = self.source_wire_cache.get((source.hash, first),
            lambda: encode(source.read(first, PAGE)))
        check_stamp()
        return result

    def impact_report(self, baseline, current):
        """Share one deterministic graph comparison across page requests."""
        import sael.analysis.change_impact as change_impact
        key = (baseline.root, baseline.profile, baseline.snapshot_id, current.root,
               current.profile, current.snapshot_id)
        with self.impact_report_lock:
            future = self.impact_reports.get(key)
            if future is not None:
                self.impact_reports.move_to_end(key)
                return future.result()
            future = self.impact_builds.get(key)
            owner = future is None
            if owner:
                future = self.impact_builds[key] = Future()
        if not owner:
            return future.result()
        try:
            with self.impact_build_slots:
                rows = change_impact.compare(baseline, current)
        except BaseException as exc:
            with self.impact_report_lock:
                self.impact_builds.pop(key, None)
                future.set_exception(exc)
            raise
        with self.impact_report_lock:
            self.impact_builds.pop(key, None)
            future.set_result(rows)
            self.impact_reports[key] = future
            self.impact_reports.move_to_end(key)
            while len(self.impact_reports) > 2:
                self.impact_reports.popitem(last=False)
        return rows

    def signature(self, model, *, cancel_event=None):
        def checkpoint(position=0):
            if position % 128 == 0 and cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("project signature canceled")
        checkpoint()
        sidecar = self.project / model.config["roots"]["sidecar"]
        files = {self.project / "sael.project.yaml", *model.paths.values()}
        # Keep missing declared files in the signature so deletion and later
        # restoration both trigger a refresh. Never follow unvalidated paths.
        if not hasattr(model, "missing_declared_paths"):
            missing = set()
            for position, (rid, record) in enumerate(model.records.items()):
                checkpoint(position)
                if record.get("documentSource"):
                    try:
                        missing.add(model_loader.safe_path(self.project, record["documentSource"]["path"]))
                    except (ValueError, KeyError):
                        pass
                if (record.get("kind") == "Artifact" and model.profile in record.get("profiles", [])
                        and rid not in model.paths):
                    try:
                        missing.add(model_loader.safe_path(self.project, record["path"]))
                    except (ValueError, KeyError):
                        continue
            model.missing_declared_paths = missing
        files.update(model.missing_declared_paths)
        for position, path in enumerate(sidecar.rglob("*")):
            checkpoint(position)
            if not model.ignored(path) and path.suffix.lower() in {".json", ".yaml", ".yml"}:
                files.add(path)
        result = {}
        for position, path in enumerate(files):
            checkpoint(position)
            try:
                result[path] = version(path.stat())
            except FileNotFoundError:
                result[path] = None
        return result

    def _start_index_job(self, *, force=False, verify=False):
        with INIT:
            if self.busy:
                return self.index_job_id
            self.busy = True
            if verify:
                # Rate-limit failed audits as well as successful ones.
                self.content_checked = time.monotonic()
            self.index_job_id = "INDEXJOB-" + uuid.uuid4().hex.upper()
            job_id = self.index_job_id
            cancel_event = self.index_cancel = threading.Event()
            self.index_state = "running"
            self.index_jobs[job_id] = {"jobId": job_id, "state": "running", "message": "snapshotを読み込んでいます"}
            while len(self.index_jobs) > 32:
                self.index_jobs.popitem(last=False)
        def check():
            last_progress = [None, 0.0]
            def progress(phase, completed, total):
                now = time.monotonic()
                if phase == last_progress[0] and now - last_progress[1] < .25 and completed != total:
                    return
                last_progress[:] = phase, now
                with INIT:
                    self.index_jobs[job_id]["progress"] = dict(phase=phase, completed=completed, total=total)
            try:
                current_signature = self.signature(self.versions[0]) if self.versions else None
                needs_refresh = verify or force or not self.versions or current_signature != self.stamp
                if needs_refresh:
                    if self.suppressed_signature is not None and current_signature == self.suppressed_signature:
                        self.index_state = "canceled"
                        self.index_jobs[job_id].update(state="canceled", message="索引をキャンセルしました")
                        return
                    self.suppressed_signature = None
                    self.refresh(cancel_event=cancel_event, progress=progress,
                                 verify=verify or bool(self.versions))
                    if verify:
                        self.content_checked = time.monotonic()
                    self.index_state = "completed"
                    self.index_jobs[job_id].update(state="completed", message="snapshotを公開しました",
                        snapshotId=self.versions[0].snapshot_id)
                else:
                    self.index_state = "idle"
                    self.index_jobs[job_id].update(state="completed", message="snapshotは最新です",
                        snapshotId=self.versions[0].snapshot_id)
                self.problem = False
            except source_index.IndexCancelled:
                self.problem = False
                self.index_state = "canceled"
                self.index_jobs[job_id].update(state="canceled", message="索引をキャンセルしました。公開済みsnapshotを保持しています")
                try:
                    if self.versions:
                        self.suppressed_signature = self.signature(self.versions[0])
                except OSError:
                    self.suppressed_signature = None
            except SourceUnavailable:
                self.problem = True
                self.index_state = "failed"
                self.index_jobs[job_id].update(state="failed", message="登録原文を読み取れません。公開済みsnapshotを保持しています")
            except (ValueError, Changed, OSError):
                self.problem = True
                self.index_state = "failed"
                self.index_jobs[job_id].update(state="failed", message="索引に失敗しました。公開済みsnapshotを保持しています")
            except Exception as exc:
                self.problem = True
                self.index_state = "failed"
                message = ("依存パッケージが不足しています。requirements.txt を確認してください。"
                           if isinstance(exc, ImportError) else
                           "索引処理で予期しないエラーが発生しました。サーバーログを確認してください。")
                self.index_jobs[job_id].update(state="failed", message=message)
                print(f"Index worker failed: {type(exc).__name__}", file=sys.stderr, flush=True)
            finally:
                self.checked = time.monotonic()
                self.busy = False
                self.index_cancel = None
        worker = threading.Thread(target=check, daemon=True, name="sael-index-refresh")
        self.index_thread = worker
        try:
            worker.start()
        except RuntimeError:
            with INIT:
                self.checked = time.monotonic()
                self.busy = False
                self.index_cancel = None
                self.index_state = "failed"
                self.problem = True
                self.index_jobs[job_id].update(state="failed", message="索引workerを開始できません")
        return job_id

    def start_initial_index(self):
        if self.versions:
            return None
        return self._start_index_job(force=True, verify=True)

    def poll(self):
        # Even statting a large tree can block on network storage. Probe off
        # the HTTP request thread and coalesce concurrent status requests.
        with INIT:
            if self.busy or self.probing or time.monotonic() - self.checked < 5:
                return
            self.checked = time.monotonic()
            if self.versions:
                self.probing = True
                model = self.versions[0]
            else:
                model = None
        if model is None:
            return self._start_index_job(force=True, verify=True)

        def probe():
            try:
                current_signature = self.signature(model)
                if not self.versions or self.versions[0] is not model:
                    return
                if current_signature == self.stamp:
                    self.index_state = "idle"
                    self.problem = False
                    # Stat is a cheap hint. Periodically verify raw content to
                    # catch edits that preserve both size and timestamps.
                    if (time.monotonic() - self.content_checked >= 300
                            and self.suppressed_signature is None):
                        self._start_index_job(verify=True)
                elif (self.suppressed_signature is not None
                      and current_signature == self.suppressed_signature):
                    self.index_state = "canceled"
                else:
                    self.suppressed_signature = None
                    self._start_index_job()
            except (OSError, ValueError):
                self.problem = True
                self.index_state = "failed"
            finally:
                with INIT:
                    self.probing = False

        self.probe_thread = threading.Thread(target=probe, daemon=True, name="sael-tree-probe")
        try:
            self.probe_thread.start()
        except RuntimeError:
            with INIT:
                self.probing = False
                self.problem = True
                self.index_state = "failed"

    def cancel_index_job(self, job_id):
        with self.index_commit_lock, INIT:
            job = self.index_jobs.get(job_id)
            if (not self.busy or not self.index_cancel or job_id != self.index_job_id
                    or not job or job["state"] != "running"):
                raise Changed("index job is unavailable")
            self.index_state = "cancelling"
            self.index_cancel.set()
            job.update(state="cancelling", message="現在の読み取りチャンク後に停止します")
            return {"jobId": job_id, "state": "cancelling"}

    GENERIC_JOB_STATES = {"queued", "running", "completed", "failed", "canceled"}
    # Kind-specific states the Job enum lacks. A job still winding down is still running for a poller.
    GENERIC_JOB_STATE_MAP = {"cancelling": "running", "stale": "canceled"}

    class NoSuchJob(Exception):
        pass

    def generic_job(self, job_id, snapshot_id, profile_id):
        """Uniform progress view of any job kind (task, plan, index) for GET /api/v1/jobs/{jobId}.

        Returns (snapshotId, profileId, Job). Fields are read straight from the job record so a restored job that
        lacks result data is still reported; nothing is marked, persisted or revalidated by a read."""
        with self.task_lock:
            task, plan = self.task_jobs.get(job_id), self.plan_jobs.get(job_id)
            task = dict(task) if task is not None else None
            plan = dict(plan) if plan is not None else None
        with INIT:
            index = self.index_jobs.get(job_id)
            index = dict(index) if index is not None else None
        if task is None and plan is None and index is None:
            raise self.NoSuchJob(job_id)
        current = self.versions[0] if self.versions else None
        if current is None or current.snapshot_id != snapshot_id or current.profile != profile_id:
            raise Changed("snapshot or profile is not current")
        record = task if task is not None else plan if plan is not None else index
        if record is not index and record.get("snapshotId") != snapshot_id:
            raise Changed("job belongs to another snapshot")
        state, message = record.get("state"), record.get("message") or ""
        if record is task:
            done, total = record.get("completedUnits"), record.get("totalUnits")
        elif record is plan:
            done, total = (1, 1) if state == "completed" else (0, None)
        else:
            progress = record.get("progress") or {}
            done, total = progress.get("completed", 1 if state == "completed" else 0), progress.get("total")
        state = self.GENERIC_JOB_STATE_MAP.get(state, state)
        if state not in self.GENERIC_JOB_STATES:
            state, message = "failed", f"unknown job state {state!r}: {message}"
        done = done if type(done) is int and done >= 0 else 0
        total = total if type(total) is int and total >= 0 else None
        return snapshot_id, profile_id, dict(jobId=job_id, state=state, completedUnits=done,
                                             totalUnits=total, message=str(message))

    def index_job(self, job_id):
        with INIT:
            job = self.index_jobs.get(job_id)
            if not job:
                raise Changed("index job is unavailable")
            return dict(job)

    def refresh(self, *, cancel_event=None, progress=None, verify=False):
        with self.lock:
            if not verify and self.versions and self.signature(self.versions[0], cancel_event=cancel_event) == self.stamp:
                return self._retain_current_snapshot(self.versions[0], cancel_event)
            previous = self.versions[0] if self.versions else None
            model = model_loader.load(self.project, self.profile, previous=previous,
                                      cancel_event=cancel_event, progress=progress, verify=verify)
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("project indexing canceled")
            if previous:
                missing = [key for key in previous.sources if key not in model.sources
                           and model.records.get(key, {}).get("kind") == "Artifact"]
                if missing:
                    raise SourceUnavailable("Registered source unavailable: " + ", ".join(sorted(missing)[:8]))
            if progress:
                progress("browse", 0, None)
            if (verify and previous and model.snapshot_id == previous.snapshot_id
                    and self.signature(previous, cancel_event=cancel_event) == self.stamp):
                return self._retain_current_snapshot(previous, cancel_event)
            return self.publish(model, cancel_event=cancel_event)

    def _retain_current_snapshot(self, model, cancel_event):
        """Finish a no-change index job under the same cancellation gate as publication."""
        if cancel_event is None:
            return model
        with self.index_commit_lock:
            if cancel_event.is_set():
                raise source_index.IndexCancelled("project indexing canceled")
            if self.index_cancel is cancel_event:
                self.index_cancel = None
        return model

    def publish(self, model, *, cancel_event=None):
        if model.fatal:
            raise ValueError("Invalid project. Run sael check.")
        if len(model.records) > EAGER_LIMIT:
            model.browse = BrowseIndex(display_records(model, compact_reviews=True), cancel_event=cancel_event,
                                       force_lazy_anchors=True)
            rows = None
        else:
            rows = list(display_records(model))
            model.browse = (BrowseIndex(rows, cancel_event=cancel_event, force_lazy_anchors=True)
                            if len(rows) > EAGER_LIMIT or requires_trace_windows(rows) else None)
        # Small projects still expose paged trace reviews without switching
        # their source/navigation payload to windowed mode.
        model.trace_dock_index = model.browse or BrowseIndex(rows, cancel_event=cancel_event)
        if cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("project indexing canceled")
        try:
            decision_preview = model_loader.safe_path(model.root, "analysis/decision-table-preview.json").is_file()
        except (OSError, ValueError):
            decision_preview = False
        try:
            interaction_preview = model_loader.safe_path(model.root, "analysis/interaction-preview.json").is_file()
        except (OSError, ValueError):
            interaction_preview = False
        model.payload = encode(dict(records=model.browse.catalog if model.browse else rows,
                                    windowed=bool(model.browse), page=PAGE,
                                    decisionPreview=decision_preview,
                                    interactionPreview=interaction_preview,
                                    lazyAnchors=bool(model.browse and model.browse.lazy_anchors),
                                    invalidAnchors=bool(model.browse and model.browse.invalid_anchors),
                                    projectId=model.config["projectId"], profileId=model.profile,
                                    projectTitle=model.config["title"],
                                    demo=model.config["projectId"].startswith("DEMO-"),
                                    profile=model.profiles[model.profile],
                                    snapshotId=model.snapshot_id, session=self.token,
                                    instanceId=self.instance_id))
        # Published snapshots are immutable. Compress once per version rather
        # than spending CPU on every browser load of a large catalog.
        model.payload_gzip = (gzip.compress(model.payload, compresslevel=1, mtime=0)
                              if len(model.payload) >= 16 * 1024 else None)
        if cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("project indexing canceled")
        model.matrix_coverage_lock = threading.Lock()
        model.preview_link_lock = threading.Lock()
        model.preview_link_index = None
        model.checkpoint_evidence_lock = threading.Lock()
        model.checkpoint_evidence_index = None
        model.matrix_coverage_summary = None
        model.functional_coverage_rows = None
        # Building the browse index and payload can take seconds. Verify the
        # files after that work so an edit during construction cannot be published.
        stamp = self.signature(model, cancel_event=cancel_event)
        if any(entry[0] != stamp.get(path) for path, entry in model.inputs.items()):
            raise Changed
        if any(src.stamp != stamp.get(src.path) for src in model.sources.values()):
            raise Changed
        # Rejected sources also affect the snapshot identity and diagnostics.
        # An edit during publication must trigger a fresh index for those too.
        if any(expected != stamp.get(path)
               for path, expected in getattr(model, "rejected_source_stamps", {}).items()):
            raise Changed
        if cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("project indexing canceled")
        # Keep each published version's sources readable after the working
        # files change or disappear. Copies are shared by content hash.
        for artifact, src in model.sources.items():
            try:
                self.archive.path(artifact, src.hash)
            except ValueError:
                continue
            self.archive.pin(artifact, src, cancel_event=cancel_event)
        # Pinning may take substantial time for large projects. Sidecars can
        # change during that interval even when every pinned source is stable.
        # Never publish the older model with a newer filesystem signature.
        if self.signature(model, cancel_event=cancel_event) != stamp:
            raise Changed
        versions = (model,) + tuple(v for v in self.versions if v.snapshot_id != model.snapshot_id)[:1]
        # Serialize the final attachment and publication with cancellation.
        # Once this commit phase starts, a cancel is no longer accepted.
        with self.index_commit_lock:
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("project indexing canceled")
            # Job persistence can fail. Keep the previous snapshot published
            # until the dependent models have been attached successfully.
            with self._attachment_transaction():
                self._attach_task_models(model)
                # Roll back task checkpoints as well as in-memory state when
                # inputs change during attachment.
                if self.signature(model, cancel_event=cancel_event) != stamp:
                    raise Changed("project changed during snapshot attachment")
            with INIT:
                self.stamp = stamp
                self.suppressed_signature = None
                kept = {v.snapshot_id for v in versions}
                self.retired_snapshot_ids = (self.retired_snapshot_ids + [v.snapshot_id for v in self.versions if v.snapshot_id not in kept])[-256:]
                self.versions = versions
                if cancel_event is not None and self.index_cancel is cancel_event:
                    self.index_cancel = None
        return model

    def _persist_pattern_job_locked(self, job):
        store = getattr(self, "pattern_checkpoints", None)
        if store is None:
            return  # isolated State instances used by unit tests
        state = job["_pat"]
        finished = state["finished"]
        if not isinstance(finished, AssignmentProgress):
            finished = AssignmentProgress(len(state["plan"].assignments), finished)
        summary = {key: job[key] for key in ("jobId", "taskId", "snapshotId", "profileId",
                   "state", "completedUnits", "totalUnits", "message")}
        progress = {"data": job.get("data"), "diagnostics": job.get("diagnostics", []),
                    "candidates": state["candidates"], "unresolved": state["unresolved"],
                    "searched": sorted(state["searched"]), "finished": finished.checkpoint(),
                    "failed": sorted(state["failed"]), "truncated": state["truncated"],
                    "duplicates": state["duplicates"]}
        inputs = None
        if not job.get("_patternPersisted"):
            inputs = {"version": 1, "plan": _serialize_task_plan(state["task"], state["plan"]),
                      "context": {key: base64.b64encode(value).decode("ascii")
                                  for key, value in state["context"].items()}}
        store.save(job["jobId"], summary, progress, inputs,
                   connection=getattr(self, "_attachment_db", None))
        job["_patternPersisted"] = True

    def _restore_pattern_job(self, job_id):
        try:
            inputs, progress = self.pattern_checkpoints.load(job_id)
            summary = {key: value for key, value in OrderedDict.__getitem__(self.task_jobs, job_id).items()
                       if not key.startswith("_")}
            if inputs.get("version") != 1:
                return None
            task, plan = _deserialize_task_plan(inputs["plan"])
            if (task.kind != "propose_pattern" or task.task_id != summary["taskId"]
                    or task.snapshot_id != summary["snapshotId"] or task.profile_id != summary["profileId"]):
                return None
            context = {key: base64.b64decode(value, validate=True) for key, value in inputs["context"].items()}
            for ref in task.slices:
                payload = context.get(ref.range_id)
                if payload is None or len(payload) != ref.size_bytes or hashlib.sha256(payload).hexdigest() != ref.digest:
                    return None
            raw_finished = progress["finished"]
            finished = AssignmentProgress.restore(len(plan.assignments), raw_finished)
            failed = progress.get("failed", [])
            if ((isinstance(raw_finished, list) and len(finished) != len(raw_finished))
                    or not isinstance(failed, list) or any(type(i) is not int or not 0 <= i < len(plan.assignments)
                                                         for i in failed) or len(set(failed)) != len(failed)
                    or any(i in finished for i in failed)):
                return None
            current = self.versions[0] if self.versions else self._attached_task_model
            status = "canceled" if summary["state"] in {"queued", "running"} else summary["state"]
            if current is not None and current.snapshot_id != task.snapshot_id:
                status = "stale"
            job = dict(summary, state=status, data=progress["data"], diagnostics=progress["diagnostics"],
                       _patternPersisted=True)
            if status == "stale":
                job["message"] = "snapshotが変わりました。最新版で新しいタスクを作成してください"
            retryable = status == "completed" and bool(failed) and (progress.get("data") or {}).get("status") == "incomplete_search"
            if status == "canceled" or retryable:
                if status == "canceled":
                    job["message"] = "保存済みの割当から再開できます"
                job["_pat"] = dict(self._new_pattern_state(current, task, plan, context),
                    candidates=progress["candidates"], unresolved=progress["unresolved"],
                    searched=set(progress["searched"]), finished=finished,
                    failed=set(progress["failed"]), truncated=bool(progress["truncated"]),
                    duplicates=int(progress.get("duplicates", 0)))
            if status != summary["state"]:
                saved_summary = {key: job[key] for key in summary}
                self.pattern_checkpoints.save(job_id, saved_summary, progress)
            return job
        except (ValueError, TypeError, KeyError, zlib.error, json.JSONDecodeError, sqlite3.Error):
            return None

    def _persist_rtl_job_locked(self, job):
        data, range_indices = _pack_checkpoint_data(job.get("data"), job["_task"])
        if "_unprocessedRefs" in job:
            range_indices = _checkpoint_ref_indices(job["_unprocessedRefs"], job["_task"])
        progress = job["_finishedAssignments"]
        if not isinstance(progress, AssignmentProgress):
            progress = AssignmentProgress(len(job["_plan"].assignments), progress)
        checkpoint = {"identity": {key: job[key] for key in ("taskId", "snapshotId", "profileId")},
            "state": job["state"], "completedUnits": job["completedUnits"],
            "totalUnits": job["totalUnits"], "message": job["message"],
            "data": data, "unprocessedSliceIndices": range_indices, "diagnostics": job.get("diagnostics", []),
            "finishedAssignments": progress.checkpoint(),
            "staleRequested": bool(job.get("_staleRequested"))}
        encoded = json.dumps(checkpoint, ensure_ascii=False, separators=(",", ":"))
        if len(encoded.encode("utf8")) > MAX_CHECKPOINT_BYTES:
            raise ValueError("RTL task checkpoint exceeds the 16 MiB persistence limit")
        connection = getattr(self, "_attachment_db", None)
        with (nullcontext(connection) if connection is not None else closing(connect_cache(self.task_cache))) as db, \
                (nullcontext() if connection is not None else db):
            if not job.get("_planPersisted"):
                plan_text = _store_chunked_plan(db, job["jobId"], job["_task"], job["_plan"])
                db.execute("INSERT OR REPLACE INTO rtl_job_plans(job_id,payload) VALUES(?,?)",
                           (job["jobId"], plan_text))
            db.execute("INSERT INTO rtl_jobs(job_id,updated,payload) VALUES(?,?,?) "
                "ON CONFLICT(job_id) DO UPDATE SET updated=excluded.updated,payload=excluded.payload",
                (job["jobId"], time.time(), encoded))
            summary = {key: checkpoint[key] for key in ("identity", "state", "completedUnits", "totalUnits", "message")}
            db.execute("INSERT OR REPLACE INTO rtl_job_summaries VALUES(?,?)",
                       (job["jobId"], json.dumps(summary, ensure_ascii=False, separators=(",", ":"))))
            db.execute("DELETE FROM rtl_jobs WHERE job_id IN (SELECT job_id FROM rtl_jobs ORDER BY updated DESC LIMIT -1 OFFSET 32)")
            db.execute("DELETE FROM rtl_job_plans WHERE job_id NOT IN (SELECT job_id FROM rtl_jobs)")
            db.execute("DELETE FROM rtl_job_plan_chunks WHERE job_id NOT IN (SELECT job_id FROM rtl_jobs)")
            db.execute("DELETE FROM rtl_job_summaries WHERE job_id NOT IN (SELECT job_id FROM rtl_jobs)")
            db.execute("DELETE FROM rtl_job_results WHERE job_id NOT IN (SELECT job_id FROM rtl_jobs)")
        job["_planPersisted"] = True

    def _restore_task_jobs(self):
        with closing(connect_cache(self.task_cache)) as db, db:
            rows = db.execute("SELECT j.job_id,COALESCE(s.payload,j.payload),s.job_id FROM rtl_jobs j "
                "LEFT JOIN rtl_job_summaries s ON s.job_id=j.job_id ORDER BY j.updated DESC LIMIT 32").fetchall()
        migrated = []
        for job_id, encoded, summary_id in rows:
            try:
                if len(encoded.encode("utf8")) > MAX_CHECKPOINT_BYTES:
                    continue
                saved = json.loads(encoded)
                identity = saved.get("identity")
                if identity and all(isinstance(identity.get(k), str) for k in ("taskId", "snapshotId", "profileId")):
                    if summary_id is None:
                        summary = {key: saved[key] for key in ("identity", "state", "completedUnits", "totalUnits", "message")}
                        migrated.append((job_id, json.dumps(summary, ensure_ascii=False, separators=(",", ":"))))
                    state = "canceled" if saved["state"] in {"queued", "running"} else saved["state"]
                    self.task_jobs[job_id] = dict(identity, jobId=job_id, state=state,
                        completedUnits=saved["completedUnits"], totalUnits=saved["totalUnits"],
                        message=saved["message"], data=None, diagnostics=[], _restorePending=True)
                else:
                    # Older checkpoints lack the summary identity.
                    job = self._restore_one_job(job_id)
                    if job is not None:
                        self.task_jobs[job_id] = job
            except (ValueError, TypeError, KeyError, zlib.error, json.JSONDecodeError):
                continue
        if migrated:
            with closing(connect_cache(self.task_cache)) as db, db:
                db.executemany("INSERT OR IGNORE INTO rtl_job_summaries VALUES(?,?)", migrated)

    def _restore_one_job(self, job_id):
        try:
            pending = OrderedDict.__getitem__(self.task_jobs, job_id)
        except KeyError:
            pending = {}
        if pending.get("_restorePatternPending"):
            return self._restore_pattern_job(job_id)
        try:
            with closing(connect_cache(self.task_cache)) as db:
                row = db.execute("SELECT j.payload,p.payload FROM rtl_jobs j LEFT JOIN rtl_job_plans p "
                                 "ON p.job_id=j.job_id WHERE j.job_id=?", (job_id,)).fetchone()
                if not row or len(row[0].encode("utf8")) > MAX_CHECKPOINT_BYTES:
                    return None
                saved = json.loads(row[0])
                value = saved["taskPlan"] if "taskPlan" in saved else json.loads(row[1])
                if value.get("storage") == "zlib-chunks-v1":
                    value = _load_chunked_plan(db, job_id, value)
            task, plan = _deserialize_task_plan(value)
            identity = saved.get("identity")
            expected_identity = {"taskId": task.task_id, "snapshotId": task.snapshot_id,
                                 "profileId": task.profile_id}
            if identity is not None and identity != expected_identity:
                return None
            indices = saved.get("unprocessedSliceIndices")
            if indices is not None and (not isinstance(saved.get("data"), dict) or not isinstance(indices, list)
                    or any(type(i) is not int or not 0 <= i < len(task.slices) for i in indices)):
                return None
            data = saved.get("data")
            if task.kind != "propose_rtl_links" or not plan.assignments:
                return None
            state = "canceled" if saved["state"] in {"queued", "running"} else saved["state"]
            current = self._attached_task_model or (self.versions[0] if self.versions else None)
            model = current if current and current.snapshot_id == task.snapshot_id else None
            if self.versions and model is None:
                state = "stale"
            job = {"jobId": job_id, "taskId": task.task_id, "snapshotId": task.snapshot_id,
                "profileId": task.profile_id, "state": state, "completedUnits": saved["completedUnits"],
                "totalUnits": saved["totalUnits"], "message": "再起動前のcheckpointから再開できます"
                    if state == "canceled" else saved["message"], "data": data,
                "diagnostics": saved.get("diagnostics", []), "_task": task, "_plan": plan, "_model": model,
                "_finishedAssignments": AssignmentProgress.restore(len(plan.assignments), saved["finishedAssignments"]), "_cancelRequested": False,
                "_staleRequested": saved.get("staleRequested", False)}
            if indices is not None:
                job["_unprocessedRefs"] = tuple(task.slices[i] for i in indices)
            if row[1] and "taskPlan" not in saved:
                job["_planPersisted"] = True
            if state in {"canceled", "stale"}:
                self.rtl_results.discard_uncheckpointed(job_id, job["_finishedAssignments"])
            return job
        except (ValueError, TypeError, KeyError, zlib.error, json.JSONDecodeError):
            return None

    @contextmanager
    def _attachment_transaction(self):
        """Keep task state and its SQLite checkpoints consistent if publication fails."""
        with self.task_lock:
            saved = [(job, dict(job), dict(job["_pat"]) if "_pat" in job else None)
                     for job in self.task_jobs.values()]
            previous = self._attached_task_model
            try:
                with (closing(connect_cache(self.task_cache)) if saved else nullcontext(None)) as db:
                    self._attachment_db = db
                    with (db if db is not None else nullcontext()):
                        yield
            except BaseException:
                for job, original, pattern in saved:
                    if pattern is not None:
                        original["_pat"].clear()
                        original["_pat"].update(pattern)
                    job.clear()
                    job.update(original)
                self._attached_task_model = previous
                raise
            finally:
                self._attachment_db = None

    def _attach_task_models(self, model):
        with self.task_lock:
            for job in self.task_jobs.values():
                if "_pat" in job:
                    if job["snapshotId"] == model.snapshot_id:
                        job["_pat"]["model"] = model
                    elif job.get("state") in {"queued", "running", "canceled", "completed"}:
                        job.update(state="stale", message="snapshotが変わりました。最新版で再計画してください",
                                   _cancelRequested=True)
                        self._persist_pattern_job_locked(job)
                if "_task" not in job:
                    continue
                if job["snapshotId"] != model.snapshot_id:
                    if job.get("state") != "stale":
                        if job.get("state") in {"queued", "running", "canceled"}:
                            job["_cancelRequested"] = True
                            job["_staleRequested"] = True
                        job.update(state="stale", message="snapshotが変わりました。最新版で新しいタスクを作成してください")
                        self._persist_rtl_job_locked(job)
                    continue
                job["_model"] = model
                if job["state"] == "canceled":
                    self._persist_rtl_job_locked(job)
            self._attached_task_model = model

    def start_rtl_plan(self, body, kind="rtl"):
        if not isinstance(body.get("snapshotId"), str) or not 1 <= len(body["snapshotId"]) <= 256:
            raise ValueError("snapshotId is required")
        if not self.plan_job_slots.acquire(blocking=False):
            raise RuntimeError("task planning capacity is full")
        job_id = "PLANJOB-" + uuid.uuid4().hex.upper()
        event = threading.Event()
        job = {"jobId": job_id, "snapshotId": body.get("snapshotId"), "state": "queued", "_cancel": event, "_kind": kind}
        with self.task_lock:
            self.plan_jobs[job_id] = job
            while len(self.plan_jobs) > 16:
                self.plan_jobs.popitem(last=False)

        def run_plan():
            try:
                with self.task_lock:
                    job["state"] = "running"
                planner = {"rtl": self.plan_rtl_task, "requirements": self.plan_requirement_task,
                           "patterns": self.plan_pattern_task}[kind]
                options = dict(body) if kind == "patterns" else dict(body, summaryOnly=True)
                result = planner(options, cancel_event=event)
                with self.task_lock:
                    job.update(state="completed", result=result)
            except source_index.IndexCancelled:
                with self.task_lock:
                    job["state"] = "canceled"
            except Exception as exc:
                with self.task_lock:
                    job.update(state="failed", message=str(exc) if isinstance(exc, (ValueError, Changed))
                               else "task planning failed")
            finally:
                self.plan_job_slots.release()
        try:
            threading.Thread(target=run_plan, name="sael-rtl-plan", daemon=True).start()
        except RuntimeError:
            with self.task_lock:
                self.plan_jobs.pop(job_id, None)
            self.plan_job_slots.release()
            raise
        return {"jobId": job_id, "snapshotId": job["snapshotId"], "state": "queued"}

    def rtl_plan_job(self, job_id, snapshot_id, cancel=False, kind="rtl"):
        with self.task_lock:
            job = self.plan_jobs.get(job_id)
            if not job or job["snapshotId"] != snapshot_id or job.get("_kind", "rtl") != kind:
                raise Changed("RTL plan job is unavailable")
            if cancel and job["state"] in {"queued", "running"}:
                job["_cancel"].set()
            return {key: value for key, value in job.items() if not key.startswith("_")}

    def plan_rtl_task(self, body, *, cancel_event=None):
        allowed = {"snapshotId", "artifactId", "artifactIds", "requirementIds", "taskId", "sensitivity",
                   "externalAllowed", "maxSliceBytes", "summaryOnly"}
        if not isinstance(body, dict) or set(body) - allowed:
            raise ValueError("invalid RTL task plan fields")
        summary_only = body.get("summaryOnly", False)
        if type(summary_only) is not bool:
            raise ValueError("summaryOnly must be boolean")
        snapshot_id, requirements = body.get("snapshotId"), body.get("requirementIds")
        artifact_ids = body.get("artifactIds")
        if artifact_ids is None:
            artifact_id = body.get("artifactId")
            artifact_ids = [artifact_id] if isinstance(artifact_id, str) else None
        if not isinstance(snapshot_id, str) or not snapshot_id or len(snapshot_id) > 256:
            raise ValueError("snapshotId is required")
        if (not isinstance(artifact_ids, list) or not 1 <= len(artifact_ids) <= 64
                or any(not isinstance(item, str) or not task_router.ID.fullmatch(item) for item in artifact_ids)
                or len(set(artifact_ids)) != len(artifact_ids)
                or ("artifactIds" in body and "artifactId" in body)):
            raise ValueError("artifactId or 1..64 unique artifactIds are required")
        if (not isinstance(requirements, list) or not 1 <= len(requirements) <= 64
                or any(not isinstance(item, str) or not task_router.ID.fullmatch(item)
                       for item in requirements)
                or len(set(requirements)) != len(requirements)):
            raise ValueError("requirementIds must contain 1..64 unique IDs")
        task_id = body.get("taskId", "TASK-" + uuid.uuid4().hex.upper())
        sensitivity = body.get("sensitivity", "internal")
        external_allowed = body.get("externalAllowed", False)
        max_slice_bytes = body.get("maxSliceBytes", 256 * 1024)
        if not isinstance(task_id, str) or not task_router.ID.fullmatch(task_id):
            raise ValueError("invalid taskId")
        if sensitivity not in task_router.SENSITIVITIES or not isinstance(external_allowed, bool):
            raise ValueError("invalid task data policy")
        if (not isinstance(max_slice_bytes, int) or isinstance(max_slice_bytes, bool)
                or not 1 <= max_slice_bytes <= 1024 * 1024):
            raise ValueError("maxSliceBytes must be between 1 and 1048576")
        model = next((item for item in self.versions if item.snapshot_id == snapshot_id), None)
        if model is None:
            raise Changed("requested snapshot is not loaded")
        task, context = task_router.prepare_rtl_task(
            model, artifact_ids, task_id, requirements, sensitivity=sensitivity,
            external_allowed=external_allowed, max_slice_bytes=max_slice_bytes, cancel_event=cancel_event)
        plan = task_router.TaskRouter().plan(
            task, self.routing_providers(), external_send_enabled=self.external_send_enabled, cancel_event=cancel_event)
        def ref_data(ref):
            return {"artifactId": ref.artifact_id, "rangeId": ref.range_id,
                    "startByte": ref.start_byte, "endByte": ref.end_byte,
                    "startLine": ref.start_line, "endLine": ref.end_line, "digest": ref.digest}
        result = {"taskId": task.task_id, "snapshotId": task.snapshot_id, "profileId": task.profile_id,
                "taskDigest": task.digest, "status": plan.status, "strategy": context.strategy,
                "artifactIds": artifact_ids,
                "sourceBytes": context.source_bytes, "coveredBytes": context.covered_bytes,
                "complete": context.complete, "contextBytes": task.context_bytes,
                "providerLoads": plan.provider_loads,
                "artifactProviderLoads": plan.artifact_provider_loads,
                "externalSendEnabled": self.external_send_enabled,
                "requestBudget": self._task_plan_budget(task, plan),
                "assignments": (_rtl_plan_page(plan, self.task_adapters)["items"] if summary_only else
                                [{"providerId": item.provider_id, "modelId": item.model_id,
                                 "isLocal": item.is_local, "contextBytes": item.context_bytes,
                                 "inputDigest": item.input_digest,
                                 "executionAvailable": item.provider_id in self.task_adapters,
                                 "ranges": [ref_data(ref) for ref in item.slices]}
                                for item in plan.assignments]),
                "unprocessedRanges": ([] if summary_only else [ref_data(ref) for ref in plan.unprocessed]),
                "diagnostics": list(plan.diagnostics)}
        if summary_only:
            result.update(assignmentCount=len(plan.assignments), unprocessedRangeCount=len(plan.unprocessed),
                providerIds=sorted({item.provider_id for item in plan.assignments if not item.is_local}),
                hasRemote=any(not item.is_local for item in plan.assignments),
                canExecute=bool(plan.assignments) and all(item.provider_id in self.task_adapters
                                                         for item in plan.assignments))
        with self.task_lock:
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("RTL planning canceled")
            if task.task_id in self.task_plans or task.task_id in self.task_jobs:
                raise ValueError("taskId already exists")
            self.task_plans[task.task_id] = (model, task, plan)
            while len(self.task_plans) > 32:
                self.task_plans.popitem(last=False)
        return result

    def _task_plan_budget(self, task, plan):
        adapters = self.task_adapters
        maximum = (sum(1 + getattr(adapters[item.provider_id], "max_retries", 0)
                       for item in plan.assignments)
                   if all(item.provider_id in adapters for item in plan.assignments) else None)
        return {**self.task_dispatch_budget.status(task),
                "plannedAssignments": len(plan.assignments), "maximumReservations": maximum}

    def plan_pattern_task(self, body, *, cancel_event=None):
        allowed = {"snapshotId", "requirementIds", "taskId", "sensitivity",
                   "externalAllowed", "maxContextBytes", "batchStart"}
        if not isinstance(body, dict) or set(body) - allowed:
            raise ValueError("invalid pattern task plan fields")
        snapshot_id, requirements = body.get("snapshotId"), body.get("requirementIds")
        if not isinstance(snapshot_id, str) or not snapshot_id or len(snapshot_id) > 256:
            raise ValueError("snapshotId is required")
        if (not isinstance(requirements, list) or not 1 <= len(requirements) <= 32
                or any(not isinstance(item, str) or not task_router.ID.fullmatch(item)
                       for item in requirements) or len(set(requirements)) != len(requirements)):
            raise ValueError("requirementIds must contain 1..32 unique IDs")
        task_id = body.get("taskId", "TASK-" + uuid.uuid4().hex.upper())
        sensitivity = body.get("sensitivity", "internal")
        external_allowed = body.get("externalAllowed", False)
        max_context_bytes = body.get("maxContextBytes", 400_000)
        if not isinstance(task_id, str) or not task_router.ID.fullmatch(task_id):
            raise ValueError("invalid taskId")
        if sensitivity not in task_router.SENSITIVITIES or not isinstance(external_allowed, bool):
            raise ValueError("invalid task data policy")
        if (not isinstance(max_context_bytes, int) or isinstance(max_context_bytes, bool)
                or not 1 <= max_context_bytes <= 512 * 1024):
            raise ValueError("maxContextBytes must be between 1 and 524288")
        model = next((item for item in self.versions if item.snapshot_id == snapshot_id), None)
        if model is None:
            raise Changed("requested snapshot is not loaded")
        task, context_ranges = task_router.prepare_pattern_task(
            model, task_id, requirements, sensitivity=sensitivity,
            external_allowed=external_allowed, max_context_bytes=max_context_bytes,
            batch_start=body.get("batchStart", 0), cancel_event=cancel_event)
        context_bytes = sum(len(payload) for payload in context_ranges.values())
        metadata = json.loads(task.preamble)
        unplanned = metadata.get("unplannedRequirementIds", [])
        plan = task_router.TaskRouter().plan(
            task, self.routing_providers(), external_send_enabled=self.external_send_enabled,
            cancel_event=cancel_event)
        def ref_data(ref):
            return {"artifactId": ref.artifact_id, "rangeId": ref.range_id,
                    "startByte": ref.start_byte, "endByte": ref.end_byte, "digest": ref.digest}
        result = {"taskId": task.task_id, "snapshotId": task.snapshot_id,
                  "profileId": task.profile_id, "taskDigest": task.digest,
                  "status": plan.status, "strategy": "structured_requirement_obligations",
                  "sourceBytes": context_bytes, "coveredBytes": context_bytes,
                  "complete": not unplanned and metadata["batchStart"] == 0 and metadata["nextBatchStart"] is None,
                  "batchStart": metadata["batchStart"], "totalBatches": metadata["totalBatches"],
                  "nextBatchStart": metadata["nextBatchStart"], "contextBytes": task.context_bytes,
                  "unplannedRequirementIds": unplanned,
                  "requestBudget": self._task_plan_budget(task, plan),
                  "externalSendEnabled": self.external_send_enabled,
                  "assignments": [{"providerId": item.provider_id, "modelId": item.model_id,
                      "isLocal": item.is_local, "contextBytes": item.context_bytes,
                      "inputDigest": item.input_digest,
                      "executionAvailable": item.provider_id in self.task_adapters,
                      "ranges": [ref_data(ref) for ref in item.slices]}
                      for item in plan.assignments],
                  "unprocessedRanges": [ref_data(ref) for ref in plan.unprocessed],
                  "diagnostics": list(plan.diagnostics)}
        with self.task_lock:
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("pattern planning canceled")
            if task.task_id in self.task_plans or task.task_id in self.task_jobs:
                raise ValueError("taskId already exists")
            self.task_plans[task.task_id] = (model, task, plan, context_ranges)
            while len(self.task_plans) > 32:
                self.task_plans.popitem(last=False)
        return result

    def plan_requirement_task(self, body, *, cancel_event=None):
        allowed = {"snapshotId", "artifactId", "taskId", "sensitivity", "externalAllowed", "maxSliceBytes", "summaryOnly"}
        if not isinstance(body, dict) or set(body) - allowed:
            raise ValueError("invalid requirement task plan fields")
        summary_only = body.get("summaryOnly", False)
        if type(summary_only) is not bool:
            raise ValueError("summaryOnly must be boolean")
        snapshot_id, artifact_id = body.get("snapshotId"), body.get("artifactId")
        if not isinstance(snapshot_id, str) or not snapshot_id or len(snapshot_id) > 256:
            raise ValueError("snapshotId is required")
        if not isinstance(artifact_id, str) or not task_router.ID.fullmatch(artifact_id):
            raise ValueError("invalid artifactId")
        task_id = body.get("taskId", "TASK-" + uuid.uuid4().hex.upper())
        sensitivity, external_allowed = body.get("sensitivity", "internal"), body.get("externalAllowed", False)
        max_slice_bytes = body.get("maxSliceBytes", 128 * 1024)
        if not task_router.ID.fullmatch(task_id) or sensitivity not in task_router.SENSITIVITIES or not isinstance(external_allowed, bool):
            raise ValueError("invalid task identity or data policy")
        if not isinstance(max_slice_bytes, int) or isinstance(max_slice_bytes, bool) or not 1024 <= max_slice_bytes <= 1024 * 1024:
            raise ValueError("maxSliceBytes must be between 1024 and 1048576")
        model = next((item for item in self.versions if item.snapshot_id == snapshot_id), None)
        if model is None:
            raise Changed("requested snapshot is not loaded")
        task, context = task_router.prepare_requirement_task(model, artifact_id, task_id,
            sensitivity=sensitivity, external_allowed=external_allowed, max_slice_bytes=max_slice_bytes, cancel_event=cancel_event)
        plan = task_router.TaskRouter().plan(task, self.routing_providers(),
            external_send_enabled=self.external_send_enabled, cancel_event=cancel_event)
        def ref_data(ref):
            return {"artifactId": ref.artifact_id, "rangeId": ref.range_id, "startByte": ref.start_byte,
                    "endByte": ref.end_byte, "startLine": ref.start_line, "endLine": ref.end_line,
                    "digest": ref.digest}
        result = {"taskId": task.task_id, "snapshotId": task.snapshot_id, "profileId": task.profile_id,
            "taskDigest": task.digest, "status": plan.status, "strategy": context.strategy,
            "sourceBytes": context.source_bytes, "coveredBytes": context.covered_bytes,
            "complete": context.complete, "contextBytes": task.context_bytes,
            "externalSendEnabled": self.external_send_enabled,
            "assignments": (_rtl_plan_page(plan, self.task_adapters)["items"] if summary_only else [{"providerId": a.provider_id, "modelId": a.model_id, "isLocal": a.is_local,
                "contextBytes": a.context_bytes, "inputDigest": a.input_digest,
                "executionAvailable": a.provider_id in self.task_adapters,
                "ranges": [ref_data(ref) for ref in a.slices]} for a in plan.assignments]),
            "unprocessedRanges": ([] if summary_only else [ref_data(ref) for ref in plan.unprocessed]), "diagnostics": list(plan.diagnostics)}
        if summary_only:
            result.update(assignmentCount=len(plan.assignments), unprocessedRangeCount=len(plan.unprocessed),
                providerIds=sorted({a.provider_id for a in plan.assignments if not a.is_local}),
                hasRemote=any(not a.is_local for a in plan.assignments),
                canExecute=bool(plan.assignments) and all(a.provider_id in self.task_adapters for a in plan.assignments))
        with self.task_lock:
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("specification planning canceled")
            if task.task_id in self.task_plans or task.task_id in self.task_jobs:
                raise ValueError("taskId already exists")
            self.task_plans[task.task_id] = (model, task, plan, context)
            while len(self.task_plans) > 32:
                self.task_plans.popitem(last=False)
        return result

    def plan_conflict_review(self, body):
        allowed = {"snapshotId", "traceId", "taskId", "sensitivity", "externalAllowed"}
        if not isinstance(body, dict) or set(body) - allowed:
            raise ValueError("invalid conflict review plan fields")
        snapshot_id, trace_id = body.get("snapshotId"), body.get("traceId")
        if not isinstance(snapshot_id, str) or not snapshot_id or len(snapshot_id) > 256:
            raise ValueError("snapshotId is required")
        if not isinstance(trace_id, str) or not task_router.ID.fullmatch(trace_id):
            raise ValueError("invalid traceId")
        task_id = body.get("taskId", "TASK-" + uuid.uuid4().hex.upper())
        sensitivity, external_allowed = body.get("sensitivity", "internal"), body.get("externalAllowed", False)
        if not isinstance(task_id, str) or not task_router.ID.fullmatch(task_id) or sensitivity not in task_router.SENSITIVITIES or not isinstance(external_allowed, bool):
            raise ValueError("invalid task identity or data policy")
        model = next((item for item in self.versions if item.snapshot_id == snapshot_id), None)
        if model is None: raise Changed("requested snapshot is not loaded")
        task, contexts = task_router.prepare_conflict_review_task(model, trace_id, task_id,
            sensitivity=sensitivity, external_allowed=external_allowed)
        plan = task_router.TaskRouter().plan(task, self.routing_providers(),
            external_send_enabled=self.external_send_enabled)
        def ref_data(ref):
            return {"artifactId": ref.artifact_id, "rangeId": ref.range_id, "startByte": ref.start_byte,
                "endByte": ref.end_byte, "startLine": ref.start_line, "endLine": ref.end_line, "digest": ref.digest}
        result = {"taskId": task.task_id, "snapshotId": task.snapshot_id, "profileId": task.profile_id,
            "taskDigest": task.digest, "traceId": trace_id, "status": plan.status,
            "strategy": "rationale_blind_source_review", "sourceBytes": sum(len(v) for v in contexts.values()),
            "coveredBytes": sum(ref.size_bytes for ref in task.slices), "complete": not plan.unprocessed,
            "contextBytes": task.context_bytes, "externalSendEnabled": self.external_send_enabled,
            "assignments": [{"providerId": a.provider_id, "modelId": a.model_id, "isLocal": a.is_local,
                "contextBytes": a.context_bytes, "inputDigest": a.input_digest,
                "executionAvailable": a.provider_id in self.task_adapters,
                "ranges": [ref_data(ref) for ref in a.slices]} for a in plan.assignments],
            "unprocessedRanges": [ref_data(ref) for ref in plan.unprocessed], "diagnostics": list(plan.diagnostics)}
        with self.task_lock:
            if task.task_id in self.task_plans or task.task_id in self.task_jobs: raise ValueError("taskId already exists")
            self.task_plans[task.task_id] = (model, task, plan, contexts)
            while len(self.task_plans) > 32: self.task_plans.popitem(last=False)
        return result

    def plan_change_impact(self, body):
        allowed = {"snapshotId", "baselineSnapshotId", "artifactIds", "taskId", "sensitivity", "externalAllowed"}
        if not isinstance(body, dict) or set(body) - allowed:
            raise ValueError("invalid change impact plan fields")
        snapshot_id = body.get("snapshotId")
        if not isinstance(snapshot_id, str) or not snapshot_id or len(snapshot_id) > 256:
            raise ValueError("snapshotId is required")
        baseline_id = body.get("baselineSnapshotId")
        if baseline_id is not None and (not isinstance(baseline_id, str) or not baseline_id or len(baseline_id) > 256):
            raise ValueError("invalid baselineSnapshotId")
        task_id = body.get("taskId", "TASK-" + uuid.uuid4().hex.upper())
        sensitivity, external_allowed = body.get("sensitivity", "internal"), body.get("externalAllowed", False)
        if not task_router.ID.fullmatch(task_id) or sensitivity not in task_router.SENSITIVITIES or not isinstance(external_allowed, bool):
            raise ValueError("invalid task identity or data policy")
        current = next((item for item in self.versions if item.snapshot_id == snapshot_id), None)
        if current is None: raise Changed("current snapshot is not loaded")
        if baseline_id is None:
            baseline = next((item for item in self.versions if item.snapshot_id != current.snapshot_id), None)
        else:
            baseline = next((item for item in self.versions if item.snapshot_id == baseline_id), None)
        if baseline is None: raise ValueError("change impact review requires a retained baseline snapshot")
        task, contexts = task_router.prepare_change_impact_task(baseline, current, task_id,
            artifact_ids=body.get("artifactIds"), sensitivity=sensitivity,
            external_allowed=external_allowed)
        plan = task_router.TaskRouter().plan(task, self.routing_providers(),
            external_send_enabled=self.external_send_enabled)
        identity = json.loads(task.preamble.decode("utf8"))
        result = {"taskId": task.task_id, "snapshotId": task.snapshot_id, "baselineSnapshotId": baseline.snapshot_id,
            "profileId": task.profile_id, "taskDigest": task.digest, "status": plan.status,
            "strategy": "snapshot_hash_graph_diff_bounded_current_source",
            "changedArtifacts": identity["changedArtifacts"], "changedRecordCount": identity["changedRecordCount"],
            "evidenceArtifactCount": len(identity["evidenceArtifacts"]),
            "impactedTraceCount": len(identity["impactedTraces"]),
            "sourceBytes": sum(identity["changedSourceBytes"]), "coveredBytes": sum(ref.size_bytes for ref in task.slices),
            "complete": all(item["complete"] for item in identity["sourceCoverage"].values()) and not plan.unprocessed,
            "contextBytes": task.context_bytes, "externalSendEnabled": self.external_send_enabled,
            "limitations": identity["limitations"],
            "assignments": [{"providerId": a.provider_id, "modelId": a.model_id, "isLocal": a.is_local,
                "contextBytes": a.context_bytes, "inputDigest": a.input_digest,
                "executionAvailable": a.provider_id in self.task_adapters,
                "ranges": [{"artifactId": ref.artifact_id, "rangeId": ref.range_id,
                    "startByte": ref.start_byte, "endByte": ref.end_byte, "startLine": ref.start_line,
                    "endLine": ref.end_line, "digest": ref.digest} for ref in a.slices]}
                for a in plan.assignments],
            "unprocessedRanges": [{"artifactId": ref.artifact_id, "rangeId": ref.range_id,
                "startByte": ref.start_byte, "endByte": ref.end_byte, "digest": ref.digest}
                for ref in plan.unprocessed], "diagnostics": list(plan.diagnostics)}
        with self.task_lock:
            if task.task_id in self.task_plans or task.task_id in self.task_jobs: raise ValueError("taskId already exists")
            self.task_plans[task.task_id] = (current, task, plan, contexts)
            while len(self.task_plans) > 32: self.task_plans.popitem(last=False)
        return result

    def _current_task_plan_locked(self, task_id, snapshot_id):
        """Resolve an executable plan only against the published snapshot."""
        if not isinstance(task_id, str) or not isinstance(snapshot_id, str):
            raise ValueError("invalid task identity")
        entry = self.task_plans.get(task_id)
        if (not entry or entry[1].snapshot_id != snapshot_id or not self.versions
                or self.versions[0].snapshot_id != snapshot_id):
            raise Changed("snapshot changed or task plan is unavailable; plan again")
        return entry

    def _require_current_task_snapshot(self, snapshot_id):
        with self.task_lock:
            if not self.versions or self.versions[0].snapshot_id != snapshot_id:
                raise Changed("snapshot changed; no further provider calls are permitted")

    def _snapshot_task_adapter(self, provider_id, snapshot_id):
        import sael.ai.providers as providers
        adapter = self.task_adapters[provider_id]
        if isinstance(adapter, providers.ResponsesAdapter):
            changes = {"send_policy": self.send_policy, "enforce_send_policy": True,
                       "policy_approval_authority": self.policy_approval_authority}
            if self.ai_work_policy is not None:
                changes.update(ai_policy=self.ai_work_policy,
                               ai_policy_external_send_enabled=self.external_send_enabled)
            adapter = replace(adapter, **changes)
        return SnapshotTaskAdapter(adapter,
                                   lambda: self._require_current_task_snapshot(snapshot_id),
                                   self.task_dispatch_budget, self.ai_work_policy, self.policy_approval_authority)

    def _check_resume_providers(self, assignments, task):
        specs = {spec.provider_id: spec for spec in self.task_providers}
        external = False
        for item in assignments:
            adapter = self.task_adapters.get(item.provider_id)
            if adapter is None:
                raise ValueError("provider adapter is not registered: " + item.provider_id)
            external |= not item.is_local
            spec = specs.get(item.provider_id)
            if (not spec or not spec.enabled or spec.model_id != item.model_id or spec.is_local != item.is_local
                    or task.kind not in spec.capabilities or task.sensitivity not in spec.allowed_sensitivity
                    or item.context_bytes > spec.max_input_bytes):
                raise Changed("provider policy changed; plan a new task")
            if (getattr(adapter, "provider_id", None) != item.provider_id
                    or getattr(adapter, "model_id", None) != item.model_id
                    or getattr(adapter, "is_local", None) != item.is_local):
                raise Changed("provider identity changed; plan a new task")
        if external and not (
                self.external_send_enabled and task.external_allowed):
            raise PermissionError("external context delivery is disabled")

    def _mark_task_snapshot_stale(self, job_id, snapshot_id):
        with self.task_lock:
            if self.versions and self.versions[0].snapshot_id == snapshot_id:
                return False
            job = self.task_jobs.get(job_id)
            if job:
                job.update(state="stale", message="snapshotが変わりました。最新版で再計画してください")
            return True

    def execute_change_impact(self, body):
        if not isinstance(body, dict) or set(body) != {"taskId", "snapshotId"}:
            raise ValueError("execute requires taskId and snapshotId")
        with self.task_lock:
            entry = self._current_task_plan_locked(body["taskId"], body["snapshotId"])
            model, task, plan, contexts = entry
            if task.kind != "review_change_impact" or not plan.assignments:
                raise ValueError("change impact plan has no executable assignments")
            missing = sorted({a.provider_id for a in plan.assignments} - set(self.task_adapters))
            if missing: raise ValueError("provider adapter is not registered: " + ", ".join(missing))
            if any(not a.is_local for a in plan.assignments) and not (self.external_send_enabled and task.external_allowed):
                raise PermissionError("external context delivery is disabled")
            if not self.task_slots.acquire(blocking=False): raise RuntimeError("task execution capacity is full")
            job_id = "TASKJOB-" + uuid.uuid4().hex.upper()
            job = {"jobId": job_id, "taskId": task.task_id, "snapshotId": task.snapshot_id,
                "profileId": task.profile_id, "state": "queued", "completedUnits": 0,
                "totalUnits": len(plan.assignments), "message": "キューに登録しました", "data": None,
                "diagnostics": [], "created": time.monotonic(), "taskKind": task.kind}
            self.task_jobs[job_id] = job; self.task_plans.pop(task.task_id, None)
        worker = threading.Thread(target=self._run_change_impact, args=(job_id, model, task, plan, contexts), daemon=True)
        try: worker.start()
        except RuntimeError:
            with self.task_lock: self.task_jobs.pop(job_id, None); self.task_slots.release()
            raise
        return {key: job[key] for key in ("jobId", "taskId", "snapshotId", "profileId", "state", "completedUnits", "totalUnits", "message")}

    def _run_change_impact(self, job_id, model, task, plan, contexts):
        with self.task_lock:
            job = self.task_jobs.get(job_id)
            if not job: self.task_slots.release(); return
            job["state"], job["message"] = "running", "変更snapshotから影響する要求・パタンを確認しています"
        results, failed, diagnostics = {}, [], list(plan.diagnostics)
        budget_stopped = threading.Event()
        try:
            def execute_one(assignment):
                adapter = self._snapshot_task_adapter(assignment.provider_id, task.snapshot_id)
                with source_range_reader(model.sources, root=model.root) as read_range, self.provider_execution(assignment.provider_id):
                    self._require_current_task_snapshot(task.snapshot_id)
                    return task_router.execute_change_impact_assignment(model, task, plan, assignment,
                        read_range, adapter, external_send_enabled=self.external_send_enabled)
            completed = 0
            parallelism = self.provider_parallelism(plan)
            with ThreadPoolExecutor(max_workers=parallelism, thread_name_prefix="sael-impact") as pool:
                for index, future in bounded_assignments(pool, stop_on_task_budget(execute_one, budget_stopped), plan.assignments,
                        limit=parallelism,
                        before_submit=lambda: self._require_current_task_snapshot(task.snapshot_id),
                        stop_requested=budget_stopped.is_set):
                    try: results[index] = future.result()
                    except Exception:
                        failed.extend(plan.assignments[index].slices)
                        diagnostics.append(f"change impact assignment {index + 1} failed validation or transport")
                    completed += 1
                    with self.task_lock:
                        current = self.task_jobs.get(job_id)
                        if current: current["completedUnits"] = completed
            if budget_stopped.is_set():
                failed = [ref for index, assignment in enumerate(plan.assignments) if index not in results
                          for ref in assignment.slices]
                diagnostics.append("provider dispatch budget exhausted or unknown; create a new task to continue")
            reports = [results[i] for i in sorted(results)]
            data = {"taskId": task.task_id, "snapshotId": task.snapshot_id, "profileId": task.profile_id,
                "baselineSnapshotId": json.loads(task.preamble)["baselineSnapshotId"],
                "status": "impact_review" if len(reports) == len(plan.assignments) and not plan.unprocessed
                    and all(report["status"] == "impact_review" for report in reports) else "incomplete_search",
                "reports": reports,
                "unprocessedRanges": [{"artifactId": r.artifact_id, "rangeId": r.range_id,
                    "startByte": r.start_byte, "endByte": r.end_byte, "digest": r.digest}
                    for r in (*plan.unprocessed, *failed)], "diagnostics": diagnostics}
            with self.task_lock:
                current = self.task_jobs.get(job_id)
                if current: current.update(state="completed", message="影響レビューは参考候補です。差分と根拠を確認してください。",
                    data=data, diagnostics=diagnostics, completedUnits=len(results))
        except Exception:
            with self.task_lock:
                current = self.task_jobs.get(job_id)
                if current: current.update(state="failed", message="change impact review failed", diagnostics=["change impact review failed"])
        finally:
            self._mark_task_snapshot_stale(job_id, task.snapshot_id)
            self.task_slots.release()

    def plan_checkpoint_links(self, body):
        allowed = {"snapshotId", "patternId", "artifactId", "taskId", "sensitivity", "externalAllowed", "maxSliceBytes", "maxContextBytes"}
        if not isinstance(body, dict) or set(body) - allowed:
            raise ValueError("invalid checkpoint link plan fields")
        snapshot_id, pattern_id, artifact_id = (body.get(key) for key in ("snapshotId", "patternId", "artifactId"))
        if not isinstance(snapshot_id, str) or not snapshot_id or len(snapshot_id) > 256:
            raise ValueError("snapshotId is required")
        if any(not isinstance(value, str) or not task_router.ID.fullmatch(value) for value in (pattern_id, artifact_id)):
            raise ValueError("patternId and artifactId are required")
        task_id = body.get("taskId", "TASK-" + uuid.uuid4().hex.upper())
        sensitivity, external_allowed = body.get("sensitivity", "internal"), body.get("externalAllowed", False)
        max_slice, max_context = body.get("maxSliceBytes", 128 * 1024), body.get("maxContextBytes", 1024 * 1024)
        if not task_router.ID.fullmatch(task_id) or sensitivity not in task_router.SENSITIVITIES or not isinstance(external_allowed, bool):
            raise ValueError("invalid task identity or data policy")
        model = next((item for item in self.versions if item.snapshot_id == snapshot_id), None)
        if model is None: raise Changed("requested snapshot is not loaded")
        task, source = task_router.prepare_checkpoint_link_task(model, pattern_id, artifact_id, task_id,
            sensitivity=sensitivity, external_allowed=external_allowed,
            max_slice_bytes=max_slice, max_context_bytes=max_context)
        plan = task_router.TaskRouter().plan(task, self.routing_providers(), external_send_enabled=self.external_send_enabled)
        task_identity = json.loads(task.preamble.decode("utf8"))
        def ref_data(ref):
            return {"artifactId": ref.artifact_id, "rangeId": ref.range_id, "startByte": ref.start_byte,
                    "endByte": ref.end_byte, "startLine": ref.start_line, "endLine": ref.end_line, "digest": ref.digest}
        result = {"taskId": task.task_id, "snapshotId": task.snapshot_id, "profileId": task.profile_id,
            "taskDigest": task.digest, "patternId": pattern_id, "artifactId": artifact_id,
            "status": plan.status, "strategy": task_identity["samplingStrategy"], "sourceBytes": source.stamp[2],
            "coveredBytes": sum(ref.size_bytes for ref in task.slices),
            "complete": task_identity["coverageComplete"] and not plan.unprocessed,
            "contextBytes": task.context_bytes, "externalSendEnabled": self.external_send_enabled,
            "assignments": [{"providerId": a.provider_id, "modelId": a.model_id, "isLocal": a.is_local,
                "contextBytes": a.context_bytes, "inputDigest": a.input_digest,
                "executionAvailable": a.provider_id in self.task_adapters,
                "ranges": [ref_data(ref) for ref in a.slices]} for a in plan.assignments],
            "unprocessedRanges": [ref_data(ref) for ref in plan.unprocessed], "diagnostics": list(plan.diagnostics)}
        with self.task_lock:
            if task.task_id in self.task_plans or task.task_id in self.task_jobs: raise ValueError("taskId already exists")
            self.task_plans[task.task_id] = (model, task, plan, source)
            while len(self.task_plans) > 32: self.task_plans.popitem(last=False)
        return result

    def execute_checkpoint_links(self, body):
        if not isinstance(body, dict) or set(body) != {"taskId", "snapshotId"}:
            raise ValueError("execute requires taskId and snapshotId")
        with self.task_lock:
            entry = self._current_task_plan_locked(body["taskId"], body["snapshotId"])
            model, task, plan, context = entry
            if task.kind != "propose_checkpoint_links" or not plan.assignments: raise ValueError("checkpoint plan has no executable assignments")
            missing = sorted({a.provider_id for a in plan.assignments} - set(self.task_adapters))
            if missing: raise ValueError("provider adapter is not registered: " + ", ".join(missing))
            if any(not a.is_local for a in plan.assignments) and not (self.external_send_enabled and task.external_allowed):
                raise PermissionError("external context delivery is disabled")
            if not self.task_slots.acquire(blocking=False): raise RuntimeError("task execution capacity is full")
            job_id = "TASKJOB-" + uuid.uuid4().hex.upper()
            job = {"jobId": job_id, "taskId": task.task_id, "snapshotId": task.snapshot_id,
                "profileId": task.profile_id, "state": "queued", "completedUnits": 0,
                "totalUnits": len(plan.assignments), "message": "キューに登録しました", "data": None,
                "diagnostics": [], "created": time.monotonic(), "taskKind": task.kind}
            self.task_jobs[job_id] = job; self.task_plans.pop(task.task_id, None)
        worker = threading.Thread(target=self._run_checkpoint_links, args=(job_id, model, task, plan, context), daemon=True)
        try: worker.start()
        except RuntimeError:
            with self.task_lock: self.task_jobs.pop(job_id, None); self.task_slots.release()
            raise
        return {key: job[key] for key in ("jobId", "taskId", "snapshotId", "profileId", "state", "completedUnits", "totalUnits", "message")}

    def _run_checkpoint_links(self, job_id, model, task, plan, context):
        with self.task_lock:
            job = self.task_jobs.get(job_id)
            if not job: self.task_slots.release(); return
            job["state"], job["message"] = "running", "checkpointと検証ソースの対応を照合しています"
        proposals, unresolved, failed, diagnostics = [], [], [], list(plan.diagnostics)
        try:
            for index, assignment in enumerate(plan.assignments):
                try:
                    adapter = self._snapshot_task_adapter(assignment.provider_id, task.snapshot_id)
                    with source_range_reader({ref.artifact_id: context for ref in assignment.slices}, root=model.root) as read_range, \
                            self.provider_execution(assignment.provider_id):
                        self._require_current_task_snapshot(task.snapshot_id)
                        result = task_router.execute_checkpoint_link_assignment(model, task, plan, assignment,
                            read_range, adapter, external_send_enabled=self.external_send_enabled)
                    proposals.extend(result["proposals"][:200-len(proposals)]); unresolved.extend(result["unresolved"])
                except TaskBudgetExhausted:
                    failed.extend(ref for item in plan.assignments[index:] for ref in item.slices)
                    diagnostics.append("provider dispatch budget exhausted or unknown; create a new task to continue")
                    break
                except Exception as exc:
                    failed.extend(assignment.slices); diagnostics.append(f"checkpoint assignment {index + 1} failed validation or transport: {type(exc).__name__}: {exc}")
                    raise
                with self.task_lock:
                    current = self.task_jobs.get(job_id)
                    if current: current["completedUnits"] = index + 1
            data = {"taskId": task.task_id, "snapshotId": task.snapshot_id, "profileId": task.profile_id,
                "status": "completed" if not failed and not plan.unprocessed and json.loads(task.preamble)["coverageComplete"] else "incomplete_search",
                "proposals": proposals, "unresolved": unresolved,
                "unprocessedRanges": [{"artifactId": r.artifact_id, "rangeId": r.range_id,
                    "startByte": r.start_byte, "endByte": r.end_byte, "digest": r.digest}
                    for r in (*plan.unprocessed, *failed)], "diagnostics": diagnostics}
            with self.task_lock:
                current = self.task_jobs.get(job_id)
                if current: current.update(state="completed", message="Trace候補と根拠を確認してください", data=data, diagnostics=diagnostics)
        except Exception as exc:
            with self.task_lock:
                current = self.task_jobs.get(job_id)
                if current: current.update(state="failed", message="checkpoint link task failed", diagnostics=diagnostics)
        finally:
            self._mark_task_snapshot_stale(job_id, task.snapshot_id)
            self.task_slots.release()

    def save_checkpoint_link_candidate(self, body):
        if (not isinstance(body, dict) or set(body) != {"taskId", "snapshotId", "traceId", "reason"}
                or any(not isinstance(body.get(k), str) for k in ("taskId", "snapshotId", "traceId", "reason"))
                or not body["reason"].strip() or len(body["reason"]) > 2000):
            raise ValueError("save requires task, snapshot, Trace and review reason")
        with self.task_lock:
            job = next((item for item in reversed(self.task_jobs.values())
                if item["taskId"] == body["taskId"] and item["snapshotId"] == body["snapshotId"]), None)
            if not job or job["state"] != "completed" or not job.get("data"):
                raise Changed("checkpoint candidate job is unavailable or stale")
            candidate = next((item for item in job["data"].get("proposals", []) if item.get("id") == body["traceId"]), None)
            if not candidate: raise ValueError("candidate does not belong to this completed task")
        with self.lock, publication_lock(self.project):
            current = model_loader.load(self.project, self.profile, previous=self.versions[0] if self.versions else None, verify=True)
            if current.snapshot_id != body["snapshotId"]: raise Changed("snapshot changed; reload before saving")
            candidate = json.loads(json.dumps(candidate))
            candidate.setdefault("extensions", {})["candidateReview"] = {
                "reviewer": getpass.getuser(), "reviewedAt": datetime.now(timezone.utc).isoformat(),
                "reason": body["reason"].strip(), "snapshotId": current.snapshot_id}
            record_id = reviews.write(self.project, current, "/api/v1/proposals", {
                "expectedSnapshotId": body["snapshotId"], "profileId": current.profile,
                "record": candidate})
            updated = self.publish(model_loader.load(self.project, self.profile, previous=current))
        return {"snapshotId": updated.snapshot_id, "profileId": updated.profile,
            "data": {"recordId": record_id, "newSnapshotId": updated.snapshot_id}}

    def execute_conflict_review(self, body):
        if not isinstance(body, dict) or set(body) != {"taskId", "snapshotId"}:
            raise ValueError("execute requires taskId and snapshotId")
        with self.task_lock:
            entry = self._current_task_plan_locked(body["taskId"], body["snapshotId"])
            model, task, plan, contexts = entry
            if task.kind != "review_conflict" or not plan.assignments: raise ValueError("review task has no executable assignment")
            missing = sorted({a.provider_id for a in plan.assignments} - set(self.task_adapters))
            if missing: raise ValueError("provider adapter is not registered: " + ", ".join(missing))
            if any(not a.is_local for a in plan.assignments) and not (self.external_send_enabled and task.external_allowed):
                raise PermissionError("external context delivery is disabled")
            if not self.task_slots.acquire(blocking=False): raise RuntimeError("task execution capacity is full")
            job_id = "TASKJOB-" + uuid.uuid4().hex.upper()
            job = {"jobId": job_id, "taskId": task.task_id, "snapshotId": task.snapshot_id,
                "profileId": task.profile_id, "state": "queued", "completedUnits": 0,
                "totalUnits": len(plan.assignments), "message": "キューに登録しました", "data": None,
                "diagnostics": [], "created": time.monotonic(), "taskKind": task.kind}
            self.task_jobs[job_id] = job; self.task_plans.pop(task.task_id, None)
        worker = threading.Thread(target=self._run_conflict_review, args=(job_id, model, task, plan, contexts), daemon=True)
        try: worker.start()
        except RuntimeError:
            with self.task_lock: self.task_jobs.pop(job_id, None); self.task_slots.release()
            raise
        return {key: job[key] for key in ("jobId", "taskId", "snapshotId", "profileId", "state", "completedUnits", "totalUnits", "message")}

    def _run_conflict_review(self, job_id, model, task, plan, contexts):
        with self.task_lock:
            job = self.task_jobs.get(job_id)
            if not job: self.task_slots.release(); return
            job["state"], job["message"] = "running", "別モデルが仕様とRTLを独立照合しています"
        results, failed, diagnostics = {}, [], list(plan.diagnostics)
        budget_stopped = threading.Event()
        try:
            def execute_one(assignment):
                def read_range(ref):
                    payload = contexts.get(ref.range_id)
                    if payload is None or len(payload) != ref.size_bytes or hashlib.sha256(payload).hexdigest() != ref.digest:
                        raise Changed("review context changed")
                    return payload
                adapter = self._snapshot_task_adapter(assignment.provider_id, task.snapshot_id)
                with self.provider_execution(assignment.provider_id):
                    self._require_current_task_snapshot(task.snapshot_id)
                    return task_router.execute_conflict_review_assignment(model, task, plan, assignment,
                        read_range, adapter, external_send_enabled=self.external_send_enabled)
            completed = 0
            last_partial = 0.0
            capacities = self.planned_provider_capacities(plan)
            parallelism = max(1, min(MAX_PROVIDER_PARALLELISM_PER_JOB, sum(capacities.values())))
            with ThreadPoolExecutor(max_workers=parallelism, thread_name_prefix="sael-review") as pool:
                for end, batch in provider_ordered_batches(pool, stop_on_task_budget(execute_one, budget_stopped), plan.assignments,
                        capacities, limit=parallelism,
                        before_submit=lambda: self._require_current_task_snapshot(task.snapshot_id),
                        stop_requested=budget_stopped.is_set):
                    errors = set()
                    for index, future in batch:
                        try: results[index] = future.result()
                        except Exception: errors.add(index)
                        completed += 1
                    with self.task_lock:
                        current = self.task_jobs.get(job_id)
                        if current: current["completedUnits"] = completed
                    for index, _future in batch:
                        if index in errors:
                            failed.extend(plan.assignments[index].slices)
                            diagnostics.append(f"independent review assignment {index + 1} failed validation or transport")
                    now = time.monotonic()
                    if end < len(plan.assignments) and now - last_partial < 0.25:
                        continue
                    last_partial = now
                    partial = {"taskId": task.task_id, "snapshotId": task.snapshot_id, "profileId": task.profile_id,
                        "status": "in_progress", "reviews": [results[k] for k in sorted(results)],
                        "unprocessedRanges": [{"artifactId": r.artifact_id, "rangeId": r.range_id,
                            "startByte": r.start_byte, "endByte": r.end_byte, "digest": r.digest}
                            for r in (*plan.unprocessed, *failed, *(r for batch in plan.assignments[end:] for r in batch.slices))],
                        "diagnostics": list(diagnostics)}
                    with self.task_lock:
                        current = self.task_jobs.get(job_id)
                        if current: current.update(data=partial, message="独立レビューの途中結果を確認できます")
            if budget_stopped.is_set():
                failed = [ref for index, assignment in enumerate(plan.assignments) if index not in results
                          for ref in assignment.slices]
                diagnostics.append("provider dispatch budget exhausted or unknown; create a new task to continue")
            reviews = [results[k] for k in sorted(results)]
            if failed or plan.unprocessed: verdict = "insufficient"
            elif any(item["verdict"] == "contradicted" for item in reviews): verdict = "contradicted"
            elif len(reviews) == 1 and reviews[0]["verdict"] == "supported": verdict = "supported"
            else: verdict = "insufficient"
            data = {"taskId": task.task_id, "snapshotId": task.snapshot_id, "profileId": task.profile_id,
                "status": "completed_review", "verdict": verdict, "reviews": reviews,
                "unprocessedRanges": [{"artifactId": r.artifact_id, "rangeId": r.range_id,
                    "startByte": r.start_byte, "endByte": r.end_byte, "digest": r.digest}
                    for r in (*plan.unprocessed, *failed)], "diagnostics": diagnostics}
            with self.task_lock:
                current = self.task_jobs.get(job_id)
                if current: current.update(state="completed", message="独立レビュー結果を人が確認してください",
                    data=data, diagnostics=diagnostics, completedUnits=current["totalUnits"])
        except Exception:
            with self.task_lock:
                current = self.task_jobs.get(job_id)
                if current: current.update(state="failed", message="独立レビューに失敗しました", diagnostics=["conflict review failed"])
        finally:
            self._mark_task_snapshot_stale(job_id, task.snapshot_id)
            self.task_slots.release()

    def execute_requirement_task(self, body):
        if not isinstance(body, dict) or set(body) != {"taskId", "snapshotId"}:
            raise ValueError("execute requires taskId and snapshotId")
        with self.task_lock:
            entry = self._current_task_plan_locked(body["taskId"], body["snapshotId"])
            model, task, plan, context = entry
            if task.kind != "extract_requirement" or not plan.assignments:
                raise ValueError("requirement task has no executable assignments")
            missing = sorted({a.provider_id for a in plan.assignments} - set(self.task_adapters))
            if missing:
                raise ValueError("provider adapter is not registered: " + ", ".join(missing))
            if any(not a.is_local for a in plan.assignments) and not (self.external_send_enabled and task.external_allowed):
                raise PermissionError("external context delivery is disabled")
            if not self.task_slots.acquire(blocking=False):
                raise RuntimeError("task execution capacity is full")
            job_id = "TASKJOB-" + uuid.uuid4().hex.upper()
            job = {"jobId": job_id, "taskId": task.task_id, "snapshotId": task.snapshot_id,
                "profileId": task.profile_id, "state": "queued", "completedUnits": 0,
                "totalUnits": len(plan.assignments), "message": "キューに登録しました", "data": None,
                "diagnostics": [], "created": time.monotonic(), "taskKind": task.kind}
            self.task_jobs[job_id] = job
            self.task_plans.pop(task.task_id, None)
        worker = threading.Thread(target=self._run_requirement_task,
            args=(job_id, model, task, plan, context), daemon=True)
        try:
            worker.start()
        except RuntimeError:
            with self.task_lock:
                self.task_jobs.pop(job_id, None); self.task_slots.release()
            raise
        return {key: job[key] for key in ("jobId", "taskId", "snapshotId", "profileId", "state", "completedUnits", "totalUnits", "message")}

    def _run_requirement_task(self, job_id, model, task, plan, context):
        with self.task_lock:
            job = self.task_jobs.get(job_id)
            if not job:
                self.task_slots.release(); return
            job["state"], job["message"] = "running", "仕様範囲を分割して要求候補を抽出しています"
        candidates, diagnostics, unresolved = [], list(plan.diagnostics), []
        finished, partial_refs = set(), {}
        with self.task_lock:
            job["_plan"], job["_finishedAssignments"] = plan, finished
            job["data"] = {"taskId": task.task_id, "snapshotId": task.snapshot_id,
                "profileId": task.profile_id, "status": "in_progress", "proposals": [], "diagnostics": diagnostics}
        completed_units = 0
        last_partial = 0.0
        budget_stopped = threading.Event()
        try:
            def execute_one(assignment):
                adapter = self._snapshot_task_adapter(assignment.provider_id, task.snapshot_id)
                with source_range_reader(model.sources, root=model.root) as read_range, self.provider_execution(assignment.provider_id):
                    self._require_current_task_snapshot(task.snapshot_id)
                    return task_router.execute_requirement_assignment(model, task, plan, assignment,
                        read_range, adapter, external_send_enabled=self.external_send_enabled)
            capacities = self.planned_provider_capacities(plan)
            parallelism = max(1, min(MAX_PROVIDER_PARALLELISM_PER_JOB, sum(capacities.values())))
            with ThreadPoolExecutor(max_workers=parallelism,
                                    thread_name_prefix="sael-spec-provider") as pool:
                for batch_end, batch in provider_ordered_batches(pool, stop_on_task_budget(execute_one, budget_stopped), plan.assignments,
                        capacities, limit=parallelism,
                        before_submit=lambda: self._require_current_task_snapshot(task.snapshot_id),
                        stop_requested=budget_stopped.is_set):
                    results, errors = {}, set()
                    for index, future in batch:
                        try: results[index] = future.result()
                        except Exception: errors.add(index)
                        completed_units += 1
                    with self.task_lock:
                        current = self.task_jobs.get(job_id)
                        if current: current["completedUnits"] = completed_units
                    for index, _future in batch:
                        assignment = plan.assignments[index]
                        if index in errors:
                            if len(diagnostics) < 100:
                                diagnostics.append(f"assignment {index + 1} failed validation or transport")
                            continue
                        remaining = max(0, 100-len(candidates))
                        candidates.extend(results[index]["proposals"][:remaining])
                        pending = results[index].get("unresolved", [])
                        unresolved.extend(pending[:max(0, 500-len(unresolved))])
                        if len(results[index]["proposals"]) > remaining:
                            diagnostics.append("candidate limit reached; remaining source ranges are incomplete")
                        else:
                            missing_ids = {r["rangeId"] for r in results[index].get("unprocessedRanges", [])}
                            missing_ids.update(r["rangeId"] for r in pending)
                            if missing_ids:
                                if len(missing_ids) < len(assignment.slices):
                                    partial_refs[index] = tuple(ref for ref in assignment.slices if ref.range_id in missing_ids)
                                if results[index].get("unprocessedRanges") and len(diagnostics) < 100:
                                    diagnostics.append(f"assignment {index + 1} omitted source ranges; search is incomplete")
                            else:
                                with self.task_lock:
                                    finished.add(index)
                    now = time.monotonic()
                    if len(candidates) >= 100 or len(unresolved) >= 500:
                        diagnostics.append("result limit reached; remaining source ranges are incomplete")
                        break
                    if batch_end < len(plan.assignments) and now - last_partial < 0.25:
                        continue
                    last_partial = now
                    partial = {"taskId": task.task_id, "snapshotId": task.snapshot_id,
                        "profileId": task.profile_id, "status": "in_progress", "proposals": list(candidates),
                        "diagnostics": list(diagnostics)}
                    with self.task_lock:
                        current = self.task_jobs.get(job_id)
                        if current: current.update(data=partial, message="途中候補を確認できます")
            if budget_stopped.is_set():
                diagnostics.append("provider dispatch budget exhausted or unknown; create a new task to continue")
            remaining_refs = tuple(chain(plan.unprocessed,
                (ref for index, assignment in enumerate(plan.assignments) if index not in finished
                 for ref in partial_refs.get(index, assignment.slices))))
            status = "incomplete_search" if remaining_refs else "proposed" if candidates else "needs_input"
            data = {"taskId": task.task_id, "snapshotId": task.snapshot_id, "profileId": task.profile_id,
                "status": status, "proposals": candidates[:100], "unresolved": unresolved,
                "diagnostics": diagnostics + ([] if json.loads(task.preamble)["coverageComplete"]
                    else ["Evenly sampled source windows leave unsearched bytes; absence of a candidate is not evidence of no link."])}
            with self.task_lock:
                current = self.task_jobs.get(job_id)
                if current:
                    current.pop("_plan", None)
                    current.pop("_finishedAssignments", None)
                    current["_unprocessedRefs"] = remaining_refs
                    current.update(state="completed", message="仕様候補の抽出結果を確認できます",
                        data=data, diagnostics=diagnostics, completedUnits=completed_units)
        except Exception:
            with self.task_lock:
                current = self.task_jobs.get(job_id)
                if current: current.update(state="failed", message="仕様候補の抽出に失敗しました", diagnostics=["requirement task failed"])
        finally:
            self._mark_task_snapshot_stale(job_id, task.snapshot_id)
            self.task_slots.release()

    def save_requirement_candidate(self, body):
        if (not isinstance(body, dict) or set(body) != {"taskId", "snapshotId", "requirementId", "reason"}
                or any(not isinstance(body.get(k), str) for k in ("taskId", "snapshotId", "requirementId", "reason"))
                or not body["reason"].strip()):
            raise ValueError("save requires taskId, snapshotId, requirementId and review reason")
        with self.task_lock:
            job = next((j for j in reversed(self.task_jobs.values()) if j["taskId"] == body["taskId"]
                and j["snapshotId"] == body["snapshotId"] and j.get("taskKind") == "extract_requirement"), None)
            if not job or job["state"] != "completed" or not job.get("data"):
                raise Changed("requirement candidate job is unavailable or incomplete")
            candidate = next((item for item in job["data"].get("proposals", [])
                if item["record"].get("id") == body["requirementId"]), None)
            if not candidate: raise ValueError("candidate does not belong to this completed task")
        with self.lock, publication_lock(self.project):
            model = model_loader.load(self.project, self.profile, previous=self.versions[0] if self.versions else None, verify=True)
            if model.snapshot_id != body["snapshotId"]: raise Changed("snapshot changed; reload and review the candidate")
            record_id = reviews.write(self.project, model, "/api/v1/requirement-proposals", {
                "expectedSnapshotId": body["snapshotId"], "profileId": model.profile,
                "record": candidate["record"], "anchors": [candidate["anchor"]], "reason": body["reason"]})
            updated = self.publish(model_loader.load(self.project, self.profile, previous=model))
        return {"snapshotId": updated.snapshot_id, "profileId": updated.profile,
            "data": {"recordId": record_id, "newSnapshotId": updated.snapshot_id}}

    def execute_rtl_task(self, body):
        if not isinstance(body, dict) or set(body) != {"taskId", "snapshotId"}:
            raise ValueError("execute requires taskId and snapshotId")
        task_id, snapshot_id = body["taskId"], body["snapshotId"]
        if (not isinstance(task_id, str) or not task_router.ID.fullmatch(task_id)
                or not isinstance(snapshot_id, str)):
            raise ValueError("invalid task identity")
        with self.task_lock:
            entry = self._current_task_plan_locked(task_id, snapshot_id)
            model, task, plan = entry[:3]
            if task.kind != "propose_rtl_links":
                raise ValueError("task plan is not for RTL link proposals")
            if not plan.assignments:
                raise ValueError("route plan has no executable assignments")
            missing = sorted({item.provider_id for item in plan.assignments} - set(self.task_adapters))
            if missing:
                raise ValueError("provider adapter is not registered: " + ", ".join(missing))
            if any(not item.is_local for item in plan.assignments) and not (
                    self.external_send_enabled and task.external_allowed):
                raise PermissionError("external context delivery is disabled")
            if not self.task_slots.acquire(blocking=False):
                raise RuntimeError("task execution capacity is full")
            job_id = "TASKJOB-" + uuid.uuid4().hex.upper()
            job = {"jobId": job_id, "taskId": task_id, "snapshotId": snapshot_id,
                   "profileId": task.profile_id, "state": "queued", "completedUnits": 0,
                   "totalUnits": len(plan.assignments), "message": "キューに登録しました",
                   "data": None, "diagnostics": [], "created": time.monotonic(),
                   "_task": task, "_plan": plan, "_model": model,
                   "_finishedAssignments": AssignmentProgress(len(plan.assignments)), "_cancelRequested": False}
            self.task_jobs[job_id] = job
            try:
                self._persist_rtl_job_locked(job)
            except Exception:
                self.task_jobs.pop(job_id, None)
                self.task_slots.release()
                raise
            self.task_plans.pop(task_id, None)
            while len(self.task_jobs) > 32:
                removable = next((key for key, value in self.task_jobs.items()
                                  if value["state"] not in {"queued", "running"}
                                  and "_pat" not in value), None)
                if removable is None:
                    break
                self.task_jobs.pop(removable)
        worker = threading.Thread(target=self._run_rtl_task, args=(job_id,), daemon=True)
        try:
            worker.start()
        except RuntimeError:
            with self.task_lock:
                self.task_jobs.pop(job_id, None)
                self.task_slots.release()
            raise
        return {key: job[key] for key in ("jobId", "taskId", "snapshotId", "profileId",
                                          "state", "completedUnits", "totalUnits", "message")}

    def execute_pattern_task(self, body):
        if not isinstance(body, dict) or set(body) != {"taskId", "snapshotId"}:
            raise ValueError("execute requires taskId and snapshotId")
        task_id, snapshot_id = body["taskId"], body["snapshotId"]
        if not isinstance(task_id, str) or not task_router.ID.fullmatch(task_id) or not isinstance(snapshot_id, str):
            raise ValueError("invalid task identity")
        with self.task_lock:
            entry = self._current_task_plan_locked(task_id, snapshot_id)
            model, task, plan, context_ranges = entry
            if task.kind != "propose_pattern":
                raise ValueError("task plan is not for verification-pattern proposals")
            if not plan.assignments:
                raise ValueError("route plan has no executable assignments")
            missing = sorted({item.provider_id for item in plan.assignments} - set(self.task_adapters))
            if missing:
                raise ValueError("provider adapter is not registered: " + ", ".join(missing))
            if any(not item.is_local for item in plan.assignments) and not (
                    self.external_send_enabled and task.external_allowed):
                raise PermissionError("external context delivery is disabled")
            if not self.task_slots.acquire(blocking=False):
                raise RuntimeError("task execution capacity is full")
            job_id = "TASKJOB-" + uuid.uuid4().hex.upper()
            job = {"jobId": job_id, "taskId": task_id, "snapshotId": snapshot_id,
                   "profileId": task.profile_id, "state": "queued", "completedUnits": 0,
                   "totalUnits": len(plan.assignments), "message": "キューに登録しました",
                   "data": None, "diagnostics": [], "created": time.monotonic(),
                   "_pat": self._new_pattern_state(model, task, plan, context_ranges)}
            self.task_jobs[job_id] = job
            try:
                self._persist_pattern_job_locked(job)
            except (ValueError, OSError, sqlite3.Error):
                self.task_jobs.pop(job_id, None)
                self.task_slots.release()
                raise
            self.task_plans.pop(task_id, None)
            while len(self.task_jobs) > 32:
                removable = next((key for key, value in self.task_jobs.items()
                                  if value["state"] not in {"queued", "running"}
                                  and "_pat" not in value), None)
                if removable is None:
                    break
                self.task_jobs.pop(removable)
        worker = threading.Thread(target=self._run_pattern_task, args=(job_id,), daemon=True)
        try:
            worker.start()
        except RuntimeError:
            with self.task_lock:
                self.task_jobs.pop(job_id, None)
                self.task_slots.release()
            raise
        return {key: job[key] for key in ("jobId", "taskId", "snapshotId", "profileId",
                                          "state", "completedUnits", "totalUnits", "message")}

    @staticmethod
    def _new_pattern_state(model, task, plan, context_ranges):
        return {"model": model, "task": task, "plan": plan, "context": context_ranges,
                "candidates": [], "unresolved": {}, "searched": set(), "finished": AssignmentProgress(len(plan.assignments)),
                "failed": set(), "truncated": False, "duplicates": 0}

    def _run_pattern_task(self, job_id, model=None, task=None, plan=None, context_ranges=None):
        with self.task_lock:
            job = self.task_jobs.get(job_id)
            if not job:
                self.task_slots.release()
                return
            if model is not None:                      # first run: keep the inputs so a canceled job can resume
                job["_pat"] = self._new_pattern_state(model, task, plan, context_ranges)
            state = job["_pat"]
            model, task, plan, context_ranges = state["model"], state["task"], state["plan"], state["context"]
            job["state"], job["message"] = "running", "要求・義務から候補パタンを生成しています"
            state["failed"] = set()                    # failed assignments are retried by a resume, never kept as done
        position_type = 'I' if len(plan.assignments) < 2**32 else 'Q'
        remaining = array(position_type, (i for i in range(len(plan.assignments)) if i not in state["finished"]))
        diagnostics = list(plan.diagnostics)
        canceled = False
        completed_result = False
        budget_stopped = threading.Event()

        def is_canceled():
            with self.task_lock:
                current = self.task_jobs.get(job_id)
                return current is None or bool(current.get("_cancelRequested"))

        def stop_if_canceled():
            if is_canceled():
                raise _PatternCanceled()

        try:
            def execute_one(assignment):
                stop_if_canceled()                    # only an assignment that has not started is skipped
                def read_range(ref):
                    payload = context_ranges.get(ref.range_id)
                    if payload is None or len(payload) != ref.size_bytes:
                        raise Changed("task context is unavailable")
                    if hashlib.sha256(payload).hexdigest() != ref.digest:
                        raise Changed("task context digest changed")
                    return payload
                adapter = self._snapshot_task_adapter(assignment.provider_id, task.snapshot_id)
                with self.provider_execution(assignment.provider_id, is_canceled):
                    self._require_current_task_snapshot(task.snapshot_id)
                    try:
                        return task_router.execute_pattern_assignment(model, task, plan, assignment,
                            read_range, adapter, external_send_enabled=self.external_send_enabled)
                    except TaskBudgetExhausted:
                        budget_stopped.set()
                        raise

            try:
                parallelism = self.provider_parallelism(plan)
                capacities = self.planned_provider_capacities(plan)
                with ThreadPoolExecutor(max_workers=parallelism,
                                        thread_name_prefix="sael-pattern") as pool:
                    for end, batch in provider_ordered_batches(pool, execute_one,
                            IndexedAssignments(plan.assignments, remaining), capacities, limit=parallelism,
                            before_submit=lambda: self._require_current_task_snapshot(task.snapshot_id),
                            stop_requested=lambda: budget_stopped.is_set() or is_canceled()):
                        with self.task_lock:
                            for index, future in batch:
                                real = remaining[index]
                                try:
                                    result = future.result()
                                    known = {task_router.pattern_candidate_key(item) for item in state["candidates"]}
                                    known_ids = {item["id"] for item in state["candidates"] if item.get("id") is not None}
                                    fresh = []
                                    for item in result["proposals"]:
                                        key = task_router.pattern_candidate_key(item)
                                        if key in known or item.get("id") is not None and item["id"] in known_ids:
                                            state["duplicates"] += 1
                                            continue
                                        known.add(key)
                                        if item.get("id") is not None:
                                            known_ids.add(item["id"])
                                        fresh.append(item)
                                    available = 100 - len(state["candidates"])
                                    state["truncated"] |= len(fresh) > available
                                    state["candidates"].extend(fresh[:available])
                                    state["unresolved"].update({item["requirementId"]: item for item in result["unresolved"]})
                                    state["searched"].update(result["searchedArtifactIds"])
                                    state["finished"].add(real)
                                except (_PatternCanceled, source_index.IndexCancelled):
                                    canceled = True       # never started: neither done nor failed, resume runs it
                                except Exception:
                                    state["failed"].add(real)
                                    diagnostics.append(f"assignment {real + 1} failed validation or transport")
                            current = self.task_jobs.get(job_id)
                            if current:
                                current["completedUnits"] = len(state["finished"])
                                current["data"] = self._pattern_partial(current, diagnostics)
                                self._persist_pattern_job_locked(current)
            except _PatternCanceled:
                canceled = True
            if budget_stopped.is_set():
                canceled = True
                diagnostics.append("provider dispatch budget exhausted or unknown; create a new task to continue")
            with self.task_lock:
                current = self.task_jobs.get(job_id)
                if current and current.get("_cancelRequested") and len(state["finished"]) < len(plan.assignments):
                    canceled = True
                if canceled and current:
                    current.update(message="中断処理を完了しています",
                                   diagnostics=diagnostics, data=self._pattern_partial(current, diagnostics))
                    return
            failed = [ref for i in sorted(state["failed"]) for ref in plan.assignments[i].slices]
            candidates, unresolved, searched = state["candidates"], state["unresolved"], state["searched"]
            truncated = state["truncated"]
            coverage = task_router.pattern_obligation_coverage(context_ranges, candidates)
            metadata = json.loads(task.preamble)
            coverage["unplannedRequirementIds"] = metadata.get("unplannedRequirementIds", [])
            coverage.update({key: metadata[key] for key in ("batchStart", "totalBatches", "nextBatchStart")
                             if key in metadata})
            if truncated:
                diagnostics.append("candidate limit reached; additional candidates were not retained")
            status = ("incomplete_search" if failed or plan.unprocessed or truncated or coverage["uncoveredObligationIds"]
                      or coverage["unplannedRequirementIds"] or coverage.get("nextBatchStart") is not None
                      else "proposed" if candidates else "needs_input")
            data = {"taskId": task.task_id, "snapshotId": task.snapshot_id,
                    "profileId": task.profile_id, "status": status,
                    "proposals": candidates[:100], "unresolved": list(unresolved.values())[:500],
                    "obligationCoverage": coverage, "duplicateCandidateCount": state["duplicates"],
                    "remainingAssignmentCount": len(plan.assignments) - len(state["finished"]),
                    "searchedArtifactIds": sorted(searched),
                    "unprocessedRanges": [{"artifactId": ref.artifact_id, "rangeId": ref.range_id,
                        "startByte": ref.start_byte, "endByte": ref.end_byte, "digest": ref.digest}
                        for ref in (*plan.unprocessed, *failed)], "diagnostics": diagnostics}
            with self.task_lock:
                current = self.task_jobs.get(job_id)
                if current:
                    current.update(data=data,
                                   diagnostics=diagnostics, completedUnits=len(state["finished"]))
                    completed_result = True
        except Exception:
            with self.task_lock:
                current = self.task_jobs.get(job_id)
                if current:
                    current.update(state="failed", message="候補生成に失敗しました",
                                   diagnostics=["pattern task failed"])
        finally:
            self._mark_task_snapshot_stale(job_id, task.snapshot_id)
            with self.task_lock:
                current = self.task_jobs.get(job_id)
                # Publish cancellation only after releasing the worker slot.
                # Otherwise a concurrent resume can race this worker's cleanup.
                self.task_slots.release()
                if current and canceled and current.get("state") != "stale":
                    current.update(state="canceled", message="呼出し上限に達しました。未処理割当を保持しています"
                                   if budget_stopped.is_set() else "中断しました。完了済みの割当は再開時に再実行しません")
                elif current and completed_result and current.get("state") != "stale":
                    current.update(state="completed", message="パタン候補の確認が完了しました")
                if current:
                    try:
                        self._persist_pattern_job_locked(current)
                    except (ValueError, OSError, sqlite3.Error):
                        current.update(state="failed", message="再開状態を保存できませんでした",
                                       data=None, diagnostics=["pattern checkpoint persistence failed"])
                    if current.get("state") != "canceled" and not (current.get("state") == "completed" and state["failed"]):
                        current.pop("_pat", None)

    @staticmethod
    def _pattern_partial(job, diagnostics):
        state, plan = job["_pat"], job["_pat"]["plan"]
        task = state["task"]
        return {"taskId": task.task_id, "snapshotId": task.snapshot_id, "profileId": task.profile_id,
                "status": "in_progress", "proposals": list(state["candidates"][:100]),
                "unresolved": list(state["unresolved"].values())[:500],
                "searchedArtifactIds": sorted(state["searched"]),
                "finishedAssignmentCount": len(state["finished"]),
                "remainingAssignmentCount": len(plan.assignments) - len(state["finished"]),
                "duplicateCandidateCount": state["duplicates"],
                "diagnostics": list(diagnostics)}

    def cancel_pattern_job(self, job_id, snapshot_id):
        with self.task_lock:
            job = self.task_jobs.get(job_id)
            if not job or job["snapshotId"] != snapshot_id or "_task" in job:        # RTL jobs are not pattern jobs
                raise Changed("pattern job is unavailable for this snapshot")
            if job["state"] not in {"queued", "running", "canceled"}:
                return self._public_task_job(job)                                    # already terminal: nothing to cancel
            if "_pat" not in job:
                raise Changed("pattern job is unavailable for this snapshot")
            if job["state"] in {"queued", "running"}:
                job["_cancelRequested"] = True
                job["message"] = "現在の割当を終えて中断します"
            return self._public_task_job(job)

    def resume_pattern_job(self, job_id, snapshot_id):
        with self.task_lock:
            job = self.task_jobs.get(job_id)
            if not job or job["snapshotId"] != snapshot_id or "_pat" not in job:
                raise Changed("pattern job is unavailable for this snapshot")
            retryable = (job["state"] == "completed" and bool(job["_pat"]["failed"])
                         and (job.get("data") or {}).get("status") == "incomplete_search")
            if job["state"] != "canceled" and not retryable:
                raise ValueError("only a canceled or partially failed pattern job can be resumed")
            if not self.versions or self.versions[0].snapshot_id != snapshot_id:
                job.update(state="stale", message="snapshotが変わりました。最新版で新しいタスクを作成してください")
                self._persist_pattern_job_locked(job)
                raise Changed("snapshot changed; plan a new task for the current snapshot")
            job["_pat"]["model"] = self.versions[0]
            plan = job["_pat"]["plan"]
            remaining = (item for i, item in enumerate(plan.assignments) if i not in job["_pat"]["finished"])
            self._check_resume_providers(remaining, job["_pat"]["task"])
            held = job["_pat"]["context"]
            for i, assignment in enumerate(plan.assignments):
                if i in job["_pat"]["finished"]:
                    continue
                for ref in assignment.slices:
                    payload = held.get(ref.range_id)
                    if (payload is None or len(payload) != ref.size_bytes
                            or hashlib.sha256(payload).hexdigest() != ref.digest):
                        job.update(state="stale", message="文脈digestが失効しました。最新版で新しいタスクを作成してください")
                        self._persist_pattern_job_locked(job)
                        raise Changed("task context digest changed; plan a new task")
            if not self.task_slots.acquire(blocking=False):
                raise RuntimeError("task execution capacity is full")
            previous_state = job["state"]
            job.update(state="queued", message="残りの割当を再開します", _cancelRequested=False)
            try:
                self._persist_pattern_job_locked(job)
            except (ValueError, OSError, sqlite3.Error):
                job.update(state=previous_state, message="再開状態を保存できませんでした")
                self.task_slots.release()
                raise
        worker = threading.Thread(target=self._run_pattern_task, args=(job_id,), daemon=True)
        try:
            worker.start()
        except RuntimeError:
            with self.task_lock:
                job.update(state=previous_state, message="再開に失敗しました")
                self.task_slots.release()
                self._persist_pattern_job_locked(job)
            raise
        return self.task_job(job_id, snapshot_id)

    def save_pattern_candidate(self, body):
        if (not isinstance(body, dict) or set(body) != {"taskId", "snapshotId", "patternId", "reason"}
                or any(not isinstance(body.get(key), str) for key in
                       ("taskId", "snapshotId", "patternId", "reason"))):
            raise ValueError("save requires taskId, snapshotId, patternId and review reason")
        if (not task_router.ID.fullmatch(body["taskId"])
                or not task_router.ID.fullmatch(body["patternId"])
                or not body["reason"].strip()):
            raise ValueError("invalid pattern candidate identity or review reason")
        with self.task_lock:
            job = next((item for item in reversed(self.task_jobs.values())
                        if item["taskId"] == body["taskId"]
                        and item["snapshotId"] == body["snapshotId"]), None)
            if job:
                job = self.task_jobs.get(job["jobId"])
            if not job or job["state"] != "completed" or not job.get("data"):
                raise Changed("pattern candidate job is unavailable or stale")
            candidate = next((item for item in job["data"].get("proposals", [])
                              if item.get("id") == body["patternId"]), None)
            if not candidate:
                raise ValueError("candidate does not belong to this completed task")
        with self.lock, publication_lock(self.project):
            model = model_loader.load(self.project, self.profile, previous=self.versions[0] if self.versions else None, verify=True)
            if model.snapshot_id != body["snapshotId"]:
                raise Changed("snapshot changed; reload and review the current candidate")
            record_id = reviews.write(self.project, model, "/api/v1/pattern-proposals", {
                "expectedSnapshotId": body["snapshotId"], "profileId": model.profile,
                "record": candidate, "reason": body["reason"]})
            updated = self.publish(model_loader.load(self.project, self.profile, previous=model))
        return {"snapshotId": updated.snapshot_id, "profileId": updated.profile,
                "data": {"recordId": record_id, "newSnapshotId": updated.snapshot_id}}

    def cancel_rtl_job(self, job_id, snapshot_id):
        with self.task_lock:
            job = self.task_jobs.get(job_id)
            if not job or job["snapshotId"] != snapshot_id or "_task" not in job:
                raise Changed("task job is unavailable for this snapshot")
            if job["state"] not in {"queued", "running"}:
                return self._public_task_job(job)
            job["_cancelRequested"] = True
            job["message"] = "現在の割当を終えてキャンセルします"
            self._persist_rtl_job_locked(job)
            return self._public_task_job(job)

    def resume_rtl_job(self, job_id, snapshot_id):
        with self.task_lock:
            job = self.task_jobs.get(job_id)
            if not job or job["snapshotId"] != snapshot_id or "_task" not in job:
                raise Changed("task job is unavailable for this snapshot")
            retryable = (job["state"] == "completed" and (job.get("data") or {}).get("status") == "incomplete_search"
                         and len(job["_finishedAssignments"]) < len(job["_plan"].assignments))
            if job["state"] != "canceled" and not retryable:
                raise ValueError("only a canceled or partially failed RTL job can be resumed")
            if not self.versions or self.versions[0].snapshot_id != snapshot_id:
                job["state"] = "stale"
                self._persist_rtl_job_locked(job)
                raise Changed("snapshot changed; plan a new task for the current snapshot")
            if job.get("_model") is None:
                raise Changed("snapshot model has not been loaded yet")
            self._check_resume_providers(
                (item for i, item in enumerate(job["_plan"].assignments)
                 if i not in job["_finishedAssignments"]), job["_task"])
            if not self.task_slots.acquire(blocking=False):
                raise RuntimeError("task execution capacity is full")
            previous_state = job["state"]
            job.update(state="queued", message="残りの割当を再開します", _cancelRequested=False)
            try:
                self._persist_rtl_job_locked(job)
            except Exception:
                job.update(state=previous_state, message="checkpointを書き込めず再開できません")
                self.task_slots.release()
                raise
        worker = threading.Thread(target=self._run_rtl_task, args=(job_id,), daemon=True)
        try:
            worker.start()
        except RuntimeError:
            with self.task_lock:
                job.update(state=previous_state, message="再開に失敗しました")
                self.task_slots.release()
                self._persist_rtl_job_locked(job)
            raise
        return self.task_job(job_id, snapshot_id)

    @staticmethod
    def _public_task_job(job, compact=False):
        result = {key: job[key] for key in ("jobId", "taskId", "snapshotId", "profileId",
            "state", "completedUnits", "totalUnits", "message", "data", "diagnostics")}
        data = result["data"]
        if not data:
            return result
        data = dict(data)
        if "_unprocessedRefs" in job:
            refs = job["_unprocessedRefs"]
            if compact:
                data["unprocessedRangeCount"] = len(refs)
            else:
                data["unprocessedRanges"] = [_range_wire(ref) for ref in refs]
        if data.get("status") == "in_progress" and "_plan" in job and "unprocessedRanges" not in data:
            plan, finished = job["_plan"], job["_finishedAssignments"]
            if compact:
                data["remainingAssignmentCount"] = len(plan.assignments) - len(finished)
                data["unassignedRangeCount"] = len(plan.unprocessed)
            else:
                refs = list(plan.unprocessed)
                refs.extend(ref for i, a in enumerate(plan.assignments) if i not in finished for ref in a.slices)
                data["unprocessedRanges"] = [{"artifactId": r.artifact_id, "rangeId": r.range_id,
                    "startByte": r.start_byte, "endByte": r.end_byte, "digest": r.digest} for r in refs]
        if compact and "unprocessedRanges" in data:
            data["unprocessedRangeCount"] = len(data.pop("unprocessedRanges"))
        result["data"] = data
        return result

    def _run_rtl_task(self, job_id):
        try:
            with self.task_lock:
                job = self.task_jobs.get(job_id)
                if not job:
                    self.task_slots.release()
                    return
                model, task, plan = job["_model"], job["_task"], job["_plan"]
                job["state"], job["message"] = "running", "割当範囲を処理しています"
                previous = job.get("data") or {}
                proposals = list(previous.get("proposals", []))
                unresolved = {item["requirementId"]: item for item in previous.get("unresolved", [])}
                searched = set(previous.get("searchedArtifactIds", []))
                finished = job["_finishedAssignments"].copy()
                # Preserve previews from checkpoints written before result paging.
                if previous and not previous.get("resultStoreVersion"):
                    self.rtl_results.put(job_id, [(-1, {"proposals": proposals,
                                                       "unresolved": list(unresolved.values())})])
                self._persist_rtl_job_locked(job)
        except Exception:
            with self.task_lock:
                current = self.task_jobs.get(job_id)
                if current:
                    current.update(state="failed", message="checkpointを更新できず実行を停止しました",
                                   diagnostics=["task checkpoint write failed"])
            self.task_slots.release()
            return
        failed = array('I' if len(plan.assignments) < 2**32 else 'Q')
        def mark_failed(index):
            # Results are consumed in plan order. A truncated result can hit
            # both limits, so keep its assignment only once.
            if not failed or failed[-1] != index:
                failed.append(index)
        def failed_ranges():
            return (ref for index in failed for ref in plan.assignments[index].slices)
        diagnostics = list(plan.diagnostics)
        transport_failures = 0
        checkpoint_completed = 0
        checkpoint_time = time.monotonic()
        budget_stopped = threading.Event()

        def cancelled():
            with self.task_lock:
                current = self.task_jobs.get(job_id)
                return current is None or current["_cancelRequested"]

        def execute_one(index, assignment):
            with source_range_reader(model.sources, root=model.root) as read_range:
                adapter = self._snapshot_task_adapter(assignment.provider_id, task.snapshot_id)
                with self.provider_execution(assignment.provider_id, cancelled):
                    self._require_current_task_snapshot(task.snapshot_id)
                    try:
                        return task_router.execute_assignment(
                            model, task, plan, assignment, read_range, adapter,
                            external_send_enabled=self.external_send_enabled, cancelled=cancelled)
                    except TaskBudgetExhausted:
                        budget_stopped.set()
                        raise

        try:
            capacities = self.planned_provider_capacities(plan)
            parallelism = max(1, min(MAX_PROVIDER_PARALLELISM_PER_JOB, sum(capacities.values())))
            with ThreadPoolExecutor(max_workers=parallelism, thread_name_prefix="sael-provider") as pool:
                # Keep positions only in provider queues. A separate iterator
                # preserves commit order without another full pending array.
                position_type = 'I' if len(plan.assignments) < 2**32 else 'Q'
                pending = (index for index in range(len(plan.assignments)) if index not in finished)
                # Index pending positions by provider so a long run for one
                # model cannot hide other models beyond the lookahead window.
                queues, cursors = {}, {}
                for index in range(len(plan.assignments)):
                    if index in finished:
                        continue
                    provider = plan.assignments[index].provider_id
                    if provider not in queues:
                        queues[provider] = array(position_type)
                        cursors[provider] = 0
                    queues[provider].append(index)
                # Bound submitted and buffered replies while retaining the
                # original order for checkpoint commits.
                limit = parallelism
                head = next(pending, None)
                outstanding = 0
                futures, ready, active = {}, {}, {}
                while head is not None:
                    with self.task_lock:
                        if not self.task_jobs[job_id]["_cancelRequested"] and not budget_stopped.is_set():
                            while len(futures) < limit:
                                eligible = []
                                for provider, queue in queues.items():
                                    cursor = cursors[provider]
                                    if cursor >= len(queue) or active.get(provider, 0) >= capacities.get(provider, 1):
                                        continue
                                    index = queue[cursor]
                                    # Always admit the earliest unsubmitted
                                    # range, even when later replies fill the buffer.
                                    if outstanding < 2 * limit or index == head:
                                        eligible.append((index, provider))
                                if not eligible:
                                    break
                                index, provider = min(eligible)
                                cursors[provider] += 1
                                assignment = plan.assignments[index]
                                active[provider] = active.get(provider, 0) + 1
                                outstanding += 1
                                futures[pool.submit(execute_one, index, assignment)] = index
                    draining = not futures
                    if draining and not ready:
                        break
                    done = set() if draining else wait(futures, return_when=FIRST_COMPLETED)[0]
                    for future in done:
                        index = futures.pop(future)
                        provider = plan.assignments[index].provider_id
                        active[provider] -= 1
                        try:
                            ready[index] = future.result()
                        except source_index.IndexCancelled:
                            ready[index] = False
                        except Exception:
                            # Never include provider credentials or prompts in diagnostics.
                            ready[index] = None
                    if head not in ready and not draining:
                        continue

                    completed, stored = [], []
                    while head is not None and (head in ready or draining and ready):
                        index = head
                        head = next(pending, None)
                        if index not in ready:
                            # Cancellation can leave an earlier assignment unsubmitted.
                            # Keep later validated replies and retain this gap for resume.
                            mark_failed(index)
                            continue
                        outstanding -= 1
                        assignment = plan.assignments[index]
                        result = ready.pop(index)
                        if result is False:
                            mark_failed(index)
                            continue
                        if result is None:
                            mark_failed(index)
                            transport_failures += 1
                            if transport_failures <= 100:
                                diagnostics.append(f"assignment {index + 1} failed validation or transport")
                            continue
                        stored.append((index, result))
                        proposals.extend(result["proposals"][:max(0, 500 - len(proposals))])
                        for item in result["unresolved"]:
                            key = item["requirementId"]
                            if key in unresolved:
                                continue
                            if len(unresolved) >= 500:
                                break
                            unresolved[key] = item
                        searched.update(result["searchedArtifactIds"])
                        completed.append(index)
                    # Persist validated results before advancing the checkpoint.
                    # Replaying an assignment after a crash replaces its rows.
                    if stored:
                        self.rtl_results.put(job_id, stored)
                    partial_data = {"taskId": task.task_id, "snapshotId": task.snapshot_id,
                        "profileId": task.profile_id, "status": "in_progress",
                        "resultStoreVersion": 1,
                        "proposals": list(proposals), "unresolved": list(unresolved.values()),
                        "searchedArtifactIds": sorted(searched), "diagnostics": list(diagnostics)}
                    with self.task_lock:
                        current = self.task_jobs.get(job_id)
                        if current:
                            current.pop("_unprocessedRefs", None)
                            current["_finishedAssignments"].update(completed)
                            current["completedUnits"] += len(completed)
                            current.update(data=partial_data, message="途中候補を確認できます")
                            checkpoint_completed += len(completed)
                            now = time.monotonic()
                            if rtl_checkpoint_due(checkpoint_completed, now - checkpoint_time):
                                self._persist_rtl_job_locked(current)
                                checkpoint_completed = 0
                                checkpoint_time = now
            # Provider batches may contain non-contiguous source ranges.
            if transport_failures > 100:
                diagnostics.append(f"{transport_failures - 100} additional assignments failed validation or transport")
            # Restore task order for the final candidate list without building
            # an index for every range in a large task.
            order_rtl_proposals(proposals, task.slices, task=task)
            with self.task_lock:
                canceled = self.task_jobs[job_id]["_cancelRequested"] or budget_stopped.is_set()
                stale = self.task_jobs[job_id].get("_staleRequested", False)
            if canceled:
                if budget_stopped.is_set():
                    diagnostics.append("provider dispatch budget exhausted or unknown; create a new task to continue")
                # Failed assignments are already represented by failed, including
                # truncated ranges. Only append the untouched suffix once.
                remaining = tuple(dict.fromkeys(chain(plan.unprocessed, failed_ranges(),
                    (ref for index in chain(() if head is None else (head,), pending)
                     for ref in plan.assignments[index].slices))))
                data = {"taskId": task.task_id, "snapshotId": task.snapshot_id,
                    "profileId": task.profile_id, "status": "canceled", "proposals": proposals,
                    "resultStoreVersion": 1,
                    "unresolved": list(unresolved.values()), "searchedArtifactIds": sorted(searched),
                    "diagnostics": diagnostics}
                with self.task_lock:
                    self.task_jobs[job_id]["_unprocessedRefs"] = remaining
                    self.task_jobs[job_id].update(state="stale" if stale else "canceled",
                        message="snapshotが変わりました。最新版で新しいタスクを作成してください" if stale else
                            "呼出し上限に達しました。未処理範囲を保持しています" if budget_stopped.is_set() else
                            "キャンセルしました。途中候補を確認して再開できます。",
                        data=data, diagnostics=diagnostics)
                    self._persist_rtl_job_locked(self.task_jobs[job_id])
                return
            status = ("incomplete_search" if failed or plan.status == "incomplete_search" else
                      "needs_input" if plan.status == "needs_input" or not proposals else "proposed")
            data = {"taskId": task.task_id, "snapshotId": task.snapshot_id,
                    "profileId": task.profile_id, "status": status, "resultStoreVersion": 1,
                    "proposals": proposals[:500], "unresolved": list(unresolved.values())[:500],
                    "searchedArtifactIds": sorted(searched),
                    "diagnostics": diagnostics}
            with self.task_lock:
                current = self.task_jobs.get(job_id)
                if current:
                    current["_unprocessedRefs"] = tuple(chain(plan.unprocessed, failed_ranges()))
                    current.update(state="completed", message="処理結果を確認できます",
                                   data=data, diagnostics=diagnostics)
                    self._persist_rtl_job_locked(current)
        except Exception:
            with self.task_lock:
                current = self.task_jobs.get(job_id)
                if current:
                    current.pop("_unprocessedRefs", None)
                    current.update(state="failed", message="task execution failed; inspect diagnostics",
                                   data=None, diagnostics=["task execution failed before result validation"])
                    self._persist_rtl_job_locked(current)
        finally:
            self.task_slots.release()

    def task_job(self, job_id, snapshot_id, compact=False):
        with self.task_lock:
            job = self.task_jobs.get(job_id)
            if not job or job["snapshotId"] != snapshot_id:
                raise Changed("task job is unavailable for this snapshot")
            if self.versions and self.versions[0].snapshot_id != snapshot_id:
                if job["state"] in {"queued", "running"}:
                    job["_cancelRequested"] = True
                    job["_staleRequested"] = True
                if job["state"] != "stale":
                    job["state"] = "stale"
                    job["message"] = "snapshotが変わりました。最新版で新しいタスクを作成してください"
                    if "_task" in job:
                        job["_staleRequested"] = True
                        self._persist_rtl_job_locked(job)
                if job["state"] == "stale":
                    result = self._public_task_job(job, compact)
                    result.update(state="stale", message="snapshotが変わりました。最新版で新しいタスクを作成してください")
                    return result
            return self._public_task_job(job, compact)

    @staticmethod
    def _task_wire_version(job):
        previous = job.get("_wireObjects")
        if previous is None or previous[0] is not job.get("data") or previous[1] is not job.get("diagnostics"):
            job["_wireObjects"] = (job.get("data"), job.get("diagnostics"))
            job["_wireVersion"] = job.get("_wireVersion", 0) + 1
        return job["_wireVersion"]

    def rtl_job_progress(self, job_id, snapshot_id):
        with self.task_lock:
            # Progress polling needs only the persisted summary. Keep the large
            # plan compressed until an operation actually needs its contents.
            try:
                pending = OrderedDict.__getitem__(self.task_jobs, job_id)
            except KeyError:
                raise Changed("task job is unavailable for this snapshot") from None
            if pending["snapshotId"] != snapshot_id:
                raise Changed("task job is unavailable for this snapshot")
            if (pending.get("_restorePending")
                    and (not self.versions or self.versions[0].snapshot_id == snapshot_id)):
                result = {k: pending[k] for k in ("jobId", "taskId", "snapshotId", "profileId", "state",
                    "message", "completedUnits", "totalUnits")}
                if result["state"] == "canceled":
                    result["message"] = "再起動前のcheckpointから再開できます"
                return dict(result, version=1)
            result = self.task_job(job_id, snapshot_id, compact=True)
            job = self.task_jobs[job_id]
            return {**{k: result[k] for k in ("jobId", "taskId", "snapshotId", "profileId", "state",
                "message", "completedUnits", "totalUnits")}, "version": self._task_wire_version(job)}

    def compact_rtl_job_wire(self, job_id, snapshot_id):
        with self.task_lock:
            result = self.task_job(job_id, snapshot_id, compact=True)
            job = self.task_jobs[job_id]
            key = (job_id, snapshot_id, result["state"], result["message"],
                   result["completedUnits"], result["totalUnits"],
                   self._task_wire_version(job))
        return self.task_wire_cache.get(key, lambda: encode(dict(
            snapshotId=result["snapshotId"], profileId=result["profileId"],
            data=result, diagnostics=[], nextCursor=None)))


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()


class CheckedConnection(sqlite3.Connection):
    def execute(self, sql, parameters=()):
        security_confidentiality.check_sql(sql, parameters)
        return super().execute(sql, parameters)


def connect_cache(path):
    return sqlite3.connect(path, timeout=15, factory=CheckedConnection)


def redacted_export(payload, token):
    """Serialize an export response with the session token and secret-shaped values removed."""
    return encode(security_confidentiality.redact_value(payload, (token,) if token else ()))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        state = getattr(self.server, "state", None)
        message = security_confidentiality.redact(format % args, (state.token,) if state else ())
        sys.stderr.write("%s - - [%s] %s\n" % (self.address_string(), self.log_date_time_string(), message))

    def open_source(self, source):
        return security_confidentiality.open_under([self.state.project], source.path)

    def log_request(self, code="-", size="-"):
        # Status polling is continuous. Avoid unbounded routine logs and never
        # include query strings, which can contain search text or source paths.
        if str(code).isdigit() and int(code) < 400:
            return
        self.log_message("HTTP %s %s", getattr(self, "command", "?"), code)

    def authorize(self, write=False):
        for name in ("Host", "Origin", "X-SAEL-Session", "X-SAEL-Confirm", "Sec-Fetch-Site"):
            if len(self.headers.get_all(name, [])) > 1:
                self.error(400, "Ambiguous request headers")
                return False
        host = self.headers.get("Host")
        origin = self.headers.get("Origin")
        # Switching registered projects navigates between loopback ports. Allow
        # only the top-level HTML entry point for that same-site navigation.
        project_navigation = (not write and self.command == "GET" and urlsplit(self.path).path == "/"
                              and self.headers.get("Sec-Fetch-Site") == "same-site"
                              and self.headers.get("Sec-Fetch-Mode") == "navigate"
                              and self.headers.get("Sec-Fetch-Dest") == "document" and not origin)
        if not security_confidentiality.host_origin_allowed(
                host, origin, self.server.server_port, write=write, navigation=project_navigation,
                fetch_site=self.headers.get("Sec-Fetch-Site", "none")):
            self.error(403, "Local origin required")
            return False
        with INIT:
            if not hasattr(self.server, "state"):
                self.server.state = State(self.server)
        self.state = self.server.state
        if security_confidentiality.sensitive_url(self.path, self.state.token):
            self.error(400, "Credentials are forbidden in URLs")
            return False
        if self.path.startswith("/api/v1/") and not security_confidentiality.session_valid(
                self.headers.get("X-SAEL-Session", ""), self.state.token):
            self.error(401, "Invalid session")
            return False
        return True

    def error(self, status, message):
        if self.command == "POST" and not getattr(self, "_body_read", False):
            # Drain an already-arriving bounded body briefly. Closing with
            # unread bytes can reset Windows TCP connections before the
            # client receives the rejection. Slow clients get a fixed deadline.
            self.close_connection = True
            lengths = self.headers.get_all("Content-Length", [])
            if (len(lengths) == 1 and re.fullmatch(r"[0-9]{1,10}", lengths[0])
                    and not self.headers.get_all("Transfer-Encoding", [])):
                remaining = int(lengths[0])
                if 0 < remaining <= 2**20:
                    previous_timeout = self.connection.gettimeout()
                    deadline = time.monotonic() + 0.25
                    try:
                        while remaining and time.monotonic() < deadline:
                            self.connection.settimeout(max(0.001, deadline - time.monotonic()))
                            chunk = self.rfile.read1(min(remaining, 65536))
                            if not chunk:
                                break
                            remaining -= len(chunk)
                    except OSError:
                        pass
                    finally:
                        self.connection.settimeout(previous_timeout)
        state = getattr(self, "state", None)
        token = getattr(state, "token", None)
        message = security_confidentiality.redact(message, (token,) if token else ())
        self.send(encode(dict(code=f"HTTP_{status}",message=message,diagnosticId=secrets.token_hex(8),
                              retryable=status == 409,details={})),status)

    def send(self, data, status=200, mime="application/json", asset=None, compressed_data=None, server_timing=None,
             attachment=None):
        accepts_gzip = False
        for part in self.headers.get("Accept-Encoding", "").split(","):
            fields = part.strip().split(";")
            if fields[0].strip().lower() != "gzip":
                continue
            quality = 1.0
            for field in fields[1:]:
                name, separator, value = field.strip().partition("=")
                if separator and name.strip().lower() == "q":
                    try:
                        quality = float(value.strip())
                    except ValueError:
                        quality = 0.0
            accepts_gzip = quality > 0
            break
        compressed = accepts_gzip and len(data) >= 16 * 1024
        if compressed:
            data = (compressed_data if compressed_data is not None else
                    asset.compressed if asset and asset.compressed else gzip.compress(data, compresslevel=1, mtime=0))
        self.send_response(status)
        self.send_header("Content-Type", mime if mime in ("application/pdf", "application/octet-stream", "image/png")
                         else mime + "; charset=utf-8")
        if attachment:
            self.send_header("Content-Disposition", 'attachment; filename="' + attachment + '"')
        if server_timing:
            self.send_header("Server-Timing", server_timing)
        self.send_header("Cache-Control", "no-cache" if asset else "no-store")
        if asset:
            self.send_header("ETag", asset.etag)
        self.send_header("Vary", "Accept-Encoding")
        if compressed:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy", security_confidentiality.CSP)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._response_started = False
        try:
            if self.authorize():
                self.respond()
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            return
        except WireBusy:
            self.error(503, "Response build queue is full; retry later")
        except (Changed, OSError):
            self.error(409,"Source changed or unavailable")
        except ValueError as exc:
            self.error(422,str(exc))
        except Exception:
            self.internal_error()

    def send_response(self, *args, **kwargs):
        self._response_started = True
        super().send_response(*args, **kwargs)

    def internal_error(self):
        """Last resort: an uncaught bug must reach the client as the documented 500 Error body, not a dropped socket.
        The log records the exception type only; the body carries a diagnosticId."""
        # Exception messages and tracebacks can contain source text or credentials.
        error_type = type(sys.exc_info()[1]).__name__
        self.log_message("Internal error (%s)", error_type)
        if getattr(self, "_response_started", False):
            self.close_connection = True      # a partial response cannot be amended
            return
        try:
            self.error(500, "Internal error")
        except Exception:
            self.close_connection = True

    def respond(self):
        static_path = urlsplit(self.path).path
        if static_path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if static_path == "/api/v1/verification-equivalence-view":
            from sael.verification import equivalence_workbench
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=6)
            params = dict(pairs)
            model = self.state.versions[0] if self.state.versions else None
            if not model or params.get("snapshot") != model.snapshot_id:
                return self.error(409, "Reload the snapshot")
            offset = params.get("offset", "0")
            if (len(params) != len(pairs) or set(params) - {"snapshot", "left", "right", "search", "offset"}
                    or not offset.isdecimal() or len(offset) > 9 or len(params.get("search", "")) > 200):
                return self.error(400, "Invalid comparison request")
            try:
                data = equivalence_workbench.page(model, left=params.get("left") or None,
                                                  right=params.get("right") or None,
                                                  search=params.get("search", ""), offset=int(offset))
            except ValueError as error:
                return self.error(400, str(error))
            return self.send(encode(dict(snapshotId=model.snapshot_id, profileId=model.profile, data=data)))
        if static_path == "/api/v1/ai-generation-view":
            import sael.ai.ai_generation_view as ai_generation_view
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=3)
            params = dict(pairs)
            model = self.state.versions[0] if self.state.versions else None
            if not model or params.get("snapshot") != model.snapshot_id:
                return self.error(409, "Reload the snapshot")
            if len(params) != len(pairs) or set(params) - {"snapshot", "requirement", "offset"} or not params.get("requirement"):
                return self.error(400, "Snapshot and requirement are required")
            offset = params.get("offset", "0")
            if not offset.isdecimal() or len(offset) > 9:
                return self.error(400, "Invalid generation window")
            data = ai_generation_view.page(model, params["requirement"], int(offset))
            return self.send(encode(dict(snapshotId=model.snapshot_id, profileId=model.profile, data=data)))
        if static_path == "/api/v1/review-thread-reanchor":
            import sael.review.review_comment_store as comment_store
            from sael.core.resolver import relocate_from_baseline
            try:
                pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=4)
            except ValueError:
                return self.error(400, "Invalid reanchor query")
            params = dict(pairs)
            current = self.state.versions[0] if self.state.versions else None
            if (not current or len(params) != len(pairs) or set(params) - {"candidate"} != {"snapshot", "thread", "anchor"}
                    or params["snapshot"] != current.snapshot_id or ("candidate" in params and not params["candidate"])):
                return self.error(409, "Reload the snapshot")
            try:
                anchor = comment_store.thread_anchor_binding(self.state.project, current, params["thread"], params["anchor"])
                if not anchor or anchor.get("locator", {}).get("type") != "range":
                    return self.send(encode(dict(status="unknown", candidates=[], reason="Original anchor unavailable")))
                artifact = anchor["artifact"]
                source = current.sources.get(artifact)
                digest = anchor["snapshot"]["contentHash"]
                baseline = self.state.source_for(artifact, digest) or self.state.archive.get_normalized(artifact, digest)
                if baseline is None and source and source.lf_hash == digest:
                    baseline = source
                if not baseline:
                    return self.send(encode(dict(status="unknown", candidates=[], reason="Baseline unavailable")))
                if not self.state.relocation_slots.acquire(blocking=False):
                    return self.error(503, "Relocation busy")
                try:
                    old_span = anchor["snapshot"]["span"]
                    text = baseline.range_text(old_span["startLine"], old_span["startColumn"],
                                               old_span["endLine"], old_span["endColumn"], max_bytes=65536)
                    if (digest not in (baseline.hash, baseline.lf_hash)
                            or hashlib.sha256(text.encode()).hexdigest() != anchor["locator"]["textHash"]):
                        raise ValueError("Baseline does not match the pinned anchor")
                    if params.get("candidate"):
                        candidate = comment_store.current_anchor_binding(current, params["candidate"])
                        candidate_source = current.sources.get(candidate.get("artifact"))
                        if not candidate_source:
                            return self.send(encode(dict(status="unknown", candidates=[], reason="Candidate source unavailable")))
                        span = candidate["snapshot"]["span"]
                        candidate_text = candidate_source.range_text(
                            span["startLine"], span["startColumn"], span["endLine"], span["endColumn"], max_bytes=65536)
                        return self.send(encode(dict(status="candidate", candidateOnly=True, candidates=[],
                            oldSpan=old_span, originalText=text, candidateText=candidate_text,
                            candidateRef=params["candidate"], **comment_store.preview_diff(text, candidate_text))))
                    if not source:
                        return self.send(encode(dict(status="unknown", candidates=[], oldSpan=old_span,
                                                     originalText=text, reason="Current source unavailable")))
                    result = relocate_from_baseline(source, anchor, baseline)
                    for span in result["candidates"]:
                        span["registeredAnchors"] = [aid for aid, candidate in current.anchor_spans.items()
                            if candidate == {k: v for k, v in span.items() if k != "registeredAnchors"}
                            and current.records[aid].get("artifact") == artifact]
                    return self.send(encode(dict(result, oldSpan=old_span, originalText=text, artifactId=artifact)))
                finally:
                    self.state.relocation_slots.release()
            except (ValueError, KeyError, OSError, source_index.Changed) as exc:
                return self.error(409, str(exc))
        if static_path == "/api/v1/review-threads":
            import sael.review.review_comment_store as review_comment_store
            try:
                pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=6)
            except ValueError:
                return self.error(400, "Invalid thread query")
            params = dict(pairs)
            current = self.state.versions[0] if self.state.versions else None
            if (not current or params.get("snapshot") != current.snapshot_id or len(params) != len(pairs)
                    or set(params) - {"snapshot", "anchor", "target", "offset", "limit", "status"}):
                return self.error(409, "Reload the snapshot")
            try:
                offset, limit = params.get("offset", "0"), params.get("limit", "1000")
                if not re.fullmatch(r"0|[1-9][0-9]{0,8}", offset) or not re.fullmatch(r"[1-9][0-9]{0,3}", limit):
                    raise ValueError("Invalid thread page")
                page = review_comment_store.thread_page(self.state.project, current, params.get("anchor"),
                    params.get("target"), int(offset), int(limit), params.get("status"))
            except ValueError:
                return self.error(400, "Invalid thread page")
            return self.send(encode(dict(snapshotId=current.snapshot_id, profileId=current.profile, **page)))
        if static_path == "/api/v1/run-queue":
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=5)
            params = dict(pairs)
            if (len(params) != len(pairs) or set(params) - {"snapshot", "task", "offset", "limit", "state", "locate"}
                    or params.get("locate", "0") not in ("0", "1")):
                return self.error(400, "Invalid queue query")
            if (not self.state.versions or params.get("snapshot") != self.state.versions[0].snapshot_id
                    or not params.get("task")):
                return self.error(409, "Reload the snapshot")
            import sael.verification.run_workbench as run_workbench
            try:
                data = run_workbench.queue_page(self.state.project, params["snapshot"],
                    self.state.versions[0].profile, params["task"], int(params.get("offset", "0")),
                    int(params.get("limit", "50")), params.get("state") or None, params.get("locate") == "1")
            except (KeyError, ValueError, OSError) as exc:
                return self.error(409, str(exc))
            return self.send(encode(dict(snapshotId=params["snapshot"], data=data)))
        if static_path == "/api/v1/run-workbench":
            pairs = parse_qsl(urlsplit(self.path).query, max_num_fields=8)
            params = dict(pairs)
            if (len(params) != len(pairs) or set(params) - {"snapshot", "task", "package", "section", "offset", "limit", "cursor", "before"} or not self.state.versions or
                    params.get("snapshot") != self.state.versions[0].snapshot_id or not params.get("task")):
                return self.error(409, "Reload the snapshot")
            import sael.verification.run_workbench as run_workbench
            try:
                args = (self.state.project, params["snapshot"], self.state.versions[0].profile, params["task"])
                if params.get("cursor", "0") not in ("0", "1") or ("before" in params and params.get("cursor") != "1"):
                    raise ValueError("Invalid cursor")
                if "section" in params:
                    if "package" in params:
                        raise ValueError("Conflicting detail request")
                    data = run_workbench.detail_page(*args, params["section"], int(params.get("offset", "0")),
                                                     int(params.get("limit", "100")), cursor=params.get("cursor") == "1",
                                                     before=int(params["before"]) if "before" in params else None)
                else:
                    if "cursor" in params or "before" in params:
                        raise ValueError("Cursor requires event section")
                    fn = run_workbench.package if params.get("package") == "1" else run_workbench.page
                    data = fn(*args)
            except (KeyError, ValueError, OSError) as exc:
                return self.error(409, str(exc))
            return self.send(encode(dict(snapshotId=params["snapshot"], data=data)))
        if static_path == "/api/v1/planner-workbench":
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=5)
            params = dict(pairs)
            if len(params) != len(pairs) or set(params) - {"snapshot", "offset", "limit", "task", "status"}:
                return self.error(400, "Invalid planner query")
            if not self.state.versions or params.get("snapshot") != self.state.versions[0].snapshot_id:
                return self.error(409, "Reload the snapshot")
            import sael.core.planner_workbench as planner_workbench
            try:
                data = planner_workbench.workbench_page(self.state.project, params["snapshot"], self.state.versions[0].profile,
                    int(params.get("offset", "0")), int(params.get("limit", "50")), params.get("task"), params.get("status"))
            except KeyError:
                return self.error(404, "Task unavailable")
            except ValueError as exc:
                return self.error(400, str(exc))
            return self.send(encode(dict(snapshotId=params["snapshot"], data=data)))
        if static_path == "/api/v1/origin-workbench":
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=7)
            params = dict(pairs)
            if len(params) != len(pairs) or set(params) - {"snapshot", "scope", "record", "offset", "limit", "category"}:
                return self.error(400, "Invalid origin query")
            if not self.state.versions or params.get("snapshot") != self.state.versions[0].snapshot_id:
                return self.error(409, "Reload the snapshot")
            import sael.core.origin_workbench as origin_workbench
            try:
                data = origin_workbench.page(self.state.project, params["snapshot"], self.state.versions[0].profile,
                    params.get("scope"), params.get("record"), int(params.get("offset", "0")),
                    int(params.get("limit", "50")), params.get("category"))
            except KeyError:
                return self.error(404, "Origin scope unavailable")
            except ValueError as exc:
                return self.error(400, str(exc))
            return self.send(encode(dict(snapshotId=params["snapshot"], data=data)))
        if static_path == "/api/v1/atomic-workbench":
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=3)
            params = dict(pairs)
            if len(params) != len(pairs) or set(params) - {"snapshot", "run", "scope"}:
                return self.error(400, "Invalid atomic query")
            if not self.state.versions or params.get("snapshot") != self.state.versions[0].snapshot_id:
                return self.error(409, "Reload the snapshot")
            import sael.core.atomic_workbench as atomic_workbench
            try:
                data = atomic_workbench.workbench_page(self.state.project, params["snapshot"],
                    self.state.versions[0].profile, int(params["run"]) if "run" in params else None, params.get("scope"))
            except KeyError:
                return self.error(404, "Atomic run unavailable")
            except ValueError:
                return self.error(400, "Invalid atomic query")
            return self.send(encode(dict(snapshotId=params["snapshot"], data=data)))
        if static_path == "/api/v1/scoped-interface-compare":
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=3)
            params = dict(pairs)
            if len(params) != len(pairs) or set(params) != {"snapshot", "producer", "consumer"}:
                return self.error(400, "Invalid comparison query")
            if not self.state.versions or params["snapshot"] != self.state.versions[0].snapshot_id:
                return self.error(409, "Reload the snapshot")
            from sael.core.scoped_interface_compare import compare
            try:
                data = compare(self.state.project, params["producer"], params["consumer"])
            except (ValueError, OSError, TypeError, KeyError):
                return self.error(400, "Invalid or unavailable local endpoint documents")
            return self.send(encode(dict(snapshotId=params["snapshot"], data=data)))
        if static_path == "/api/v1/ip-perspective-workbench":
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=7)
            params = dict(pairs)
            if len(params) != len(pairs) or set(params) - {"snapshot", "scope", "ipScope", "offset", "limit", "pack", "unassignedOffset"}:
                return self.error(400, "Invalid IP perspective query")
            if not self.state.versions or params.get("snapshot") != self.state.versions[0].snapshot_id:
                return self.error(409, "Reload the snapshot")
            import sael.core.ip_perspective_view as ip_perspective_view
            try:
                data = ip_perspective_view.workbench_page(self.state.project, params["snapshot"],
                    self.state.versions[0].profile, params.get("scope"), params.get("ipScope"),
                    int(params.get("offset", "0")), int(params.get("limit", "50")), params.get("pack"),
                    int(params.get("unassignedOffset", "0")))
            except KeyError:
                return self.error(404, "IP scope unavailable")
            except ValueError:
                return self.error(400, "Invalid IP scope manifest or query")
            return self.send(encode(dict(snapshotId=params["snapshot"], data=data)))
        if static_path == "/api/v1/perspective-workbench":
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=8)
            params = dict(pairs)
            if len(params) != len(pairs) or set(params) - {"snapshot", "scope", "offset", "limit", "perspective", "chapter", "ip", "state"}:
                return self.error(400, "Invalid perspective query")
            if not self.state.versions or params.get("snapshot") != self.state.versions[0].snapshot_id:
                return self.error(409, "Reload the snapshot")
            import sael.core.perspective_workbench as perspective_workbench
            try:
                data = perspective_workbench.workbench_page(self.state.project, params["snapshot"],
                    self.state.versions[0].profile, params.get("scope"), int(params.get("offset", "0")),
                    int(params.get("limit", "50")), params.get("perspective"), params.get("chapter"),
                    params.get("ip"), params.get("state"))
            except KeyError:
                return self.error(404, "Perspective scope unavailable")
            except ValueError:
                return self.error(400, "Invalid perspective query")
            return self.send(encode(dict(snapshotId=params["snapshot"], data=data)))
        if static_path in {"/api/v1/source-coverage-map", "/api/v1/source-coverage-pdf"}:
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=15)
            params = dict(pairs)
            if len(params) != len(pairs) or set(params) - {"snapshot", "scope", "map", "source", "layer", "state", "offset", "limit", "entry", "preview", "locate", "obligations", "catalog", "docQuery", "docOffset", "docLimit"} or params.get("catalog", "1") not in ("0", "1", "only"):
                return self.error(400, "Invalid source map query")
            if not self.state.versions or params.get("snapshot") != self.state.versions[0].snapshot_id:
                return self.error(409, "Reload the snapshot")
            import sael.source.readonly_scope_cache as readonly_scope_cache
            import sael.source.source_map_projection as source_map_projection
            try:
                if static_path.endswith("-pdf") and (set(params) != {"snapshot", "scope", "map", "entry"}):
                    return self.error(400, "Invalid source PDF query")
                scopes, scope = readonly_scope_cache.current_scope(self.state.project, params["snapshot"],
                    self.state.versions[0].profile, params.get("scope"))
                if static_path.endswith("-pdf"):
                    if scope is None:
                        return self.error(404, "Source scope unavailable")
                    data = source_map_projection.original_pdf(self.state.project, scope, params["map"], params["entry"])
                    return self.send(data, mime="application/pdf")
                if scope is None:
                    data = dict(scopes=scopes)
                elif "preview" in params:
                    data = source_map_projection.pdf_preview(self.state.project, scope, params.get("map"), params["preview"])
                elif "locate" in params:
                    data = source_map_projection.locate(scope, params["locate"], int(params.get("limit", "50")),
                                                        int(params.get("offset", "0")), params.get("map"))
                elif "obligations" in params:
                    data = source_map_projection.obligations(self.state.project, scope, params.get("map"), params["obligations"])
                elif "entry" in params:
                    data = source_map_projection.original_window(self.state.project, scope, params.get("map"), params["entry"])
                elif params.get("catalog") == "only":
                    data = source_map_projection.document_catalog(scope, params.get("map"), params.get("docQuery", ""),
                        int(params.get("docOffset", "0")), int(params.get("docLimit", "100")))
                else:
                    data = source_map_projection.page(scope, params.get("map"), params.get("source"),
                        params.get("layer", "L02"), params.get("state"), int(params.get("offset", "0")),
                        int(params.get("limit", "50")), params.get("catalog", "1") == "1" and "docLimit" not in params)
                    if params.get("catalog", "1") == "1" and "docLimit" in params:
                        data.update(source_map_projection.document_catalog(scope, data["mapSnapshotId"],
                            params.get("docQuery", ""), int(params.get("docOffset", "0")), int(params["docLimit"])))
                        data["layers"] = [dict(id=f"L{i:02}", name=n) for i, n in enumerate(source_map_projection.LAYERS, 1)]
            except RuntimeError:
                return self.error(503, "PDF renderer is busy")
            except KeyError:
                return self.error(404, "Source map scope unavailable")
            except (ValueError, OSError):
                return self.error(409, "Source map changed or unavailable")
            return self.send(encode(dict(snapshotId=params["snapshot"], data=data)))
        if static_path == "/api/v1/coverage-dashboard":
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=9)
            params = dict(pairs)
            if len(params) != len(pairs) or set(params) - {"snapshot", "scope", "mode", "sid", "offset", "limit", "view", "group", "document", "dimension", "value"}:
                return self.error(400, "Invalid dashboard query")
            if not self.state.versions or params.get("snapshot") != self.state.versions[0].snapshot_id:
                return self.error(409, "Reload the snapshot")
            import sael.source.readonly_scope_cache as readonly_scope_cache
            import sael.verification.coverage_dashboard as coverage_dashboard
            try:
                scopes, scope = readonly_scope_cache.current_scope(self.state.project, params["snapshot"],
                    self.state.versions[0].profile, params.get("scope"))
                mode = params.get("mode", "overview")
                if scope is None:
                    data = dict(scopes=scopes)
                elif mode == "overview":
                    data = coverage_dashboard.overview(self.state.project, scope)
                elif mode == "matrix":
                    data = coverage_dashboard.matrix(self.state.project, scope, params["sid"],
                        int(params.get("offset", "0")), int(params.get("limit", "50")))
                elif mode == "page":
                    data = coverage_dashboard.page(self.state.project, scope, params["sid"], params.get("view", "remaining"),
                        int(params.get("offset", "0")), int(params.get("limit", "50")), params.get("group"), params.get("document"),
                        params.get("dimension"), params.get("value"))
                elif mode == "gates":
                    data = coverage_dashboard.gates(self.state.project, scope)
                elif mode == "quality":
                    data = coverage_dashboard.quality_reports(self.state.project, scope)
                else:
                    return self.error(400, "Invalid dashboard mode")
            except KeyError:
                return self.error(404, "Dashboard scope or snapshot unavailable")
            except (ValueError, OSError):
                return self.error(409, "Dashboard data unavailable or changed")
            return self.send(encode(dict(snapshotId=params["snapshot"], data=data)))
        if static_path == "/api/v1/source-identity-group":
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=5)
            params = dict(pairs)
            if (len(pairs) != len(params) or set(params) != {"snapshot", "document", "revision", "manifest", "occurrence"}
                    or any(not v or len(v) > 200 for v in params.values())
                    or not re.fullmatch(r"[0-9a-f]{64}", params["manifest"])):
                return self.error(400, "Invalid source group query")
            if not self.state.versions or params["snapshot"] != self.state.versions[0].snapshot_id:
                return self.error(409, "Reload the snapshot")
            import sael.source.source_identity_view as source_identity_view
            from sael.source.source_identity import Conflict
            try:
                data = source_identity_view.group_page(self.state.project, params["document"],
                    (params["revision"], params["manifest"]), params["occurrence"])
            except (Conflict, FileNotFoundError, OSError):
                return self.error(409, "Source group unavailable; re-preview")
            return self.send(encode(dict(snapshotId=params["snapshot"], data=data)))
        if static_path == "/api/v1/source-identity":
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=12)
            params = dict(pairs)
            allowed = {"snapshot", "document", "oldRevision", "oldManifest", "newRevision", "newManifest", "side", "after", "limit", "relation", "catalog", "query", "docAfter", "listDocument", "edgeOccurrence", "edgeAfter"}
            if len(params) != len(pairs) or set(params) - allowed:
                return self.error(400, "Invalid source identity query")
            if not self.state.versions or params.get("snapshot") != self.state.versions[0].snapshot_id:
                return self.error(409, "Reload the snapshot")
            keys = ("document", "oldRevision", "oldManifest", "newRevision", "newManifest")
            if any(k in params for k in keys) and not all(params.get(k) and len(params[k]) <= 200 for k in keys):
                return self.error(400, "Both source revisions are required")
            if any(not re.fullmatch(r"[0-9a-f]{64}", params[k]) for k in ("oldManifest", "newManifest") if k in params):
                return self.error(400, "Invalid manifest digest")
            import sael.source.source_identity_view as source_identity_view
            try:
                if "edgeOccurrence" in params:
                    if "document" not in params:
                        return self.error(400, "Source revisions required")
                    data = source_identity_view.edge_page(self.state.project, params["document"],
                        (params["oldRevision"], params["oldManifest"]), (params["newRevision"], params["newManifest"]),
                        params.get("side", "new"), params["edgeOccurrence"], int(params.get("edgeAfter", "0")),
                        int(params.get("limit", "50")))
                elif params.get("catalog") == "1":
                    data = source_identity_view.document_page(self.state.project, params.get("query", ""),
                        params.get("docAfter", ""), int(params.get("limit", "50")))
                else:
                    data = source_identity_view.page(self.state.project, params.get("document"),
                    (params["oldRevision"], params["oldManifest"]) if "document" in params else None,
                    (params["newRevision"], params["newManifest"]) if "document" in params else None,
                    params.get("side", "new"), int(params.get("after", "0")), int(params.get("limit", "50")), params.get("relation"),
                    params.get("listDocument"))
            except FileNotFoundError:
                data = dict(available=False, documents=[], next=None) if params.get("catalog") == "1" else dict(available=False, revisions=[], next=None)
            except KeyError:
                return self.error(404, "Source revision unavailable")
            except (ValueError, OverflowError):
                return self.error(400, "Invalid source identity window")
            return self.send(encode(dict(snapshotId=params["snapshot"], data=data)))
        if static_path == "/api/v1/source-coverage":
            try:
                pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=6)
            except ValueError:
                return self.error(400, "Invalid coverage query")
            params = dict(pairs)
            if len(params) != len(pairs) or set(params) - {"snapshot", "scope", "offset", "limit", "source", "documentOffset"}:
                return self.error(400, "Invalid coverage query")
            if not self.state.versions or params.get("snapshot") != self.state.versions[0].snapshot_id:
                return self.error(409, "Reload the snapshot")
            import sael.core.source_coverage_store as source_coverage_store
            try:
                data = source_coverage_store.workbench_page(self.state.project, params["snapshot"],
                    self.state.versions[0].profile, params.get("scope"),
                    int(params.get("offset", "0")), int(params.get("limit", "100")),
                    source_id=params.get("source"), document_offset=int(params.get("documentOffset", "0")))
            except KeyError:
                return self.error(404, "Coverage scope unavailable")
            except ValueError:
                return self.error(400, "Invalid coverage query")
            return self.send(encode(dict(snapshotId=params["snapshot"], data=data)))
        if static_path == "/api/v1/specification-inventory-original":
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=2)
            params = dict(pairs)
            if len(pairs) != 2 or set(params) != {"snapshot", "document"}:
                return self.error(400, "Invalid original query")
            if not self.state.versions or params["snapshot"] != self.state.versions[0].snapshot_id:
                return self.error(409, "Reload the snapshot")
            import sael.core.spec_inventory as spec_inventory
            try:
                data = spec_inventory.original_pdf(self.state.project, params["document"])
            except (KeyError, FileNotFoundError):
                return self.error(404, "Original PDF unavailable")
            except ValueError:
                return self.error(409, "Original PDF changed or unavailable")
            return self.send(data, mime="application/pdf")
        if static_path == "/api/v1/specification-inventory-job":
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=2)
            params = dict(pairs)
            if len(params) != len(pairs) or set(params) - {"snapshot", "job"}:
                return self.error(400, "Invalid inventory job query")
            if not self.state.versions or params.get("snapshot") != self.state.versions[0].snapshot_id:
                return self.error(409, "Reload the snapshot")
            import sael.core.spec_inventory as spec_inventory
            jobs = spec_inventory.INVENTORY_JOBS
            jid = params.get("job") or jobs.active(self.state.project, params["snapshot"])
            try:
                data = jobs.status(jid, self.state.project, params["snapshot"]) if jid else None
            except KeyError:
                return self.error(404, "Unknown inventory job")
            return self.send(encode(dict(snapshotId=params["snapshot"], data=data)))
        if static_path == "/api/v1/specification-inventory":
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=4)
            params = dict(pairs)
            if len(params) != len(pairs) or set(params) - {"snapshot", "document", "offset", "limit"}:
                return self.error(400, "Invalid inventory query")
            if not self.state.versions or params.get("snapshot") != self.state.versions[0].snapshot_id:
                return self.error(409, "Reload the snapshot")
            try:
                import sael.core.spec_inventory as spec_inventory
                data = spec_inventory.inventory_page(self.state.project, params.get("document"),
                                                     int(params.get("offset", "0")), int(params.get("limit", "100")))
            except KeyError:
                return self.error(404, "Unknown inventory document")
            return self.send(encode(dict(snapshotId=params["snapshot"], data=data)))
        elaboration_job = re.fullmatch(r"/api/v1/elaboration/jobs/([A-Z][A-Z0-9_-]*)", static_path)
        if elaboration_job:
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=1)
            if len(pairs) != 1 or pairs[0][0] != "snapshot" or not pairs[0][1]:
                return self.error(400, "snapshot is required")
            return self.send(encode(dict(data=self.state.elaboration_jobs.get(elaboration_job[1], pairs[0][1]))))
        plan_job = re.fullmatch(r"/api/v1/tasks/(rtl|requirements|patterns)/plan-jobs/([A-Z][A-Z0-9_-]*)", static_path)
        if plan_job:
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=1)
            if len(pairs) != 1 or pairs[0][0] != "snapshot" or not pairs[0][1]:
                return self.error(400, "snapshot is required")
            return self.send(encode(dict(data=self.state.rtl_plan_job(plan_job[2], pairs[0][1], kind=plan_job[1]))))
        static_file = resolve_static(static_path)
        if static_file:
            from sael.server.static_assets import assets, matches_etag
            name = static_file
            mime = {".html":"text/html",".css":"text/css",".js":"text/javascript",".mjs":"text/javascript"}[Path(name).suffix]
            asset = assets.get(ROOT / "viewer" / name)
            if matches_etag(self.headers.get("If-None-Match", ""), asset.etag):
                self.send_response(304)
                self.send_header("ETag", asset.etag)
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Vary", "Accept-Encoding")
                self.end_headers()
                return
            return self.send(asset.body, mime=mime, asset=asset)
        if self.path == "/api/snapshot":
            if not self.state.versions:
                job_id = self.state.start_initial_index()
                if self.state.versions:
                    model = self.state.versions[0]
                    return self.send(model.payload, compressed_data=model.payload_gzip)
                return self.send(encode({"jobId": job_id, "state": self.state.index_state,
                    "session": self.state.token}), 202)
            self.state.poll()
            model = self.state.versions[0]
            return self.send(model.payload, compressed_data=model.payload_gzip)
        if self.path in {"/api/status", "/api/v1/status"}:
            self.state.poll()
            latest = self.state.versions
            return self.send(encode(dict(snapshotId=latest[0].snapshot_id if latest else None,
                instanceId=self.state.instance_id,
                indexing=self.state.busy, problem=self.state.problem,
                indexJobId=self.state.index_job_id, indexState=self.state.index_state,
                indexProgress=(self.state.index_jobs.get(self.state.index_job_id) or {}).get("progress"))))
        preview_url = urlsplit(self.path)
        if preview_url.path in {"/api/preview/specs", "/api/preview/spec", "/api/preview/rtls", "/api/preview/rtl"}:
            import sael.source.source_preview as source_preview
            kind = "rtl" if preview_url.path.endswith(("/rtl", "/rtls")) else "spec"
            if preview_url.path in {"/api/preview/specs", "/api/preview/rtls"}:
                pairs = parse_qsl(preview_url.query, keep_blank_values=True, max_num_fields=2)
                params = dict(pairs)
                if len(params) != len(pairs) or set(params) - {"q", "cursor"}:
                    return self.error(400, "Invalid preview search")
                query = params.get("q", "")
                if len(query) > 200 or "\0" in query:
                    return self.error(400, "Invalid preview search")
                return self.send(encode(source_preview.path_page(
                    self.state.project, self.state.profile, kind=kind, query=query, cursor=params.get("cursor"))))
            if preview_url.path in {"/api/preview/spec", "/api/preview/rtl"}:
                pairs = parse_qsl(preview_url.query, keep_blank_values=True, max_num_fields=3)
                params = dict(pairs)
                if (len(pairs) != len(params) or not {"path", "offset"} <= set(params)
                        or set(params) - {"path", "offset", "version"}
                        or ("version" in params and not re.fullmatch(r"[a-f0-9]{64}", params["version"]))
                        or not params["offset"].isdecimal() or len(params["offset"]) > 15):
                    return self.error(400, "Invalid preview parameters")
                return self.send(encode(source_preview.read_spec(
                    self.state.project, self.state.profile, params["path"], int(params["offset"]),
                    params.get("version"), kind=kind)))
            return self.error(400, "Invalid preview parameters")
        versions = self.state.versions
        request_url = urlsplit(self.path)
        if request_url.path == "/api/v1/ai-spec-review":
            from sael.ai import ai_spec_review_workflow
            pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=6)
            params = dict(pairs)
            if (len(params) != len(pairs) or set(params) - {"snapshot", "profile", "plan", "target", "offset", "state"}
                    or not params.get("snapshot") or not params.get("profile")
                    or ("target" in params and not params.get("plan"))
                    or params.get("state", "all") not in ("all", "pending", "running", "done", "failed", "blocked")
                    or not re.fullmatch(r"0|[1-9][0-9]{0,8}", params.get("offset", "0"))):
                return self.error(400, "Invalid AI specification review query")
            model = versions[0] if versions else None
            if not model or (model.snapshot_id, model.profile) != (params["snapshot"], params["profile"]):
                return self.error(409, "Snapshot changed")
            path = model_loader.safe_path(self.state.project, ".sael-workbench/ai-spec-review.sqlite3")
            try:
                result = ai_spec_review_workflow.review_view(model, path, plan_id=params.get("plan") or None,
                    target_id=params.get("target") or None, offset=int(params.get("offset", "0")),
                    queue_state=params.get("state", "all"))
            except (ValueError, OSError, sqlite3.Error):
                return self.error(409, "Specification review is unavailable")
            return self.send(encode(result))
        if request_url.path == "/api/v1/preview-position":
            import sael.source.source_preview as source_preview
            pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=4)
            params = dict(pairs)
            if (len(params) != len(pairs) or set(params) != {"snapshot", "artifact", "offset", "version"}
                    or not re.fullmatch(r"[0-9]{1,15}", params["offset"])
                    or not re.fullmatch(r"[a-f0-9]{64}", params["version"])):
                return self.error(400, "Invalid preview position")
            model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
            source = model.sources.get(params["artifact"]) if model else None
            if source is None:
                return self.error(409, "Snapshot changed")
            try:
                line, column = source_preview.indexed_position(source, int(params["offset"]), params["version"])
            except (source_index.Changed, OSError):
                return self.error(409, "Preview source changed")
            except ValueError:
                return self.error(400, "Invalid preview offset")
            return self.send(encode(dict(line=line, column=column)))
        if request_url.path == "/api/v1/manual-submission-receipt":
            import sael.ai.manual_submission_receipt as receipt
            pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=3)
            params = dict(pairs)
            model = self.state.versions[0] if self.state.versions else None
            if len(params) != len(pairs) or set(params) != {"snapshot", "target", "requestId"}:
                return self.error(400, "Invalid receipt query")
            if not model or model.snapshot_id != params["snapshot"]:
                return self.error(409, "Snapshot changed")
            try:
                result = receipt.read(model, params["target"], params["requestId"])
            except (KeyError, ValueError, OSError) as exc:
                return self.error(409, str(exc))
            return self.send(encode(dict(snapshotId=model.snapshot_id, data=result)))
        if request_url.path == "/api/v1/coverage-resolution-export":
            import sael.verification.coverage_resolution as resolution
            import sael.source.readonly_scope_cache as readonly_scope_cache
            from contextlib import closing
            pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=5)
            params = dict(pairs)
            model = self.state.versions[0] if self.state.versions else None
            if (len(params) != len(pairs) or set(params) - {"snapshot", "scope", "metric", "view", "group"}
                    or not all(params.get(k) for k in ("snapshot", "scope", "metric"))):
                return self.error(400, "Invalid coverage export")
            if not model or model.snapshot_id != params["snapshot"]:
                return self.error(409, "Snapshot changed")
            try:
                _, scope = readonly_scope_cache.current_scope(self.state.project, model.snapshot_id, model.profile, params["scope"])
                with closing(resolution.csv_export(self.state.project, scope, params["metric"],
                        view=params.get("view", "remaining"), group=params.get("group"))) as chunks:
                    first = next(chunks)
                    self.send_response(200)
                    self.send_header("Content-Type", "text/csv; charset=utf-8")
                    self.send_header("Content-Disposition", 'attachment; filename="coverage.csv"')
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(first.encode("utf-8"))
                    for chunk in chunks:
                        self.wfile.write(chunk.encode("utf-8"))
                    self.close_connection = True
                    return
            except (KeyError, ValueError, OSError) as exc:
                if self._response_started:
                    self.close_connection = True
                    return
                return self.error(409, str(exc))
        if request_url.path == "/api/v1/registered-coverage":
            import sael.verification.registered_coverage as coverage
            pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=3)
            params = dict(pairs)
            offset = params.get("offset", "0")
            if (len(params) != len(pairs) or set(params) - {"snapshot", "offset", "gaps"}
                    or not re.fullmatch(r"[0-9]{1,10}", offset) or int(offset) > 10**9
                    or params.get("gaps", "0") not in {"0", "1"}):
                return self.error(400, "Invalid coverage page")
            model = self.state.versions[0] if self.state.versions else None
            if not model or model.snapshot_id != params.get("snapshot"):
                return self.error(409, "Snapshot changed")
            key = model.snapshot_id, model.profile
            with self.state.verification_inventory_lock:
                index = self.state.registered_coverage_indexes.get(key)
                if index is None:
                    index = coverage.build(model)
                    self.state.registered_coverage_indexes[key] = index
                    while len(self.state.registered_coverage_indexes) > 2:
                        self.state.registered_coverage_indexes.popitem(last=False)
            return self.send(encode(dict(snapshotId=model.snapshot_id, profileId=model.profile,
                data=coverage.page(index, int(offset), params.get("gaps") == "1"))))
        if request_url.path == "/api/v1/verification-source-inventory":
            import sael.verification.verification_source_inventory as inventory
            pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=6)
            params = dict(pairs)
            offset = params.get("offset", "0")
            if (len(params) != len(pairs) or set(params) - {"snapshot", "pattern", "offset", "checkpoint", "role", "coverageKind", "coverageView", "obligation"}
                    or ("obligation" in params and set(params) - {"snapshot", "pattern", "offset", "obligation"})
                    or ("coverageView" in params and "coverageKind" not in params)
                    or not re.fullmatch(r"[0-9]{1,10}", offset) or int(offset) > 10**9):
                return self.error(400, "Invalid verification inventory query")
            model = next((m for m in versions if m.snapshot_id == params.get("snapshot")), None)
            if model is None:
                return self.error(409, "Snapshot changed")
            key = model.snapshot_id, model.profile
            with self.state.verification_inventory_lock:
                index = self.state.verification_inventories.get(key)
                if index is None:
                    index = inventory.build_index(model)
                    self.state.verification_inventories[key] = index
                    while len(self.state.verification_inventories) > 2:
                        self.state.verification_inventories.popitem(last=False)
            try:
                if "obligation" in params:
                    data = inventory.checkpoint_page(model, index, params.get("pattern"), params["obligation"], int(offset))
                elif "coverageKind" in params:
                    if "checkpoint" in params or "role" in params:
                        raise ValueError("Conflicting coverage filters")
                    from sael.verification.implementation_coverage_projection import project
                    data = project(model, index, params.get("pattern"), params["coverageKind"], int(offset),
                                   view=params.get("coverageView", "all"))
                else:
                    data = inventory.page(model, index, params.get("pattern"), int(offset),
                                          params.get("checkpoint"), params.get("role"))
            except ValueError as error:
                return self.error(400, str(error))
            return self.send(encode(dict(snapshotId=model.snapshot_id, data=data)))
        if request_url.path == "/api/v1/impact-evidence-review":
            import sael.analysis.impact_evidence_reuse as reuse
            pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=6)
            params = dict(pairs)
            page_keys = {"binding", "section", "offset"}
            if (len(params) != len(pairs) or set(params) not in (
                    {"snapshot", "baseline", "run"}, {"snapshot", "baseline", "run"} | page_keys)
                    or not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,199}", params["run"])):
                return self.error(400, "Invalid evidence review query")
            if "binding" in params and (not re.fullmatch(r"[0-9a-f]{64}", params["binding"])
                    or not re.fullmatch(r"[0-9]{1,10}", params["offset"])
                    or int(params["offset"]) > 10**9):
                return self.error(400, "Invalid evidence review page")
            current = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
            baseline = next((m for m in versions if m.snapshot_id == params["baseline"]), None)
            if not current or not baseline or current is baseline:
                return self.error(409, "Two retained snapshots are required")
            try:
                data = reuse.read_review(baseline, current, params["run"])
                if "binding" in params:
                    data = reuse.review_page(data, params["binding"], params["section"], int(params["offset"]))
                    return self.send(encode(dict(snapshotId=current.snapshot_id, data=data)))
            except (KeyError, TypeError, ValueError, OSError) as exc:
                return self.error(409, str(exc))
            return self.send(encode(dict(snapshotId=current.snapshot_id, data=reuse.public_review(data))))
        if request_url.path == "/api/v1/change-impact":
            pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=5)
            params = dict(pairs)
            start = params.get("start", "0")
            if (len(params) != len(pairs) or set(params) - {"snapshot", "baseline", "start", "view", "target"}
                    or params.get("view", "impact") not in {"impact", "retest", "eco", "path", "path-before", "path-after", "incoming", "retest-links", "retest-origins"}
                    or (params.get("view") in ("path", "path-before", "path-after", "incoming", "retest-links", "retest-origins")) != ("target" in params)
                    or ("target" in params and not 1 <= len(params["target"]) <= 160)
                    or not params.get("snapshot") or not start.isdecimal() or len(start) > 10
                    or int(start) > 10**9):
                return self.error(400, "Invalid change impact page")
            current = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
            baseline = next((m for m in versions if m is not current and
                             (not params.get("baseline") or m.snapshot_id == params["baseline"])), None)
            if current is None or baseline is None:
                return self.error(409, "Two retained snapshots are required")
            rows = self.state.impact_report(baseline, current)
            import sael.analysis.change_impact as change_impact
            if params.get("view") in ("path-before", "path-after"):
                try:
                    page = change_impact.version_dependency_path_page(
                        rows, params["target"], params["view"].removeprefix("path-"), int(start))
                except ValueError as exc:
                    return self.error(400, str(exc))
                return self.send(encode(dict(snapshotId=current.snapshot_id, baselineSnapshotId=baseline.snapshot_id,
                                             target=params["target"], **page)))
            if params.get("view") == "incoming":
                try:
                    page = change_impact.incoming_page(rows, params["target"], int(start))
                except ValueError as exc:
                    return self.error(400, str(exc))
                return self.send(encode(dict(snapshotId=current.snapshot_id, baselineSnapshotId=baseline.snapshot_id,
                                             target=params["target"], **page)))
            if params.get("view") == "path":
                try:
                    page = change_impact.dependency_path_page(rows, params["target"], int(start))
                except ValueError as exc:
                    return self.error(400, str(exc))
                return self.send(encode(dict(snapshotId=current.snapshot_id, baselineSnapshotId=baseline.snapshot_id,
                                             target=params["target"], **page)))
            if params.get("view") == "eco":
                try:
                    report = rows.eco_review(baseline, current)
                except (ValueError, KeyError) as exc:
                    return self.error(409, str(exc))
                offset = int(start)
                fields = ("changedIds", "impactCandidates", "revalidation", "unresolvedMappings",
                          "historicalEvidenceIds", "unrelatedEvidenceIds", "changedUnscopedEvidenceIds")
                page = {k: report[k][offset:offset+100] for k in fields}
                totals = {k: len(report[k]) for k in fields}
                return self.send(encode(dict(snapshotId=current.snapshot_id, baselineSnapshotId=baseline.snapshot_id,
                    profileId=current.profile, start=offset, data=page, totals=totals,
                    next=offset+100 if offset+100 < max(totals.values()) else None,
                    limits=report["limits"], approval=report["approval"], verification=report["verification"])))
            if params.get("view") in ("retest-links", "retest-origins"):
                origins = params["view"] == "retest-origins"
                preview = rows.retest(current)
                links = (preview.extra_origins if origins else preview.overflow).get(params["target"])
                if not links:
                    return self.error(404, "No additional retest links")
                offset = int(start)
                chunk = links[offset:offset+50]
                items = [dict(root=root) for root in chunk] if origins else [dict(patternId=p, checkpointId=c) for p, c in chunk]
                return self.send(encode(dict(snapshotId=current.snapshot_id, baselineSnapshotId=baseline.snapshot_id,
                    profileId=current.profile, target=params["target"], total=len(links), start=offset, items=items,
                    next=offset+50 if offset+50 < len(links) else None)))
            if params.get("view") == "retest":
                rows = rows.retest(current)
            offset = int(start)
            items = (rows[offset:offset+100] if params.get("view") == "retest" else
                     change_impact.explain_page(rows, offset, 100))
            return self.send(encode(dict(snapshotId=current.snapshot_id, baselineSnapshotId=baseline.snapshot_id,
                profileId=current.profile, total=len(rows), start=offset, items=items,
                next=offset+100 if offset+100 < len(rows) else None)))
        sva = re.fullmatch(r"/api/v1/sva/([a-f0-9]{64})/([A-Z][A-Z0-9_-]*)", request_url.path)
        if sva:
            import sael.verification.sva_adapter as sva_adapter
            model = next((m for m in versions if m.snapshot_id == sva[1]), None)
            source = model.sources.get(sva[2]) if model else None
            if not source or source.path.suffix.lower() not in {".sv", ".svh"}:
                return self.error(404, "Registered SystemVerilog source not found")
            with self.open_source(source) as stream:
                source.check(stream)
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=4)
                params = dict(pairs)
                if (len(params) != len(pairs) or set(params) - {"offset", "search", "line", "anchor"}
                        or not re.fullmatch(r"[0-9]{1,5}", params.get("offset", "0"))
                        or ("line" in params and not re.fullmatch(r"[1-9][0-9]{0,9}", params["line"]))
                        or len(params.get("search", "")) > 256):
                    raise ValueError()
                line = int(params["line"]) if "line" in params else None
                if line is not None and line > source.lines:
                    raise ValueError()
                anchor = params.get("anchor")
                if anchor:
                    if (anchor not in model.resolved or anchor not in model.anchor_spans
                            or model.records.get(anchor, {}).get("artifact") != sva[2]):
                        raise ValueError()
                    if source.stamp[2] > sva_adapter.MAX_BYTES:
                        line = model.anchor_spans[anchor]["startLine"]
                request = sva_adapter.ModuleRequest(model, sva[2], line) if line is not None else source
                entry = sva_adapter.jobs.start(request)
                if entry["state"] != "ready":
                    return self.send(encode(dict(state=entry["state"], message=entry.get("message"))),
                                     202 if entry["state"] in ("running", "busy") else 200)
                page = (sva_adapter.anchor_evidence(entry["result"], model.anchor_spans[anchor], offset=int(params.get("offset", "0")))
                        if anchor else sva_adapter.page(entry["result"], int(params.get("offset", "0")), params.get("search", "")))
                if sva[2] not in model.stale:
                    from sael.verification.sva_project_view import attach
                    try:
                        page = attach(page, self.state.project, sva[2], model.snapshot_id, model.profile)
                    except (OSError, ValueError, TypeError, AttributeError):
                        page = dict(page, attemptImportError="invalid project SVA candidate file")
                return self.send(encode(dict(state="ready", stale=sva[2] in model.stale, **page)))
            except ValueError:
                return self.error(400, "Invalid SVA page")
        uvm = re.fullmatch(r"/api/v1/uvm/([a-f0-9]{64})/([A-Z][A-Z0-9_-]*)", request_url.path)
        if uvm:
            import sael.core.uvm_adapter as uvm_adapter
            model = next((m for m in versions if m.snapshot_id == uvm[1]), None)
            source = model.sources.get(uvm[2]) if model else None
            if (not source or source.path.suffix.lower() not in {".sv", ".svh"}
                    or model.records[uvm[2]]["artifactKind"] not in {"uvm", "test"}):
                return self.error(404, "Registered verification source not found")
            with self.open_source(source) as stream:
                source.check(stream)
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=5)
                params = dict(pairs)
                if (len(params) != len(pairs) or set(params) - {"offset", "kind", "search", "anchor", "siteOffset"}
                        or not re.fullmatch(r"[0-9]{1,5}", params.get("offset", "0"))
                        or not re.fullmatch(r"[0-9]{1,4}", params.get("siteOffset", "0"))
                        or ("siteOffset" in params and not params.get("anchor"))):
                    raise ValueError()
                offset = int(params.get("offset", "0"))
                kind, search = params.get("kind") or None, params.get("search", "")
                if kind and kind not in {*uvm_adapter.KINDS.values(), "macro"} or len(search) > 256:
                    raise ValueError()
                anchor = params.get("anchor")
                if anchor and (anchor not in model.resolved or anchor not in model.anchor_spans or
                        model.records.get(anchor, {}).get("artifact") != uvm[2]):
                    raise ValueError()
                entry = uvm_adapter.jobs.start(source)
                if entry["state"] != "ready":
                    return self.send(encode(dict(state=entry["state"], message=entry.get("message"))),
                                     202 if entry["state"] in ("running", "busy") else 200)
                if anchor:
                    return self.send(encode(dict(state="ready", stale=uvm[2] in model.stale,
                        **uvm_adapter.anchor_evidence(entry["result"], model.anchor_spans[anchor], offset=offset,
                                                      site_offset=int(params.get("siteOffset", "0"))))))
                return self.send(encode(dict(state="ready", stale=uvm[2] in model.stale,
                    **uvm_adapter.page(entry["result"], offset, kind, search))))
            except ValueError:
                return self.error(400, "Invalid UVM page")
        uvm_env = re.fullmatch(r"/api/uvm-environment/([a-f0-9]{64})/([A-Z][A-Z0-9_-]*)", request_url.path)
        if uvm_env:
            import sael.core.uvm_adapter as uvm_adapter
            import sael.verification.uvm_environment_view as uvm_environment_view
            model = next((m for m in versions if m.snapshot_id == uvm_env[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            source = model.sources.get(uvm_env[2])
            if (not source or source.path.suffix.lower() not in {".sv", ".svh"}
                    or model.records[uvm_env[2]]["artifactKind"] not in {"uvm", "test"}):
                return self.error(404, "Registered verification source not found")
            pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=2)
            params = dict(pairs)
            if len(params) != len(pairs) or set(params) - {"run"} or len(params.get("run", "")) > 128:
                return self.error(400, "Invalid UVM environment query")
            with self.open_source(source) as stream:
                source.check(stream)
            entry = uvm_adapter.jobs.start(source)
            if entry["state"] != "ready":
                return self.send(encode(dict(state=entry["state"], message=entry.get("message"))),
                                 202 if entry["state"] in ("running", "busy") else 200)
            try:
                manifest = uvm_environment_view.project_manifest(self.state.project, params.get("run"))
            except (OSError, ValueError, TypeError, AttributeError) as error:
                return self.error(400, "Invalid UVM manifest: %s" % error)
            return self.send(encode(dict(state="ready", stale=uvm_env[2] in model.stale,
                **uvm_environment_view.read_view(model.snapshot_id, model.profile, uvm_env[2],
                                                 entry["result"]["items"], params.get("run") or None,
                                                 manifest=manifest, model=model))))
        code_view = re.fullmatch(r"/api/code-viewer/([a-f0-9]{64})/([A-Z][A-Z0-9_-]*)", request_url.path)
        if code_view:
            import sael.server.code_viewer_view as code_viewer_view
            model = next((m for m in versions if m.snapshot_id == code_view[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            source = model.sources.get(code_view[2])
            record = model.records.get(code_view[2])
            if (not source or not record or source.path.suffix.lower() not in {".sv", ".svh", ".v", ".vh"}
                    or not code_viewer_view.viewer_kind(record["artifactKind"])):
                return self.error(404, "Registered RTL/UVM/SVA source not found")
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=4)
            except ValueError:
                return self.error(400, "Invalid code viewer query")
            params = dict(pairs)
            if (len(params) != len(pairs) or set(params) - {"first", "size", "anchorCursor", "anchorColumn"}
                    or not re.fullmatch(r"[0-9]{1,9}", params.get("first", "1"))
                    or not re.fullmatch(r"[0-9]{1,4}", params.get("size", "192"))
                    or not re.fullmatch(r"[0-9]{1,12}", params.get("anchorCursor", "0"))
                    or "anchorColumn" in params and not re.fullmatch(r"[1-9][0-9]{0,11}", params["anchorColumn"])):
                return self.error(400, "Invalid code viewer query")
            first, size = int(params.get("first", "1")), int(params.get("size", "192"))
            if not 1 <= first <= max(source.lines, 1) or not 1 <= size <= 192 or "anchorColumn" in params and size != 1:
                return self.error(400, "Invalid code viewer window")
            try:
                # Bound every physical line as well as the window. Generated
                # RTL may contain a single multi-megabyte line.
                preview = source.preview(first, size)
                lines, truncated = preview["rows"], preview["truncated"]
            except ValueError:
                return self.error(400, "Invalid code viewer window")
            except (OSError, source_index.Changed):
                return self.error(409, "Snapshot changed")
            view = code_viewer_view.read_view(model.snapshot_id, model.profile, code_view[2], record,
                                              source.hash, source.lines, first, lines)
            try:
                if "anchorColumn" in params:
                    anchors, anchor_next = code_viewer_view.anchor_point_page(model, code_view[2], source.hash,
                        first, int(params["anchorColumn"]), int(params.get("anchorCursor", "0")))
                else:
                    anchors, anchor_next = code_viewer_view.anchor_window_page(
                        model, code_view[2], source.hash, first, first + len(lines) - 1, int(params.get("anchorCursor", "0")))
            except ValueError:
                return self.error(400, "Invalid anchor cursor")
            neighbors = code_viewer_view.anchor_neighbors(model, code_view[2], source.hash, first, first + len(lines) - 1)
            view.update(truncated=truncated, anchorNext=anchor_next if code_view[2] not in model.stale else None,
                        anchorNeighbors=neighbors if code_view[2] not in model.stale else None,
                        anchors=anchors if code_view[2] not in model.stale else None,
                        anchorsStatus=("partial" if anchor_next is not None else "resolved") if code_view[2] not in model.stale else "unknown",
                        reason=None if code_view[2] not in model.stale else "stale_source")
            return self.send(encode(dict(state="ready", stale=code_view[2] in model.stale, **view)))
        code_cov = re.fullmatch(r"/api/code-coverage/([a-f0-9]{64})", request_url.path)
        if code_cov:
            import sael.verification.code_coverage_view as code_coverage_view
            model = next((m for m in versions if m.snapshot_id == code_cov[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=2)
                if len(pairs) > 1 or (pairs and (pairs[0][0] != "run" or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", pairs[0][1]))):
                    raise ValueError()
                run_id = pairs[0][1] if pairs else None
            except ValueError:
                return self.error(400, "Invalid code coverage query")
            counts = {key: source.lines for key, source in model.sources.items()
                      if model.records[key]["artifactKind"] == "rtl"}
            return self.send(encode(dict(state="ready",
                **code_coverage_view.read_registered_view(model, counts, run_id))))
        spec_window = re.fullmatch(r"/api/spec-editor-window/([a-f0-9]{64})/([A-Z][A-Z0-9_-]*)", request_url.path)
        if spec_window:
            from sael.source import spec_editor_window
            model = next((m for m in versions if m.snapshot_id == spec_window[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=2)
                params = dict(pairs)
                if len(params) != len(pairs) or set(params) - {"start", "offset", "anchors", "focus"}:
                    raise ValueError("invalid window query")
                if "anchors" in params:
                    ids = params["anchors"].split(",")
                    if len(params) != 1 or any(not re.fullmatch(r"[A-Za-z0-9_:.\-]{1,160}", aid) for aid in ids):
                        raise ValueError("invalid anchor query")
                    payload = spec_editor_window.read_window(model, spec_window[2], anchor_ids=ids)
                elif "focus" in params:
                    if len(params) != 1 or not re.fullmatch(r"[A-Za-z0-9_:.\-]{1,160}", params["focus"]):
                        raise ValueError("invalid focus query")
                    payload = spec_editor_window.read_window(model, spec_window[2], focus=params["focus"])
                else:
                    if any(not re.fullmatch(r"0|[1-9][0-9]{0,9}", value) for value in params.values()):
                        raise ValueError("invalid window query")
                    payload = spec_editor_window.read_window(model, spec_window[2],
                        first=int(params.get("start", "1")), anchor_offset=int(params.get("offset", "0")))
            except (Changed, OSError, ValueError, UnicodeError):
                return self.error(409, "Specification window unavailable or changed")
            return self.send(encode(payload))
        spec_editor = re.fullmatch(r"/api/spec-editor/([a-f0-9]{64})/([A-Z][A-Z0-9_-]*)", request_url.path)
        if spec_editor:
            import sael.source.spec_editor_payload as spec_editor_payload
            model = next((m for m in versions if m.snapshot_id == spec_editor[1]), None)
            if model is None or request_url.query not in ("", "identity=1"):
                return self.error(409, "Reload the snapshot")
            try:
                payload = (spec_editor_payload.read_identity(model, spec_editor[2]) if request_url.query
                           else spec_editor_payload.read_payload(model, spec_editor[2]))
            except (Changed, OSError, ValueError, UnicodeError):
                return self.error(409, "Specification source unavailable or changed")
            return self.send(encode(payload))
        formal_view = re.fullmatch(r"/api/formal-verification/([a-f0-9]{64})", request_url.path)
        if formal_view:
            import sael.verification.formal_verification_view as formal_verification_view
            model = next((m for m in versions if m.snapshot_id == formal_view[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            if request_url.query:
                return self.error(400, "Invalid formal verification query")
            return self.send(encode(dict(state="ready",
                **formal_verification_view.project_view(self.state.project, model.snapshot_id, model.profile))))
        waiver_view = re.fullmatch(r"/api/verification-waivers/([a-f0-9]{64})", request_url.path)
        if waiver_view:
            import sael.verification.verification_waiver_view as verification_waiver_view
            model = next((m for m in versions if m.snapshot_id == waiver_view[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            if request_url.query:
                return self.error(400, "Invalid verification waiver query")
            return self.send(encode(dict(state="ready", **verification_waiver_view.read_view(model))))
        sta_preview = re.fullmatch(r"/api/v1/sta-cdc-preview/([a-f0-9]{64})/([A-Z][A-Z0-9_-]*)", request_url.path)
        if sta_preview:
            from sael.integration.sta_cdc_preview import preview
            model = next((m for m in versions if m.snapshot_id == sta_preview[1]), None)
            if not model:
                return self.error(409, "Reload the snapshot")
            source = model.sources.get(sta_preview[2])
            if not source or model.records[sta_preview[2]].get("artifactKind") not in ("log", "other"):
                return self.error(404, "Registered report not found")
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=8)
                if len(dict(pairs)) != len(pairs):
                    raise ValueError("Duplicate report parameters")
                with self.open_source(source) as stream:
                    result = preview(model, sta_preview[2], stream, dict(pairs))
                return self.send(encode(result))
            except (Changed, OSError):
                return self.error(409, "Report changed or unavailable")
            except (ValueError, UnicodeError) as exc:
                return self.error(400, str(exc))
        diag = re.fullmatch(r"/api/v1/eda-diagnostics/([a-f0-9]{64})", request_url.path)
        if diag:
            import sael.core.eda_report as eda_report
            model = next((m for m in versions if m.snapshot_id == diag[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=2)
                params = dict(pairs)
                if (len(params) != len(pairs) or set(params) - {"offset", "category"}
                        or not re.fullmatch(r"[0-9]{1,7}", params.get("offset", "0"))):
                    raise ValueError()
                return self.send(encode(eda_report.diagnostic_page(model, params.get("category"),
                                                                   int(params.get("offset", "0")))))
            except ValueError:
                return self.error(400, "Invalid diagnostic page")
        sdc = re.fullmatch(r"/api/v1/sdc/([a-f0-9]{64})/([A-Z][A-Z0-9_-]*)", request_url.path)
        if sdc:
            import sael.core.sdc_inspect as sdc_inspect
            model = next((m for m in versions if m.snapshot_id == sdc[1]), None)
            source = model.sources.get(sdc[2]) if model else None
            if not source or source.path.suffix.lower() != ".sdc":
                return self.error(404, "Registered SDC not found")
            with self.open_source(source) as stream:
                source.check(stream)
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=2)
                params = dict(pairs)
                if (len(params) != len(pairs) or set(params) - {"offset", "retry"}
                        or not re.fullmatch(r"[0-9]{1,5}", params.get("offset", "0"))):
                    raise ValueError()
                entry = sdc_inspect.jobs.start(source, retry=params.get("retry") == "1")
                if entry["state"] != "ready":
                    return self.send(encode(dict(state=entry["state"], message=entry.get("message"))),
                                     202 if entry["state"] in ("running", "busy") else 200)
                return self.send(encode(dict(state="ready", stale=sdc[2] in model.stale,
                    **sdc_inspect.page(entry["items"], int(params.get("offset", "0"))))))
            except ValueError:
                return self.error(400, "Invalid SDC page")
        eda = re.fullmatch(r"/api/v1/eda/([a-f0-9]{64})", request_url.path)
        if eda:
            import sael.integration.eda_workbench_view as eda_workbench_view
            model = next((m for m in versions if m.snapshot_id == eda[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=2)
                params = dict(pairs)
                req = params.get("requirement")
                offset = params.get("offset", "0")
                if (len(params) != len(pairs) or set(params) - {"requirement", "offset"}
                        or req is not None and not re.fullmatch(r"[A-Z][A-Z0-9_-]*", req)
                        or not re.fullmatch(r"[0-9]{1,7}", offset)):
                    raise ValueError()
                return self.send(encode(eda_workbench_view.workbench_page(model, req, int(offset))))
            except ValueError:
                return self.error(400, "Invalid EDA page")
        drawing = re.fullmatch(r"/api/v1/diagram/([a-f0-9]{64})/([A-Z][A-Z0-9_-]*)", request_url.path)
        if drawing:
            import sael.source.diagram as diagram
            import xml.etree.ElementTree as ET
            model = next((m for m in versions if m.snapshot_id == drawing[1]), None)
            record = model.records.get(drawing[2], {}) if model else {}
            source = model.sources.get(drawing[2]) if model else None
            if not source or record.get("artifactKind") != "diagram" or source.path.suffix.lower() != ".svg":
                return self.error(404, "Registered SVG diagram not found")
            with self.open_source(source) as stream:
                source.check(stream)
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=1)
                if len(pairs) > 1 or (pairs and (pairs[0][0] not in ("element", "requirement", "anchors")
                        or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,255}", pairs[0][1]))):
                    raise ValueError()
                view = record.get("diagramView", {})
                stale = drawing[2] in model.stale
                cache = getattr(model, "diagram_svg_cache", None)
                if cache is None:
                    cache = model.diagram_svg_cache = OrderedDict()
                rendered = cache.get(drawing[2])
                if rendered is None:
                    svg, ids = diagram.read(source)
                    mapped, missing = diagram.element_mapping(view, ids)
                    rendered = svg, frozenset(mapped), mapped, missing
                    cache[drawing[2]] = rendered
                    while len(cache) > 4:
                        cache.popitem(last=False)
                svg, valid_ids, mapped, missing = rendered
                if pairs:
                    mode, value = pairs[0]
                    if stale:
                        return self.send(encode(dict(stale=True, items=[])))
                    if mode == "anchors":
                        if value != "all":
                            raise ValueError()
                        # Resolve all anchors against one checked stream per source.
                        # Shared anchors are converted once even when many elements use them.
                        elements, grouped = [], {}
                        for item in diagram.links(model, drawing[2]):
                            if item["elementId"] not in valid_ids:
                                continue
                            ranges = []
                            elements.append(dict(elementId=item["elementId"], ranges=ranges))
                            for anchor in item["anchors"]:
                                aid = anchor["artifactId"]
                                if aid in model.sources:
                                    grouped.setdefault(aid, {}).setdefault(
                                        tuple(anchor["span"][k] for k in
                                              ("startLine", "startColumn", "endLine", "endColumn")), []).append(ranges)
                        for aid, spans in grouped.items():
                            try:
                                with source_index.ValidationReader(model.sources[aid]) as reader:
                                    for span, destinations in spans.items():
                                        try:
                                            start = reader.byte_offset(*span[:2])
                                            end = reader.byte_offset(*span[2:])
                                        except ValueError:
                                            continue
                                        if start < end:
                                            for destination in destinations:
                                                destination.append(dict(artifactId=aid, start=start, end=end))
                            except (OSError, source_index.Changed):
                                return self.error(409, "Diagram anchor source changed")
                        items = [item for item in elements if item["ranges"]]
                        return self.send(encode(dict(stale=False, items=items)))
                    if mode == "element":
                        items = diagram.links(model, drawing[2], value) if value in valid_ids else []
                    else:
                        reverse = getattr(model, "diagram_reverse", None)
                        if reverse is None:
                            reverse = model.diagram_reverse = {}
                        if drawing[2] not in reverse:
                            index = {}
                            for item in view.get("elements", []):
                                if item["elementId"] not in valid_ids:
                                    continue
                                for rid in item["requirementIds"]:
                                    index.setdefault(rid, []).append(item["elementId"])
                            reverse[drawing[2]] = index
                        items = reverse[drawing[2]].get(value, [])
                    return self.send(encode(dict(stale=False, items=items)))
                return self.send(encode(dict(svg=svg, mapped=mapped if not stale else [], missingElementIds=missing,
                    stale=stale,
                    diagramId=drawing[2], snapshotId=model.snapshot_id, profileId=model.profile,
                    contractVersion="diagram-selection-1", viewId=view.get("viewId"), revision=record["revision"], hash=source.hash)))
            except (ValueError, ET.ParseError):
                return self.error(422, "Unsupported or invalid SVG diagram")
        handoff = re.fullmatch(r"/api/v1/verification-plan-handoff/([a-f0-9]{64})/([A-Z][A-Z0-9_-]*)", request_url.path)
        if handoff:
            current = self.state.versions[0] if self.state.versions else None
            if not current or current.snapshot_id != handoff[1]:
                return self.error(409, "Reload the snapshot")
            try:
                from sael.verification.plan_handoff import handoff as prepare_handoff
                return self.send(encode(dict(snapshotId=current.snapshot_id, profileId=current.profile,
                                             **prepare_handoff(current, handoff[2]))))
            except ValueError as exc:
                return self.error(400, str(exc))
        wave = re.fullmatch(r"/api/v1/waveform/([a-f0-9]{64})/([A-Z][A-Z0-9_-]*)", request_url.path)
        if wave:
            import sael.verification.waveform as waveform
            model = next((m for m in versions if m.snapshot_id == wave[1]), None)
            source = model.sources.get(wave[2]) if model else None
            if not source or source.path.suffix.lower() != ".vcd":
                return self.error(404, "Registered VCD not found")
            with self.open_source(source) as stream:
                source.check(stream)
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=9)
                params = dict(pairs)
                if (len(params) != len(pairs) or set(params) - {"search", "offset", "after", "signals", "start", "end", "retry", "seekTick", "direction", "halfOpen"}
                        or "after" in params and ("offset" in params or "signals" in params)):
                    raise ValueError()
                def integer(value):
                    if not re.fullmatch(r"[0-9]{1,19}", value):
                        raise ValueError()
                    return int(value)
                def tick_integer(value):
                    if not re.fullmatch(r"[0-9]{1,%d}" % (waveform.TIME_DIGITS + 1), value):
                        raise ValueError()
                    return int(value)
                signals = [integer(v) for v in params["signals"].split(",")] if params.get("signals") else []
                seeking = "seekTick" in params or "direction" in params
                if seeking:
                    if (set(params) != {"signals", "seekTick", "direction"} or not signals
                            or params["direction"] not in ("next", "previous")):
                        raise ValueError()
                    tick = -1 if params["seekTick"] == "-1" else tick_integer(params["seekTick"])
                    if tick > waveform.MAX_TIME + 1:
                        raise ValueError()
                status, path = waveform.jobs.start(source, source_index.cache_dir(model.root),
                                                   retry=params.get("retry") == "1")
                if status != "ready":
                    return self.send(encode(dict(state=status)), 202 if status in ("running", "busy") else 200)
                if seeking:
                    found = waveform.adjacent(path, signals, tick, 1 if params["direction"] == "next" else -1)
                    return self.send(encode(dict(state="ready", tick=str(found) if found is not None else None)))
                if params.get("halfOpen", "0") not in ("0", "1"):
                    raise ValueError()
                result = waveform.query(path, search=params.get("search", ""),
                    offset=integer(params.get("offset", "0")),
                    after=integer(params["after"]) if "after" in params else None, signals=signals,
                    start=tick_integer(params.get("start", "0")), end=tick_integer(params.get("end", "0")),
                    half_open=params.get("halfOpen") == "1")
                if signals:
                    result["start"], result["end"] = str(result["start"]), str(result["end"])
                    result["recordEnd"] = str(result["recordEnd"])
                    for row in result["signals"]:
                        row["changes"] = [(str(t), v) for t, v in row["changes"]]
                        if row["validBefore"] is not None:
                            row["validBefore"] = str(row["validBefore"])
                        if row["unobservedFrom"] is not None:
                            row["unobservedFrom"] = str(row["unobservedFrom"])
                if not hasattr(model, "wave_runs"):
                    runs = {}
                    for run in model.by_kind["EvidenceRun"]:
                        for aid in run.get("artifacts", []):
                            runs.setdefault(aid, []).append(dict(id=run["id"], runId=run["runId"],
                                profileId=run["profileId"], freshness=getattr(model, "runs", {}).get(run["id"], "unknown")))
                    model.wave_runs = runs
                wave_runs = model.wave_runs.get(wave[2], [])
                return self.send(encode(dict(state="ready", runs=wave_runs[:20], runCount=len(wave_runs), **result)))
            except (ValueError, sqlite3.Error):
                return self.error(400, "Invalid waveform window or index")
        signal_flow = re.fullmatch(r"/api/signal-dataflow/([a-f0-9]{64})", request_url.path)
        if signal_flow:
            from sael.analysis import elaboration_signal_flow as signal_projection
            model = next((m for m in versions if m.snapshot_id == signal_flow[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            result = getattr(model, "elaboration_result", None)
            if result is None:
                return self.error(409, "Load elaboration first")
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=5)
                params = dict(pairs)
                if len(params) != len(pairs) or set(params) - {"query", "expand", "offset", "limit", "search"}:
                    raise ValueError("Invalid signal flow arguments")
                if ("query" in params and set(params) - {"query", "expand"}) or ("query" not in params and "expand" in params):
                    raise ValueError("Mixed signal flow arguments")
                projected = getattr(model, "signal_flow_projection", None)
                if projected is None:
                    projected = signal_projection.project(result, model.snapshot_id, model.profile)
                    model.signal_flow_projection = projected
                if "query" not in params:
                    offset, limit = params.get("offset", "0"), params.get("limit", "500")
                    if not re.fullmatch(r"[0-9]{1,8}", offset) or not re.fullmatch(r"[0-9]{1,3}", limit):
                        raise ValueError("Invalid endpoint page")
                    return self.send(encode(signal_projection.endpoint_page(
                        projected, params.get("search", ""), int(offset), int(limit))))
                query = json.loads(params["query"])
                if not isinstance(query, dict) or type(query.get("maxDepth")) is not int or not 1 <= query["maxDepth"] <= 12 \
                        or type(query.get("nodeBudget")) is not int or not 1 <= query["nodeBudget"] <= 500:
                    raise ValueError("Invalid signal flow limits")
                expand = json.loads(params.get("expand", "[]"))
                if not isinstance(expand, list) or len(expand) > 500 or not all(isinstance(x, str) for x in expand):
                    raise ValueError("Invalid boundary expansion")
                return self.send(encode(signal_projection.query(projected, query, expand)))
            except (ValueError, KeyError, TypeError):
                return self.error(400, "Invalid or unavailable signal flow query")
        elaborated = re.fullmatch(r"/api/elaboration/([a-f0-9]{64})", request_url.path)
        if elaborated:
            import elaborated_design
            import elaboration
            import subprocess
            model = next((m for m in versions if m.snapshot_id == elaborated[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=3)
            except ValueError:
                return self.error(400, "Invalid offset")
            query = dict(pairs)
            if (len(query) != len(pairs) or set(query) - {"offset", "definition", "selected", "selectedSegments"}
                    or not re.fullmatch(r"[0-9]{1,5}", query.get("offset", "0"))
                    or ("definition" in query and not 1 <= len(query["definition"]) <= 512)
                    or ("selectedSegments" in query and ("definition" not in query or "offset" in query
                        or "selected" in query or not 1 <= len(query["selectedSegments"]) <= 8192))
                    or ("selected" in query and ("definition" not in query or "offset" in query
                                                 or not 1 <= len(query["selected"]) <= 512))):
                return self.error(400, "Invalid offset")
            offset = int(query.get("offset", "0"))
            result = getattr(model, "elaboration_result", None)
            if result is None:
                if not ELABORATION_SLOT.acquire(blocking=False):
                    return self.error(503, "Elaboration is busy")
                try:
                    result = getattr(model, "elaboration_result", None)
                    if result is None:
                        result = elaboration.run(model)
                        older = versions[versions.index(model) + 1:]
                        previous_model = next((m for m in older if getattr(m, "elaboration_result", None) is not None), None)
                        previous = previous_model.elaboration_result if previous_model is not None else None
                        if previous is not None:
                            try:
                                elaboration.require_same_record(previous, result)
                            except ValueError:
                                if elaboration.same_declared_profile(previous_model, model):
                                    return self.error(409, "Stored elaboration uses another profile")
                                previous = None  # The new profile needs its own result.
                                result.pop("_impact", None)
                        outcome = elaborated_design.publish(previous, result)[1]
                        model.elaboration_publication = outcome
                        if not outcome["published"]:
                            return self.send(encode(dict(snapshotId=model.snapshot_id, status="failed", items=[], total=0,
                                offset=0, diagnostics=result.get("diagnostics", ""), publication=outcome,
                                **elaborated_design.diagnostic_lists(result))))
                        model.elaboration_result = result
                except (ValueError, subprocess.TimeoutExpired):
                    return self.error(422, "Profile exceeds elaboration limits or has unsupported inputs")
                finally:
                    ELABORATION_SLOT.release()
            items = result["items"]
            if "definition" in query:
                from sael.core.instance_comparison import definition_index, definition_instances, instance_identity
                cached = getattr(model, "definition_instance_index", None)
                if cached is None or cached[0] is not result:
                    cached = (result, definition_index(result))
                    model.definition_instance_index = cached
                selected_id = None
                if "selectedSegments" in query:
                    try:
                        raw = query["selectedSegments"]
                        if len(raw) > 8192:
                            raise ValueError("Selection too large")
                        segments = json.loads(raw)
                        if not isinstance(segments, list) or not segments or not all(isinstance(s, dict) for s in segments):
                            raise ValueError("Invalid selection")
                        selected_id = instance_identity(segments)
                    except (ValueError, TypeError):
                        return self.error(422, "Invalid instance selection")
                comparison = definition_instances(result, query["definition"], offset, limit=8, index=cached[1],
                                                  selected=query.get("selected"), selected_id=selected_id)
                comparison['selectedInstanceId'] = selected_id
                return self.send(encode(dict(snapshotId=model.snapshot_id, profileId=model.profile, **comparison)))
            impact = None
            # Only the newest snapshot is compared with the one before it; an older snapshot has nothing newer to be judged against.
            previous = next((m for m in versions[1:] if getattr(m, "elaboration_result", None) is not None), None) \
                if versions and versions[0].snapshot_id == model.snapshot_id and offset == 0 else None
            if (previous is not None and previous.elaboration_result.get("status") != "error"
                    and elaboration.same_declared_profile(previous, model)):
                try:
                    elaboration.require_same_record(previous.elaboration_result, result)
                    if result.get("_baselineSnapshotId") == previous.snapshot_id and "_impact" in result:
                        # The background worker already compared the same baseline using its input.
                        impact = dict(result["_impact"])
                    else:
                        import rtl_semantic_store
                        impact = elaborated_design.change_impact(previous.elaboration_result, elaboration.payload(model),
                                                                 current_items=items, traces=rtl_semantic_store.trace_candidates(model))
                    impact["baselineSnapshotId"] = previous.snapshot_id
                    for key in ("affectedPaths", "unaffectedPaths", "unknownPaths", "connectionPaths", "reresolution"):
                        if key not in impact:
                            continue
                        impact[key + "Total"] = len(impact[key])
                        impact[key] = impact[key][:IMPACT_PATH_LIMIT]
                except (ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
                    sys.stderr.write("elaboration impact unavailable: " + type(exc).__name__ + "\n")
                    impact = dict(status="unavailable", reason=type(exc).__name__, baselineSnapshotId=previous.snapshot_id)
            return self.send(encode(dict(snapshotId=model.snapshot_id, status=result["status"], impact=impact,
                diagnostics=result.get("diagnostics", ""), truncated=result.get("truncated", False),
                total=len(items), offset=offset, items=items[offset:offset+50],
                configDigest=result.get("configDigest"), configParts=result.get("configParts"), fileDigests=result.get("fileDigests"),
                errorCount=result.get("errorCount", 0),
                unresolved=result.get("unresolved", [])[:100],
                unresolvedTotal=len(result.get("unresolved") or []),
                unresolvedTruncated=bool(result.get("errorsTruncated") or len(result.get("unresolved") or []) > 100),
                unselected=result.get("unselected", [])[:100],
                unselectedTotal=len(result.get("unselected", [])),
                unselectedTruncated=bool(result.get("unselectedTruncated")),
                publication=getattr(model, "elaboration_publication", None))))
        numeric = re.fullmatch(r"/api/datapath-numeric/([a-f0-9]{64})", request_url.path)
        if numeric:
            import sael.core.datapath_numeric as datapath_numeric
            import sael.core.datapath_numeric_model as datapath_numeric_model
            model = next((m for m in versions if m.snapshot_id == numeric[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            if request_url.query:
                return self.error(400, "Unexpected query")
            kinds = ("DataFormat", "NumericOperation", "PipelineStage", "ErrorBudget", "ReferenceVector")
            admitted, rejected = {}, []
            for kind in kinds:
                admitted[kind], found = datapath_numeric_model.admit(
                    model.by_kind.get(kind, []), model.snapshot_id, model.profile)
                rejected += found
            scoped = [r for kind in kinds for r in admitted[kind] if isinstance(r, dict)
                      and (r.get("snapshotId"), r.get("profileId")) == (model.snapshot_id, model.profile)]
            reference_errors = datapath_numeric_model.check_references(scoped)
            view = datapath_numeric.numeric_view(model.snapshot_id, model.profile, admitted["DataFormat"],
                                                 admitted["NumericOperation"], admitted["PipelineStage"],
                                                 admitted["ReferenceVector"])
            if rejected or reference_errors:
                view = dict(view, status="unknown", reason="records rejected or references unresolved",
                            stages=[], operations=[], rejected=rejected, referenceErrors=reference_errors)
            return self.send(encode(view))
        fsm_route = re.fullmatch(r"/api/fsm/([a-f0-9]{64})", request_url.path)
        if fsm_route:
            import sael.analysis.fsm_view_model as fsm_view_model
            model = next((m for m in versions if m.snapshot_id == fsm_route[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            if request_url.query:
                return self.error(400, "Unexpected query")
            return self.send(encode(fsm_view_model.read_view(
                model.snapshot_id, model.profile,
                [r for kind in ("Fsm", "State", "Transition") for r in model.by_kind.get(kind, [])])))
        ras_route = re.fullmatch(r"/api/ras/([a-f0-9]{64})", request_url.path)
        if ras_route:
            import sael.core.ras_view_model as ras_view_model
            model = next((m for m in versions if m.snapshot_id == ras_route[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            if request_url.query:
                return self.error(400, "Unexpected query")
            return self.send(encode(ras_view_model.read_view(
                model.snapshot_id, model.profile,
                [r for kind in ("Protection", "FaultInjection") for r in model.by_kind.get(kind, [])])))
        space_route = re.fullmatch(r"/api/address-space/([a-f0-9]{64})", request_url.path)
        if space_route:
            import sael.core.address_space_view as address_space_view
            model = next((m for m in versions if m.snapshot_id == space_route[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            if request_url.query:
                return self.error(400, "Unexpected query")
            return self.send(encode(address_space_view.read_view(
                model.snapshot_id, model.profile,
                [r for kind in address_space_view.KINDS for r in model.by_kind.get(kind, [])])))
        domain_analysis_route = re.fullmatch(r"/api/clock-reset-analysis/([a-f0-9]{64})", request_url.path)
        if domain_analysis_route:
            from sael.core import clock_reset_analysis_view, clock_reset_view
            model = next((m for m in versions if m.snapshot_id == domain_analysis_route[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=5)
            except ValueError:
                return self.error(400, "Invalid mode query")
            params = dict(pairs)
            if (len(params) != len(pairs) or set(params) - {"mode", "reset", "target", "state", "edges"}
                    or not params.get("mode") or len(params["mode"]) > 128):
                return self.error(400, "A declared mode is required")
            scenario = None
            if set(params) != {"mode"}:
                if (not all(params.get(k) and len(params[k]) <= 256 for k in ("reset", "target", "state"))
                        or "edges" in params and not re.fullmatch(r"[0-9]{1,10}", params["edges"])):
                    return self.error(400, "Invalid reset scenario")
                scenario = {k: params[k] for k in ("reset", "target", "state")}
                if "edges" in params:
                    scenario["edges"] = int(params["edges"])
            return self.send(encode(clock_reset_analysis_view.read_analysis(
                model.snapshot_id, model.profile,
                [r for kind in clock_reset_view.KINDS for r in model.by_kind.get(kind, [])], params["mode"], scenario)))
        domain_route = re.fullmatch(r"/api/clock-reset-domain/([a-f0-9]{64})", request_url.path)
        if domain_route:
            import sael.core.clock_reset_view as clock_reset_view
            model = next((m for m in versions if m.snapshot_id == domain_route[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            if request_url.query:
                return self.error(400, "Unexpected query")
            return self.send(encode(clock_reset_view.read_view(
                model.snapshot_id, model.profile,
                [r for kind in clock_reset_view.KINDS for r in model.by_kind.get(kind, [])])))
        coherency_route = re.fullmatch(r"/api/coherency/([a-f0-9]{64})", request_url.path)
        if coherency_route:
            import sael.core.coherency_view as coherency_view
            model = next((m for m in versions if m.snapshot_id == coherency_route[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            if request_url.query:
                return self.error(400, "Unexpected query")
            return self.send(encode(coherency_view.read_view(
                model.snapshot_id, model.profile,
                [r for kind in coherency_view.KINDS for r in model.by_kind.get(kind, [])])))
        timeline_search = re.fullmatch(r"/api/transaction-timeline-search/([a-f0-9]{64})", request_url.path)
        if timeline_search:
            import sael.analysis.transaction_timeline as transaction_timeline
            model = next((m for m in versions if m.snapshot_id == timeline_search[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=4)
                query = dict(pairs)
                if (len(query) != len(pairs) or set(query) != {"axis", "q", "offset"}
                        or not re.fullmatch(r"0|[1-9][0-9]{0,8}", query["offset"])):
                    raise ValueError("Invalid timeline search")
                result = transaction_timeline.search_view(
                    model.snapshot_id, model.profile, [],
                    query["axis"], query["q"], int(query["offset"]),
                    index=self.state.timeline_index(model, query["axis"]))
            except ValueError:
                return self.error(400, "Invalid timeline search")
            return self.send(encode(result))
        timeline_route = re.fullmatch(r"/api/transaction-timeline/([a-f0-9]{64})", request_url.path)
        if timeline_route:
            import sael.analysis.transaction_timeline as transaction_timeline
            model = next((m for m in versions if m.snapshot_id == timeline_route[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=3)
            query = dict(pairs)
            if (len(query) != len(pairs) or set(query) != {"axis", "from", "to"} or query["axis"] not in ("time", "cycle")
                    or not all(re.fullmatch(r"(0|[1-9][0-9]{0,15})", query[k]) for k in ("from", "to"))
                    or int(query["from"]) > int(query["to"])):
                return self.error(400, "Invalid timeline range")
            return self.send(encode(transaction_timeline.read_view(
                model.snapshot_id, model.profile, [], query["axis"], int(query["from"]), int(query["to"]),
                index=self.state.timeline_index(model, query["axis"]))))
        config_diff = re.fullmatch(r"/api/configuration-diff/([a-f0-9]{64})/([a-f0-9]{64})", request_url.path)
        if config_diff:
            import sael.core.configuration_contract as configuration_contract
            sides = [next((m for m in versions if m.snapshot_id == sid), None) for sid in config_diff.groups()]
            if None in sides:
                return self.error(409, "Reload the snapshot")
            if request_url.query:
                return self.error(400, "Unexpected query")

            def side(model):
                # Only an already elaborated result is used; this route never starts an elaboration.
                patterns = {p["id"]: p for p in model.by_kind["VerificationPattern"]}
                return dict(snapshotId=model.snapshot_id, profileId=model.profile,
                            profile=model.profiles.get(model.profile),
                            requirements=list(model.by_kind["Requirement"]),
                            elaboration=getattr(model, "elaboration_result", None),
                            obligations=list(model.by_kind["VerificationObligation"]),
                            runs=[dict(id=r["id"], profileId=r["profileId"],
                                       snapshotId=model.snapshot_id, sourceAnchorRefs=r.get("sourceAnchorRefs", []),
                                       freshness=getattr(model, "runs", {}).get(r["id"], "unknown"),
                                       obligationRefs=configuration_contract.run_obligation_refs(r, patterns))
                                  for r in model.by_kind["EvidenceRun"]])
            return self.send(encode(configuration_contract.diff(*(side(m) for m in sides))))
        config_findings = re.fullmatch(r"/api/configuration-findings/([a-f0-9]{64})", request_url.path)
        if config_findings:
            import configuration_contract
            model = next((m for m in versions if m.snapshot_id == config_findings[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            if request_url.query:
                return self.error(400, "Unexpected query")
            return self.send(encode(configuration_contract.profile_report(
                model.profile, model.by_kind["Parameter"], model.by_kind["VariantConstraint"],
                model.by_kind["ConfigurationProfile"])))
        pdf_text = re.fullmatch(r"/api/document-text-location/([a-f0-9]{64})/([A-Z][A-Z0-9_-]*)/([1-9][0-9]{0,9})", request_url.path)
        if pdf_text:
            from bisect import bisect_right
            from sael.core.document_source import registered_original
            from sael.core.pdf_page_preview import locate_page_text
            model = next((m for m in versions if m.snapshot_id == pdf_text[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            provenance = model.records.get(pdf_text[2], {}).get("documentSource")
            source = model.sources.get(pdf_text[2])
            if request_url.query or not provenance or provenance.get("format") != "pdf" or source is None:
                return self.error(404, "PDF source not found")
            line = int(pdf_text[3])
            locations = provenance["locations"]
            index = bisect_right(locations, line, key=lambda loc: loc["firstLine"]) - 1
            if index < 0 or line > locations[index]["lastLine"] or line > source.lines:
                return self.error(404, "PDF text location not found")
            data, _ = registered_original(model, pdf_text[2])
            needle = source.read(line, 1)[0]
            try:
                match = locate_page_text(data, locations[index]["unit"], needle)
            except RuntimeError:
                return self.error(503, "PDF renderer is busy")
            return self.send(encode(dict(snapshotId=model.snapshot_id, page=locations[index]["unit"], **match)))
        pdf_ocr = re.fullmatch(r"/api/document-ocr/([a-f0-9]{64})/([A-Z][A-Z0-9_-]*)/([1-9][0-9]{0,4})", request_url.path)
        if pdf_ocr:
            from sael.core.document_source import registered_original
            from sael.core.pdf_ocr import recognize
            model = next((m for m in versions if m.snapshot_id == pdf_ocr[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            provenance = model.records.get(pdf_ocr[2], {}).get("documentSource")
            page = int(pdf_ocr[3])
            if (not provenance or provenance.get("format") != "pdf"
                    or page > len(provenance.get("locations", []))):
                return self.error(404, "PDF page not found")
            pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=1)
            if len(pairs) != 1 or pairs[0][0] != "language" or pairs[0][1] not in ("eng", "jpn", "jpn+eng"):
                return self.error(400, "Invalid OCR language")
            data, _ = registered_original(model, pdf_ocr[2])
            try:
                result = recognize(data, page, pairs[0][1])
            except RuntimeError as error:
                return self.error(503, str(error))
            except (ValueError, OSError):
                return self.error(422, "Local OCR failed")
            return self.send(encode(dict(snapshotId=model.snapshot_id, **result)))
        pdf_page = re.fullmatch(r"/api/document-page/([a-f0-9]{64})/([A-Z][A-Z0-9_-]*)/([1-9][0-9]{0,4})", request_url.path)
        if pdf_page:
            from sael.core.document_source import registered_original
            from sael.core.pdf_page_preview import render_page
            model = next((m for m in versions if m.snapshot_id == pdf_page[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            provenance = model.records.get(pdf_page[2], {}).get("documentSource")
            if request_url.query or not provenance or provenance.get("format") != "pdf":
                return self.error(404, "PDF not found")
            page = int(pdf_page[3])
            if page > len(provenance.get("locations", [])):
                return self.error(404, "PDF page not found")
            data, _ = registered_original(model, pdf_page[2])
            try:
                image = render_page(data, page)
            except RuntimeError:
                return self.error(503, "PDF renderer is busy")
            except ValueError:
                return self.error(422, "PDF page could not be rendered")
            return self.send(image, mime="image/png")
        original = re.fullmatch(r"/api/document-original/([a-f0-9]{64})/([A-Z][A-Z0-9_-]*)", request_url.path)
        if original:
            from sael.core.document_source import registered_original
            model = next((m for m in versions if m.snapshot_id == original[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            if request_url.query:
                return self.error(400, "Unexpected query")
            if not model.records.get(original[2], {}).get("documentSource"):
                return self.error(404, "Document not found")
            data, fmt = registered_original(model, original[2])
            return self.send(data, mime="application/pdf" if fmt == "pdf" else "application/octet-stream",
                             attachment="document.docx" if fmt == "docx" else None)
        paragraph = re.fullmatch(r"/api/document-paragraph/([a-f0-9]{64})/([A-Z][A-Z0-9_-]*)", request_url.path)
        if paragraph:
            from sael.core.document_source import docx_paragraph, registered_original
            model = next((m for m in versions if m.snapshot_id == paragraph[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=1)
            if len(pairs) != 1 or pairs[0][0] != "unit" or not re.fullmatch(r"[1-9][0-9]{0,4}", pairs[0][1]):
                return self.error(400, "Invalid paragraph")
            provenance = model.records.get(paragraph[2], {}).get("documentSource")
            if not provenance or provenance.get("format") != "docx":
                return self.error(404, "DOCX not found")
            unit = int(pairs[0][1])
            if unit > len(provenance["locations"]):
                return self.error(404, "Paragraph not found")
            data, _ = registered_original(model, paragraph[2])
            text = docx_paragraph(data, unit)
            return self.send(encode(dict(unit=unit, unitCount=len(provenance["locations"]), text=text,
                                         documentHash=provenance["hash"], snapshotId=model.snapshot_id)))
        document = re.fullmatch(r"/api/document-location/([a-f0-9]{64})/([A-Z][A-Z0-9_-]*)", request_url.path)
        if document:
            from bisect import bisect_right
            model = next((m for m in versions if m.snapshot_id == document[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=1)
            if len(pairs) != 1 or pairs[0][0] != "line" or not re.fullmatch(r"[1-9][0-9]{0,9}", pairs[0][1]):
                return self.error(400, "Invalid line")
            record = model.records.get(document[2], {})
            provenance = record.get("documentSource")
            if not provenance or document[2] not in model.sources:
                return self.error(404, "Document not found")
            line = int(pairs[0][1])
            locations = provenance["locations"]
            index = bisect_right(locations, line, key=lambda loc: loc["firstLine"]) - 1
            location = locations[index] if index >= 0 and line <= locations[index]["lastLine"] else None
            page_text = None
            source_current = False
            from sael.core.document_source import pdf_page_has_text, registered_original
            from source_index import Changed
            try:
                data, _ = registered_original(model, document[2])
                source_current = True
                if location and provenance["format"] == "pdf":
                    page_text = pdf_page_has_text(data, location["unit"])
            except (Changed, OSError, ValueError):
                source_current = False
            return self.send(encode(dict(path=provenance["path"], format=provenance["format"],
                                         location=location, documentHash=provenance["hash"],
                                         unitCount=len(locations),
                                         stale=not source_current, pageTextExtracted=page_text)))
        checkpoint = re.fullmatch(r"/api/browse/([a-f0-9]{64})/checkpoint-evidence/([A-Z][A-Z0-9_-]*)", request_url.path)
        if checkpoint:
            from sael.verification.checkpoint_evidence import CheckpointEvidence
            model = next((m for m in versions if m.snapshot_id == checkpoint[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=6)
                params = dict(pairs)
                if (len(params) != len(pairs) or set(params) - {"checkpoint", "start", "size", "filter", "group", "compact"}
                        or not re.fullmatch(r"[A-Z][A-Z0-9_-]*", params.get("checkpoint", ""))
                        or params.get("compact", "0") not in ("0", "1")
                        or ("group" in params and (params.get("filter") != "fail" or
                            not re.fullmatch(r"all|[0-9a-f]{64}", params["group"])))
                        or any(not params[k].isdecimal() or len(params[k]) > 10 for k in ("start", "size") if k in params)):
                    raise ValueError
                pattern = model.records.get(checkpoint[2], {})
                if (pattern.get("kind") != "VerificationPattern" or model.profile not in pattern.get("profiles", [])
                        or not any(cp["id"] == params["checkpoint"] for cp in pattern["expected"])):
                    return self.error(404, "Unknown checkpoint")
                with model.checkpoint_evidence_lock:
                    if model.checkpoint_evidence_index is None:
                        model.checkpoint_evidence_index = CheckpointEvidence(model)
                    index = model.checkpoint_evidence_index
                if "group" in params:
                    group = None if params["group"] == "all" else params["group"]
                    return self.send(encode(index.group_page(checkpoint[2], params["checkpoint"],
                        int(params.get("start", "0")), int(params.get("size", "20")), group)))
                return self.send(encode(index.page(checkpoint[2], params["checkpoint"],
                    int(params.get("start", "0")), int(params.get("size", "20")), params.get("filter"),
                    params.get("compact") == "1")))
            except ValueError:
                return self.error(400, "Invalid evidence page")
        coverage_view = re.fullmatch(r"/api/browse/([a-f0-9]{64})/functional-coverage/view", request_url.path)
        if coverage_view:
            import sael.verification.functional_coverage_api as functional_coverage_api
            model = next((m for m in versions if m.snapshot_id == coverage_view[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            status, body = functional_coverage_api.respond(model, request_url.query)
            return self.send(encode(body), status)
        measured = re.fullmatch(r"/api/browse/([a-f0-9]{64})/functional-coverage", request_url.path)
        if measured:
            from sael.verification.coverage_report import measurements
            model = next((m for m in versions if m.snapshot_id == measured[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=2)
            params = dict(pairs)
            if (len(params) != len(pairs) or set(params) - {"start", "size"} or
                    any(not v.isdecimal() or len(v) > 8 for v in params.values())):
                return self.error(400, "Invalid coverage page")
            start, size = int(params.get("start", "0")), int(params.get("size", "100"))
            if not 1 <= size <= 100:
                return self.error(400, "Invalid coverage page")
            with model.matrix_coverage_lock:
                if model.functional_coverage_rows is None:
                    model.functional_coverage_rows = list(measurements(model))
                rows = model.functional_coverage_rows
                return self.send(encode(dict(snapshotId=model.snapshot_id, total=len(rows), start=start,
                                             items=rows[start:start + size])))
        drill = re.fullmatch(r"/api/browse/([a-f0-9]{64})/coverage-dashboard/(members|export)", request_url.path)
        if drill:
            model = next((m for m in versions if m.snapshot_id == drill[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=6)
                params = dict(pairs)
                if len(params) != len(pairs) or set(params) - {"metric", "digest", "run", "requirement", "offset", "state"} or not params.get("digest"):
                    raise ValueError("Invalid coverage arguments")
                from sael.verification.coverage_drilldown import member_page, export_csv, scope_digest
                run = params.get("run") or None
                requirement = params.get("requirement")
                if requirement is not None and (model.records.get(requirement, {}).get("kind") != "Requirement"
                        or model.profile not in model.records[requirement].get("applicability", {}).get("profiles", [])):
                    raise ValueError("Unknown requirement")
                requirements = [requirement] if requirement is not None else None
                if not re.fullmatch(r"[0-9]{1,9}", params.get("offset", "0")) or (drill[2] == "export" and "offset" in params):
                    raise ValueError("Invalid coverage offset")
                with model.matrix_coverage_lock:
                    if drill[2] == "export":
                        if params["digest"] != scope_digest(model, run, requirements):
                            raise ValueError("scopeDigest mismatch")
                        data = dict(scopeDigest=params["digest"], csv=export_csv(model, params.get("metric"), run, requirements,
                                                                                state=params.get("state", "all")))
                    else:
                        data = member_page(model, params.get("metric"), run, requirements,
                                           expected_digest=params["digest"], offset=int(params.get("offset", "0")),
                                           state=params.get("state", "all"))
                return self.send(encode(dict(snapshotId=model.snapshot_id, data=data)))
            except ValueError as error:
                return self.error(409 if "scopeDigest mismatch" in str(error) else 400, str(error))
        board = re.fullmatch(r"/api/browse/([a-f0-9]{64})/coverage-dashboard", request_url.path)
        if board:
            from sael.verification.coverage_report import dashboard
            model = next((m for m in versions if m.snapshot_id == board[1]), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=1)
            params = dict(pairs)
            if len(params) != len(pairs) or set(params) - {"run"} or len(params.get("run", "")) > 200:
                return self.error(400, "Invalid coverage arguments")
            try:
                with model.matrix_coverage_lock:
                    result = dashboard(model, params.get("run") or None)
                return self.send(encode(result))
            except ValueError:
                return self.error(400, "Unknown run for this profile")
        coverage = re.fullmatch(r"/api/browse/([a-f0-9]{64})/matrix-coverage", request_url.path)
        if coverage:
            if request_url.query:
                return self.error(400, "Invalid coverage arguments")
            revision = coverage[1]
            model = next((m for m in versions if m.snapshot_id == revision), None)
            if model is None:
                return self.error(409, "Reload the snapshot")
            with model.matrix_coverage_lock:
                if model.matrix_coverage_summary is None:
                    from sael.verification.coverage_report import summary
                    model.matrix_coverage_summary = summary(model)
            return self.send(encode(dict(snapshotId=revision, profileId=model.profile,
                                         summary=model.matrix_coverage_summary)))
        edge_route = re.fullmatch(r"/api/browse/([a-f0-9]{64})/impact-edges/([A-Z][A-Z0-9_-]*)", request_url.path)
        if edge_route:
            revision, key = edge_route.groups()
            model = next((m for m in versions if m.snapshot_id == revision), None)
            if not model or not model.browse:
                return self.error(409, "Reload the snapshot")
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=13)
                params = dict(pairs)
                required = {"artifact", "first", "last", "state"}
                source = {"sourceArtifact", "sourceFirst", "sourceLast"}
                grouped = params.pop("grouped", "0")
                direct = params.pop("direct", "0")
                only_anchor = params.pop("onlyAnchor", None)
                selected_text = params.pop("traces", "")
                selected_traces = selected_text.split(",") if selected_text else []
                if len(selected_traces) > 256 or len(selected_text) > 32768 or any(
                        not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,127}", item) for item in selected_traces):
                    raise ValueError()
                if only_anchor is not None and not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,127}", only_anchor):
                    raise ValueError()
                excluded = []
                for name in ("excludeSource", "excludeDest"):
                    value = params.pop(name, "")
                    ids = value.split(",") if value else []
                    if len(value) > 4096 or len(ids) > 32 or any(
                            not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,127}", item) for item in ids):
                        raise ValueError()
                    excluded.append(ids)
                if (grouped not in ("0", "1") or direct not in ("0", "1") or len(pairs) != len(set(k for k, _ in pairs))
                        or set(params) not in (required, required | source)
                        or not re.fullmatch(r"[A-Z][A-Z0-9_-]*", params["artifact"])
                        or ("sourceArtifact" in params and not re.fullmatch(r"[A-Z][A-Z0-9_-]*", params["sourceArtifact"]))
                        or any(not params[n].isdecimal() or len(params[n]) > 10
                               for n in ("first", "last", "sourceFirst", "sourceLast") if n in params)):
                    raise ValueError()
                edges = model.browse.trace_edge_window(key, params["artifact"], int(params["first"]),
                    int(params["last"]), params["state"], params.get("sourceArtifact"),
                    int(params["sourceFirst"]) if "sourceFirst" in params else None,
                    int(params["sourceLast"]) if "sourceLast" in params else None, grouped == "1", direct == "1",
                    *excluded, only_anchor, selected_traces=selected_traces)
                return self.send(encode(edges))
            except KeyError:
                return self.error(404, "Unknown requirement")
            except ValueError:
                return self.error(400, "Invalid trace edge window")
        overview_route = re.fullmatch(r"/api/browse/([a-f0-9]{64})/impact-overview/([A-Z][A-Z0-9_-]*)", request_url.path)
        if overview_route:
            revision, rid = overview_route.groups()
            model = next((m for m in versions if m.snapshot_id == revision), None)
            if not model or not model.browse:
                return self.error(409, "Reload the snapshot")
            try:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=3)
                params = dict(pairs)
                if (len(params) != len(pairs) or set(params) != {"artifact", "hash", "state"}
                        or params["state"] not in {"all", "approved", "proposed"}):
                    raise ValueError()
                source = model.sources.get(params["artifact"])
                if not source or source.hash != params["hash"]:
                    return self.error(409, "Snapshot changed")
                buckets = model.browse.impact_overview(rid, params["artifact"], source.lines,
                    approved_only=params["state"] == "approved", proposed_only=params["state"] == "proposed")
                return self.send(encode(dict(artifactId=params["artifact"], contentHash=source.hash,
                                             lines=source.lines, buckets=buckets)))
            except KeyError:
                return self.error(404, "Unknown requirement")
            except ValueError:
                return self.error(400, "Invalid impact overview")
        route = re.fullmatch(r"/api/browse/([a-f0-9]{64})/(window|impact|impact-files|trace-dock|trace-dock-sources|impact-reasons|impact-ranges|source-ranges|source-files|source-locations|impact-step|verification|verification-ranges|verification-step|impact-anchor|source-map|anchor-page|anchor-catalog|selection-page|reverse-selection|anchor|relocate-anchor|relocate-anchors|anchor-traces|review-traces|review-target|review-targets|reverse|reverse-target|forward-target|reverse-batch|matrix|pattern|pattern-page|pattern-catalog|pattern-field|pattern-owners|trace|trace-preview|verified-traces|question-targets)(?:/([A-Z][A-Z0-9_-]*))?", request_url.path)
        if route:
            revision, action, key = route.groups()
            model = next((m for m in versions if m.snapshot_id == revision), None)
            # Eager snapshots have the same trace index, but no windowed catalog.
            shared_index = action in {"trace-dock", "trace-dock-sources", "impact-files", "source-files", "source-locations",
                                      "question-targets", "anchor-catalog", "pattern-catalog", "pattern-field",
                                      "reverse-target", "forward-target", "review-traces", "review-target", "review-targets", "anchor-traces"}
            if not model or (not model.browse and not shared_index and action not in {"relocate-anchor", "relocate-anchors"}):
                return self.error(409,"Reload the snapshot")
            index = (model.browse or model.trace_dock_index) if shared_index else model.browse
            def relocation_baseline(artifact, anchor, current):
                digest = anchor["snapshot"]["contentHash"]
                baseline = self.state.source_for(artifact, digest) or self.state.archive.get_normalized(artifact, digest)
                if baseline is None:
                    for prior in self.state.versions:
                        previous = prior.sources.get(artifact)
                        if previous and previous.lf_hash == digest:
                            baseline = self.state.source_for(artifact, previous.hash)
                            if baseline is not None:
                                break
                return current if baseline is None and current.lf_hash == digest else baseline

            if action == "relocate-anchors" and key:
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=1)
                    if len(pairs) != 1 or pairs[0][0] != "ids":
                        return self.error(400, "Expected anchor IDs")
                    ids = pairs[0][1].split(",")
                    if not 1 <= len(ids) <= 100 or len(set(ids)) != len(ids) or any(
                            not re.fullmatch(r"[A-Z][A-Z0-9_-]*", aid) for aid in ids):
                        return self.error(400, "Invalid anchor IDs")
                    if not versions or versions[0].snapshot_id != revision:
                        return self.error(409, "Reload the snapshot")
                    current = model.sources.get(key)
                    anchors = [(aid, model.records.get(aid)) for aid in ids]
                    if current is None or any(not a or a.get("kind") != "Anchor" or a.get("artifact") != key
                                              or a["locator"]["type"] != "range" for _, a in anchors):
                        return self.error(404, "Range anchor unavailable")
                    if len({a["snapshot"]["contentHash"] for _, a in anchors}) != 1:
                        return self.error(400, "Anchors require the same baseline")
                    if not self.state.relocation_slots.acquire(blocking=False):
                        return self.error(503, "Relocation busy")
                    try:
                        baseline = relocation_baseline(key, anchors[0][1], current)
                        if baseline is None:
                            return self.error(404, "Baseline source unavailable")
                        from sael.core.resolver import relocate_batch_from_baseline
                        data = relocate_batch_from_baseline(current, anchors, baseline)
                        if not self.state.versions or self.state.versions[0].snapshot_id != revision:
                            return self.error(409, "Reload the snapshot")
                        return self.send(encode(dict(artifactId=key, anchors=data, sourceStale=key in model.stale)))
                    finally:
                        self.state.relocation_slots.release()
                except (ValueError, OSError, source_index.Changed):
                    return self.error(409, "Source changed or baseline invalid")
            if action == "relocate-anchor" and key:
                if request_url.query:
                    return self.error(400, "Unexpected relocation parameters")
                if not versions or versions[0].snapshot_id != revision:
                    return self.error(409, "Reload the snapshot")
                anchor = model.records.get(key)
                if not anchor or anchor.get("kind") != "Anchor" or anchor["locator"]["type"] != "range":
                    return self.error(404, "Range anchor unavailable")
                artifact = anchor["artifact"]
                current = model.sources.get(artifact)
                if current is None:
                    return self.error(404, "Source unavailable")
                if not self.state.relocation_slots.acquire(blocking=False):
                    return self.error(503, "Relocation busy")
                try:
                    baseline = self.state.source_for(artifact, anchor["snapshot"]["contentHash"])
                    if baseline is None:
                        baseline = self.state.archive.get_normalized(artifact, anchor["snapshot"]["contentHash"])
                    if baseline is None:
                        # A Git LF anchor may have been pinned from a CRLF checkout.
                        for prior in self.state.versions:
                            previous = prior.sources.get(artifact)
                            if previous and previous.lf_hash == anchor["snapshot"]["contentHash"]:
                                baseline = self.state.source_for(artifact, previous.hash)
                                if baseline is not None:
                                    break
                    if baseline is None and current.lf_hash == anchor["snapshot"]["contentHash"]:
                        baseline = current
                    if baseline is None:
                        return self.error(404, "Baseline source unavailable")
                    from sael.core.resolver import relocate_from_baseline
                    data = relocate_from_baseline(current, anchor, baseline)
                    if not self.state.versions or self.state.versions[0].snapshot_id != revision:
                        return self.error(409, "Reload the snapshot")
                    return self.send(encode(dict(anchorId=key, artifactId=artifact,
                        sourceStale=artifact in model.stale, **data)))
                except (ValueError, OSError, source_index.Changed):
                    return self.error(409, "Source changed or baseline invalid")
                finally:
                    self.state.relocation_slots.release()
            if action == "anchor-catalog" and key:
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=2)
                    params = dict(pairs)
                    if (len(params) != len(pairs) or set(params) - {"q", "start"}
                            or not params.get("start", "0").isdecimal()
                            or len(params.get("start", "0")) > 10):
                        raise ValueError()
                    result = index.anchor_catalog_page(key, params.get("q", ""), int(params.get("start", "0")))
                except ValueError:
                    return self.error(400, "Invalid anchor catalog page")
                return self.send(encode(result))
            if action == "pattern-owners" and key:
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=1)
                    if pairs and (pairs[0][0] != "start" or not pairs[0][1].isdecimal() or len(pairs[0][1]) > 10):
                        raise ValueError()
                    page = index.pattern_owner_page(key, int(pairs[0][1]) if pairs else 0)
                except KeyError:
                    return self.error(404, "Unknown pattern")
                except ValueError:
                    return self.error(400, "Invalid pattern owner page")
                return self.send(encode(page))
            if action == "question-targets" and key:
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=2)
                    params = dict(pairs)
                    start = params.get("start", "0")
                    parent = params.get("parent")
                    if (len(params) != len(pairs) or set(params) - {"start", "parent"}
                            or not start.isdecimal() or len(start) > 10
                            or parent is not None and not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,127}", parent)):
                        raise ValueError()
                    page = (index.question_support_page(key, parent, model.valid_traces, int(start)) if parent
                            else index.question_targets_page(key, model.valid_traces, int(start)))
                except KeyError:
                    return self.error(404, "Unknown requirement")
                except ValueError:
                    return self.error(400, "Invalid question target page")
                return self.send(encode(page))
            if action == "verified-traces" and key:
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=1)
                    if pairs and (pairs[0][0] != "start" or not pairs[0][1].isdecimal() or len(pairs[0][1]) > 10):
                        raise ValueError()
                    page = index.verified_trace_page(key, int(pairs[0][1]) if pairs else 0)
                except KeyError:
                    return self.error(404, "Unknown requirement")
                except ValueError:
                    return self.error(400, "Invalid verified trace page")
                return self.send(encode(page))
            if action == "trace-preview" and key:
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=1)
                except ValueError:
                    return self.error(400, "Invalid trace preview")
                if pairs and (pairs[0][0] != "start" or not pairs[0][1].isdecimal() or len(pairs[0][1]) > 10):
                    return self.error(400, "Invalid trace preview")
                try:
                    page = index.trace_preview_page(key, int(pairs[0][1]) if pairs else 0)
                except KeyError:
                    return self.error(404, "Unknown trace")
                except ValueError:
                    return self.error(400, "Invalid trace preview")
                row = model.records[key]
                def build_preview():
                    def build_metadata():
                        trace = {k: v for k, v in row.items() if k != "anchors"}
                        return encode(dict(trace, **reviews.describe(model, row)))
                    metadata, _ = index.wire_cache.get(("trace-review-metadata", key), build_metadata)
                    return encode(dict(trace=json.loads(metadata), preview=page))
                raw, zipped = index.wire_cache.get(("trace-preview", key, page["start"]), build_preview)
                return self.send(raw, compressed_data=zipped)
            if action == "impact-reasons" and key:
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=2)
                except ValueError:
                    return self.error(400, "Invalid reason page")
                params = dict(pairs)
                anchor, start = params.get("anchor", ""), params.get("start", "0")
                if (len(params) != len(pairs) or set(params) - {"anchor", "start"}
                        or not re.fullmatch(r"[A-Z][A-Z0-9_-]*", anchor)
                        or not start.isdecimal() or len(start) > 10):
                    return self.error(400, "Invalid reason page")
                try:
                    return self.send(encode(index.impact_reason_page(key, anchor, int(start))))
                except KeyError:
                    return self.error(404, "Unknown requirement or anchor")
                except ValueError:
                    return self.error(400, "Invalid reason page")
            if action == "pattern-field" and key:
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=3)
                except ValueError:
                    return self.error(400, "Invalid pattern field page")
                params = dict(pairs)
                kind, field, start = params.get("kind"), params.get("field", ""), params.get("start", "0")
                if (len(params) != len(pairs) or set(params) - {"kind", "field", "start"}
                        or kind not in {"observed", "stimulus"}
                        or not re.fullmatch(r"[A-Z][A-Z0-9_-]*", field)
                        or not start.isdecimal() or len(start) > 10):
                    return self.error(400, "Invalid pattern field page")
                try:
                    return self.send(encode(index.pattern_field_page(key, kind, field, int(start))))
                except KeyError:
                    return self.error(404, "Unknown pattern")
                except ValueError:
                    return self.error(400, "Invalid pattern field page")
            if action == "pattern-catalog" and key:
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=5)
                    params = dict(pairs)
                    start = params.get('start', '0')
                    if (len(params) != len(pairs) or set(params) - {'q', 'sort', 'desc', 'start', 'scope'}
                            or params.get('desc', '0') not in {'0', '1'}
                            or params.get('scope', 'profile') not in {'profile', 'all'}
                            or not start.isdecimal() or len(start) > 10):
                        raise ValueError('Invalid catalog query')
                    from sael.verification.checkpoint_evidence import CheckpointEvidence
                    from sael.verification.pattern_catalog_evidence import summarize
                    with model.checkpoint_evidence_lock:
                        if model.checkpoint_evidence_index is None:
                            model.checkpoint_evidence_index = CheckpointEvidence(model)
                        evidence = model.checkpoint_evidence_index
                    page = index.pattern_catalog(key, params.get('q', ''),
                        params.get('sort', 'id'), params.get('desc') == '1', int(start),
                        model.profile if params.get('scope', 'profile') == 'profile' else None,
                        evidence=evidence, evidence_profile=model.profile, valid_traces=model.valid_traces)
                    for item in page['items']:
                        item['verification'] = summarize(index, evidence, item['id'], model.profile, model.valid_traces)
                    return self.send(encode(page))
                except KeyError:
                    return self.error(404, 'Unknown requirement')
                except ValueError:
                    return self.error(400, 'Invalid pattern catalog')
            if action == "pattern-page" and key:
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=3)
                except ValueError:
                    return self.error(400, "Invalid pattern page")
                params = dict(pairs)
                start = params.get("start", "0")
                pattern = params.get("pattern")
                if (len(params) != len(pairs) or set(params) - {"start", "pattern", "compact"}
                        or params.get("compact", "0") not in {"0", "1"}
                        or not start.isdecimal() or len(start) > 10
                        or pattern is not None and not re.fullmatch(r"[A-Z][A-Z0-9_-]*", pattern)):
                    return self.error(400, "Invalid pattern page")
                try:
                    if params.get("compact") == "1":
                        raw, zipped = index.wire_cache.get(("patterns", key, int(start), pattern),
                            lambda: encode(index.pattern_page(key, int(start), pattern)))
                        return self.send(raw, compressed_data=zipped)
                    page = index.pattern_page(key, int(start), pattern)
                    return self.send(encode(review_wire_page(model, page)))
                except KeyError:
                    return self.error(404, "Unknown requirement or pattern")
                except ValueError:
                    return self.error(400, "Invalid pattern page")
            if action == "impact-anchor" and key:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=1)
                anchor = dict(pairs).get("anchorId", "")
                if not re.fullmatch(r"[A-Z][A-Z0-9_-]*", anchor):
                    return self.error(400, "Invalid anchor")
                try:
                    return self.send(encode(index.impact_has_anchor(key, anchor)))
                except KeyError:
                    return self.error(404, "Unknown requirement")
            if action == "anchor" and key:
                if key not in index.anchors:
                    return self.error(404, "Unknown anchor")
                return self.send(encode(index.anchors[key]))
            if (action == 'selection-page' and key is None or action == 'reverse-selection'):
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=7)
                params = dict(pairs)
                required = {"artifact", "first", "column", "last", "endColumn"}
                if (len(params) != len(pairs) or not required <= set(params)
                        or set(params) - required - {"start", "size"}
                        or model.records.get(params["artifact"], {}).get("kind") != "Artifact"
                        or any(not params[k].isdecimal() or len(params[k]) > 10 for k in set(params) - {"artifact"})):
                    return self.error(400, "Invalid source selection")
                try:
                    coords = tuple(int(params[k]) for k in ("first", "column", "last", "endColumn"))
                    start, size = int(params.get("start", 0)), int(params.get("size", 20))
                    limit = 100 if action == "reverse-selection" else 64
                    if (min(coords) < 1 or coords[:2] >= coords[2:] or start > 10**9 or not 1 <= size <= limit):
                        raise ValueError("Invalid selection")
                    state = index.warm_selection(params["artifact"], coords)
                    if state != "ready":
                        return self.send(encode(dict(state=state)), status=202 if state == "building" else 429)
                    if action == 'reverse-selection' and key is not None:
                        page = index.reverse_selection_details(key, params['artifact'], *coords, start, size)
                    else:
                        method = index.reverse_selection if action == "reverse-selection" else index.selection_page
                        page = method(params["artifact"], *coords, start, size)
                    return self.send(encode(page))
                except SelectionBuildError as exc:
                    return self.error(503, str(exc))
                except ValueError:
                    return self.error(400, "Invalid source selection")
            if action in {"source-map", "anchor-page"} and key is None:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=6)
                params = dict(pairs)
                expected = {"artifact", "first", "last"} if action == "source-map" else {"artifact", "line", "start"}
                if (len(params) != len(pairs) or set(params) != expected
                        or not re.fullmatch(r"[A-Z][A-Z0-9_-]*", params["artifact"])
                        or any(not params[n].isdecimal() or len(params[n]) > 10 for n in expected - {"artifact"})):
                    return self.error(400, "Invalid source map")
                try:
                    if action == "source-map":
                        data = index.mapped_lines(params["artifact"], int(params["first"]), int(params["last"]))
                    else:
                        data = index.anchor_page(params["artifact"], int(params["line"]), int(params["start"]))
                    return self.send(encode(data))
                except ValueError:
                    return self.error(400, "Invalid source window")
            if action == "window" and key:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=1)
                params = dict(pairs)
                if len(params) != len(pairs) or set(params) - {"compact"} or params.get("compact", "0") not in {"0", "1"}:
                    return self.error(400, "Invalid window arguments")
                try:
                    if params.get("compact") == "1":
                        core_ms = None
                        def load_window():
                            nonlocal core_ms
                            started = time.perf_counter()
                            window = index.window(key)
                            core_ms = (time.perf_counter() - started) * 1000
                            return encode(window)
                        raw, zipped = index.wire_cache.get(("window", key), load_window)
                        timing = (f"window-core;dur={core_ms:.3f}" if core_ms is not None
                                  else 'window-core;dur=0;desc="wire-cache-hit"')
                        return self.send(raw, compressed_data=zipped, server_timing=timing)
                    started = time.perf_counter()
                    window = index.window(key)
                    core_ms = (time.perf_counter() - started) * 1000
                except KeyError:
                    pass
                else:
                    return self.send(encode(review_wire_page(model, window)),
                                     server_timing=f"window-core;dur={core_ms:.3f}")
            if action == "source-locations" and key:
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=2)
                    params = dict(pairs)
                    start, artifact = params.get("start", "0"), params.get("artifact", "")
                    if (len(params) != len(pairs) or set(params) - {"start", "artifact"}
                            or not re.fullmatch(r"0|[1-9][0-9]{0,9}", start)
                            or not re.fullmatch(r"[A-Z][A-Z0-9_-]*", artifact)):
                        raise ValueError("Invalid source locations query")
                    return self.send(encode(index.source_locations(key, artifact, int(start))))
                except KeyError:
                    return self.error(404, "Unknown requirement")
                except ValueError:
                    return self.error(400, "Invalid source locations query")
            if action == "source-files" and key:
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=2)
                    params = dict(pairs)
                    start = params.get("start", "0")
                    if len(params) != len(pairs) or set(params) - {"start", "q"} or not re.fullmatch(r"0|[1-9][0-9]{0,9}", start):
                        raise ValueError("Invalid source files query")
                    return self.send(encode(index.source_files(key, int(start), params.get("q", ""))))
                except KeyError:
                    return self.error(404, "Unknown requirement")
                except ValueError:
                    return self.error(400, "Invalid source files query")
            if action == "trace-dock-sources" and key:
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=2)
                    params = dict(pairs)
                    start = params.get("start", "0")
                    if (len(params) != len(pairs) or set(params) - {"start", "unresolved"}
                            or params.get("unresolved", "1") != "1"
                            or not re.fullmatch(r"0|[1-9][0-9]{0,9}", start)):
                        raise ValueError("Invalid source page")
                    if "unresolved" in params:
                        return self.send(encode(index.unresolved_sources(key, int(start))))
                    return self.send(encode(index.trace_dock_sources(key, int(start))))
                except KeyError:
                    return self.error(404, "Unknown requirement")
                except ValueError:
                    return self.error(400, "Invalid source page")
            if action == "trace-dock" and key:
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=4)
                    params = dict(pairs)
                    start = params.get("start", "0")
                    if (len(params) != len(pairs) or set(params) - {"start", "state", "q", "role"}
                            or not start.isdecimal() or len(start) > 10):
                        raise ValueError("Invalid trace dock page")
                    return self.send(encode(index.trace_dock_page(key, int(start), params.get("state", "all"),
                        params.get("q", ""), params.get("role", ""))))
                except KeyError:
                    return self.error(404, "Unknown requirement")
                except ValueError:
                    return self.error(400, "Invalid trace dock page")
            if action == "impact-files" and key:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=2)
                params = dict(pairs)
                start = params.get("start", "0")
                if (len(params) != len(pairs) or set(params) - {"start", "artifact"} or not start.isascii()
                        or not start.isdecimal() or len(start) > 10
                        or "artifact" in params and not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,127}", params["artifact"])):
                    return self.error(400, "Invalid impact file page")
                try:
                    if "artifact" in params:
                        return self.send(encode(index.impact_file_ranges(key, params["artifact"], int(start))))
                    return self.send(encode(index.impact_files(key, int(start))))
                except KeyError:
                    return self.error(404, "Unknown requirement or artifact")
                except ValueError:
                    return self.error(400, "Invalid impact file page")
            if action == "impact" and key:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=2)
                params = dict(pairs)
                start = params.get("start", "0")
                if len(params) != len(pairs) or set(params) - {"start"} or not start.isdecimal() or len(start) > 10:
                    return self.error(400, "Invalid impact page")
                try:
                    return self.send(encode(index.impact_page(key, int(start), include_ranges=False)))
                except KeyError:
                    return self.error(404, "Unknown requirement")
                except ValueError:
                    return self.error(400, "Invalid impact page")
            if action == "impact-step" and key:
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=3)
                    params = dict(pairs)
                    if (len(params) != len(pairs) or set(params) - {"anchor", "direction", "state"}
                            or params.get("direction") not in {"1", "-1"}
                            or params.get("state", "all") not in {"all", "proposed"}
                            or ("anchor" in params and not re.fullmatch(r"[A-Z][A-Z0-9_-]*", params["anchor"]))):
                        return self.error(400, "Invalid impact navigation")
                    return self.send(encode(index.impact_step(key, int(params["direction"]),
                        params.get("anchor"), params.get("state") == "proposed")))
                except KeyError:
                    return self.error(404, "Unknown requirement or anchor")
                except ValueError:
                    return self.error(400, "Invalid impact navigation")
            if action == "verification-step" and key:
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=3)
                    params = dict(pairs)
                    if (len(params) != len(pairs) or set(params) - {"kind", "anchor", "direction"}
                            or params.get("kind") not in {"sva", "checker", "coverage", "test", "uvm"}
                            or params.get("direction") not in {"1", "-1"}
                            or ("anchor" in params and not re.fullmatch(r"[A-Z][A-Z0-9_-]*", params["anchor"]))):
                        return self.error(400, "Invalid verification navigation")
                    return self.send(encode(index.verification_step(key, params["kind"],
                        params.get("anchor"), int(params["direction"]))))
                except KeyError:
                    return self.error(404, "Unknown requirement or anchor")
                except ValueError:
                    return self.error(400, "Invalid verification navigation")
            if action == "verification" and key:
                try:
                    params = dict(parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=1))
                    if set(params) - {"kind"} or params.get("kind") not in {None, "sva", "assertions", "tests"}:
                        return self.error(400, "Invalid verification kind")
                    return self.send(encode(index.verification_page(key, params.get("kind"))))
                except KeyError:
                    return self.error(404, "Unknown requirement")
            if action in {"impact-ranges", "verification-ranges", "source-ranges"} and key:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=10)
                params = dict(pairs)
                if (len(params) != len(pairs) or set(params) - {"artifact", "first", "last", "columns", "columnFirst", "columnLast", "format", "kind", "approved", "proposed", "includeNext"}
                        or not {"artifact", "first", "last"} <= set(params)
                        or not re.fullmatch(r"[A-Z][A-Z0-9_-]*", params["artifact"])
                        or ("kind" in params and (action != "verification-ranges" or params["kind"] not in {"sva", "assertions", "tests"}))
                        or ("approved" in params and params["approved"] != "1")
                        or ("approved" in params and action == "source-ranges")
                        or ("proposed" in params and (params["proposed"] != "1" or action != "impact-ranges" or "approved" in params))
                        or ("includeNext" in params and (params["includeNext"] != "1" or "columns" not in params
                            or params.get("format") != "f64le" or "columnFirst" in params or "columnLast" in params))
                        or params.get("format", "full") not in {"full", "span4", "f64le"}
                        or any(not params[n].isdecimal() or len(params[n]) > 10 for n in set(params) - {"artifact", "format", "kind", "approved", "proposed", "includeNext"})):
                    return self.error(400, "Invalid source range")
                try:
                    fmt = params.get("format", "full")
                    def build_ranges():
                        ranges = index.impact_ranges(key, params["artifact"],
                            int(params["first"]), int(params["last"]),
                            int(params["columns"]) if "columns" in params else None,
                            int(params["columnFirst"]) if "columnFirst" in params else None,
                            int(params["columnLast"]) if "columnLast" in params else None,
                            verification=action == "verification-ranges", artifact_kind=params.get("kind"),
                            approved_only=params.get("approved") == "1", proposed_only=params.get("proposed") == "1",
                            binary=fmt == "f64le", include_next=params.get("includeNext") == "1",
                            source_only=action == "source-ranges")
                        if fmt == "f64le":
                            return ranges
                        if fmt == "span4":
                            from sael.server.browse import pack_display_spans
                            ranges = pack_display_spans(ranges)
                        return encode(ranges)
                    # The index belongs to one immutable snapshot. Share the
                    # encoded window across overlapping requests and warm scrolls.
                    cache_key = (action, key, tuple(sorted(params.items())))
                    raw, zipped = index.wire_cache.get(cache_key, build_ranges)
                    return self.send(raw, mime="application/octet-stream" if fmt == "f64le" else "application/json",
                                     compressed_data=zipped)
                except KeyError:
                    return self.error(404, "Unknown requirement")
                except ValueError:
                    return self.error(400, "Invalid source range")
            if action == "matrix" and key is None:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=9)
                params = dict(pairs)
                if len(params) != len(pairs) or set(params) - {"term", "flag", "flags", "match", "order", "start", "size", "ticket", "searchId"}:
                    return self.error(400, "Invalid matrix arguments")
                if "searchId" in params and not re.fullmatch(r"[a-f0-9]{32}", params["searchId"]):
                    return self.error(400, "Invalid search ID")
                if (len(params.get("term", "")) > 512 or len(params.get("flag", "")) > 64 or
                        len(params.get("flags", "")) > 1024 or params.get("match", "all") not in ("all", "any") or
                        params.get("order", "source") not in ("source", "requirement", "gaps")):
                    return self.error(400, "Matrix filter is too long")
                for name, default in (("start", "0"), ("size", "100"), ("ticket", "0")):
                    value = params.get(name, default)
                    if not value.isdecimal() or len(value) > 10:
                        return self.error(400, "Invalid matrix page")
                    params[name] = int(value)
                if params["size"] > 100:
                    return self.error(400, "Invalid matrix page")
                try:
                    return self.send(encode(index.matrix_page(model.profile, **params)))
                except MatrixBusy:
                    return self.error(429, "Matrix search is busy")
                except MatrixCancelled:
                    return self.error(409, "Matrix search canceled")
                except ValueError:
                    return self.error(400, "Invalid matrix filter")
            if action == "review-target" and key:
                from sael.review.target_queue import review_target
                try:
                    return self.send(encode(review_target(model, key)))
                except KeyError:
                    return self.error(404, "Unknown review target")
            if action == "review-targets" and key is None:
                from sael.review.target_queue import review_target_page
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=5)
                    params = dict(pairs)
                    if len(params) != len(pairs) or set(params) - {"q", "state", "kind", "start", "size"}:
                        raise ValueError()
                    values = [params.get("start", "0"), params.get("size", "20")]
                    if any(not value.isdecimal() or len(value) > 10 for value in values):
                        raise ValueError()
                    page = review_target_page(model, params.get("q", ""), params.get("state", "proposed"),
                                              params.get("kind", "all"), *map(int, values))
                    return self.send(encode(page))
                except ValueError:
                    return self.error(400, "Invalid review target page")
            if action == "pattern" and key in index.patterns:
                return self.send(encode(review_wire_records(model, [index.patterns[key]])[0]))
            if action == "reverse" and key:
                return self.send(encode(index.reverse(key)))
            if action in {"reverse-target", "forward-target"} and key:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=2)
                params = dict(pairs)
                values = [params.get("start", "0"), params.get("size", "20")]
                if (len(params) != len(pairs) or set(params) - {"start", "size"} or
                        any(not value.isdecimal() or len(value) > 10 for value in values)):
                    return self.error(400, "Invalid reverse target page")
                from sael.traceability.artifact_reverse import reverse_target_page, forward_target_page
                try:
                    operation = reverse_target_page if action == "reverse-target" else forward_target_page
                    page = operation(index, key, *map(int, values))
                except KeyError:
                    return self.error(404, "Unknown reverse target")
                except ValueError:
                    return self.error(400, "Invalid reverse target page")
                return self.send(encode(page))
            if action == "review-traces" and key is None:
                try:
                    pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=5)
                    params = dict(pairs)
                    if len(params) != len(pairs) or set(params) - {"q", "state", "start", "size", "relation"}:
                        raise ValueError()
                    values = [params.get("start", "0"), params.get("size", "20")]
                    if any(not value.isdecimal() or len(value) > 10 for value in values):
                        raise ValueError()
                    page = index.review_trace_page(params.get("q", ""), params.get("state", "proposed"),
                                                   *map(int, values), relation=params.get("relation"))
                except ValueError:
                    return self.error(400, "Invalid review trace page")
                return self.send(encode(page))
            if action == "anchor-traces" and key:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=2)
                params = dict(pairs)
                if len(params) != len(pairs) or set(params) - {"start", "size"}:
                    return self.error(400, "Invalid anchor trace arguments")
                values = [params.get("start", "0"), params.get("size", "20")]
                if any(not value.isdecimal() or len(value) > 10 for value in values):
                    return self.error(400, "Invalid anchor trace page")
                try:
                    page = index.anchor_trace_page(key, *map(int, values))
                except ValueError:
                    return self.error(400, "Invalid anchor trace page")
                return self.send(encode(page))
            if action == "reverse-batch" and key is None:
                pairs = parse_qsl(request_url.query, keep_blank_values=True, max_num_fields=4)
                params = dict(pairs)
                if len(params) != len(pairs) or set(params) - {"ids", "start", "size"}:
                    return self.error(400, "Invalid reverse arguments")
                packed = params.get("ids", "")
                ids = packed.split(",") if packed else []
                if (len(packed) > 8192 or not 1 <= len(ids) <= 64
                        or any(not re.fullmatch(r"[A-Z][A-Z0-9_-]*", anchor) for anchor in ids)):
                    return self.error(400, "Invalid anchor batch")
                if len(set(ids)) != len(ids):
                    return self.error(400, "Duplicate anchor")
                for name, default in (("start", "0"), ("size", "100")):
                    value = params.get(name, default)
                    if not value.isdecimal() or len(value) > 10:
                        return self.error(400, "Invalid reverse page")
                    params[name] = int(value)
                if params["size"] > 100:
                    return self.error(400, "Invalid reverse page")
                return self.send(encode(index.reverse_many(ids, start=params["start"], size=params["size"])))
            if action == "trace" and key in model.records and model.records[key]["kind"]=="Trace":
                row = model.records[key]
                return self.send(encode(dict(row, **reviews.describe(model,row))))
            return self.error(404,"Unknown entity")
        match = re.fullmatch(r"/api/range/([A-Za-z0-9_-]+)/([a-f0-9]{64})/([0-9]{1,12})/([0-9]{1,12})/([0-9]{1,12})/([0-9]{1,12})", self.path)
        if match:
            key, expected, *coordinates = match.groups()
            src = self.state.source_for(key, expected)
            if src:
                try:
                    return self.send(encode(dict(text=src.range_text(*map(int, coordinates)))))
                except (ValueError, UnicodeError):
                    return self.error(400, "Invalid or oversized source range")
            return self.error(409, "Snapshot changed")
        match = re.fullmatch(r"/api/lines/([A-Za-z0-9_-]+)/([a-f0-9]{64})/([0-9]{1,12})", self.path)
        if match:
            key, expected, first = match.groups()
            src = self.state.source_for(key, expected)
            if src:
                raw, zipped = self.state.source_lines(src, int(first))
                return self.send(raw, compressed_data=zipped)
            return self.error(409,"Snapshot changed")
        if self.path.startswith("/api/v1/"):
            from sael.server.api_read import View
            url = urlsplit(self.path)
            generic_job_route = re.fullmatch(r"/api/v1/jobs/([A-Za-z0-9_-]{1,128})", url.path)
            if generic_job_route:
                pairs = parse_qsl(url.query, keep_blank_values=True, max_num_fields=3)
                params = dict(pairs)
                if len(params) != len(pairs) or set(params) != {"snapshot", "profile"} or not all(params.values()):
                    return self.error(400, "Job lookup requires exactly snapshot and profile")
                try:
                    snapshot_id, profile_id, job = self.state.generic_job(generic_job_route.group(1),
                                                                          params["snapshot"], params["profile"])
                except self.state.NoSuchJob:
                    return self.error(404, "Unknown job")
                except Changed:
                    return self.error(409, "Reload the snapshot")
                return self.send(encode(dict(snapshotId=snapshot_id, profileId=profile_id, data=job,
                                             diagnostics=[], nextCursor=None)))
            index_job_route = re.fullmatch(r"/api/v1/index/jobs/([A-Z][A-Z0-9_-]*)", url.path)
            if index_job_route:
                if url.query:
                    return self.error(400, "Index job lookup does not accept a query")
                result = self.state.index_job(index_job_route.group(1))
                return self.send(encode(dict(data=result)))
            range_route = re.fullmatch(r"/api/v1/tasks/(rtl|requirements)/jobs/([A-Z][A-Z0-9_-]*)/ranges", url.path)
            result_route = re.fullmatch(r"/api/v1/tasks/rtl/jobs/([A-Z][A-Z0-9_-]*)/results", url.path)
            if result_route:
                pairs = parse_qsl(url.query, keep_blank_values=True, max_num_fields=5)
                params = dict(pairs)
                if (len(params) != len(pairs) or set(params) - {"snapshot", "kind", "start", "size", "cursor"}
                        or not params.get("snapshot") or params.get("kind") not in {"proposals", "unresolved"}
                        or any(not re.fullmatch(r"[0-9]{1,10}", params[k]) for k in ("start", "size") if k in params)):
                    return self.error(400, "Invalid result page")
                with self.state.task_lock:
                    self.state.task_job(result_route[1], params["snapshot"], compact=True)
                    job = self.state.task_jobs[result_route[1]]
                    if (getattr(job.get("_task"), "kind", None) != "propose_rtl_links"
                            or job["state"] not in {"completed", "canceled", "stale"}
                            or not (job.get("data") or {}).get("resultStoreVersion")):
                        return self.error(409, "Result pages are unavailable")
                    page = self.state.rtl_results.page(result_route[1], params["kind"],
                        int(params.get("start", 0)), int(params.get("size", 50)), params.get("cursor"))
                return self.send(encode(dict(data=page)))
            if range_route:
                pairs = parse_qsl(url.query, keep_blank_values=True, max_num_fields=3)
                params = dict(pairs)
                if (len(params) != len(pairs) or set(params) - {"snapshot", "start", "size"}
                        or not params.get("snapshot") or any(not re.fullmatch(r"[0-9]{1,10}", params[k])
                            for k in ("start", "size") if k in params)):
                    return self.error(400, "Invalid range page")
                with self.state.task_lock:
                    self.state.task_job(range_route[2], params["snapshot"], compact=True)
                    job = self.state.task_jobs[range_route[2]]
                    expected = "propose_rtl_links" if range_route[1] == "rtl" else "extract_requirement"
                    kind = job.get("taskKind") or getattr(job.get("_task"), "kind", None)
                    if kind != expected:
                        return self.error(404, "Task kind mismatch")
                    page = _rtl_job_range_page(job, int(params.get("start", 0)), int(params.get("size", 50)))
                return self.send(encode(dict(data=page)))
            task_job_route = re.fullmatch(r"/api/v1/tasks/(?:rtl|patterns|requirements|reviews|checkpoints|impacts)/jobs/([A-Z][A-Z0-9_-]*)", url.path)
            if task_job_route:
                pairs = parse_qsl(url.query, keep_blank_values=True, max_num_fields=3)
                params = dict(pairs)
                if (len(params) != len(pairs) or "snapshot" not in params
                        or set(params) - {"snapshot", "compact", "progress"}
                        or params.get("compact", "0") not in {"0", "1"}
                        or params.get("progress", "0") not in {"0", "1"}):
                    return self.error(400, "snapshot is required")
                if params.get("progress") == "1":
                    if not url.path.startswith("/api/v1/tasks/rtl/") or "compact" in params:
                        return self.error(400, "Invalid progress request")
                    return self.send(encode(dict(data=self.state.rtl_job_progress(task_job_route.group(1), params["snapshot"]))))
                if url.path.startswith("/api/v1/tasks/rtl/") and params.get("compact") == "1":
                    raw, zipped = self.state.compact_rtl_job_wire(task_job_route.group(1), params["snapshot"])
                    return self.send(raw, compressed_data=zipped)
                result = self.state.task_job(task_job_route.group(1), params["snapshot"], params.get("compact") == "1")
                return self.send(encode(dict(snapshotId=result["snapshotId"],
                    profileId=result["profileId"], data=result, diagnostics=[], nextCursor=None)))
            plan_route = re.fullmatch(r"/api/v1/tasks/(rtl|requirements)/plans/([A-Z][A-Z0-9_-]*)", url.path)
            if plan_route:
                pairs = parse_qsl(url.query, keep_blank_values=True, max_num_fields=5)
                params = dict(pairs)
                if (len(params) != len(pairs) or set(params) - {"snapshot", "start", "size", "assignment", "unprocessed"}
                        or params.get("unprocessed", "0") not in {"0", "1"}
                        or not params.get("snapshot") or any(
                            not re.fullmatch(r"[0-9]{1,10}", params[k])
                            for k in ("start", "size", "assignment") if k in params)):
                    return self.error(400, "Invalid plan page")
                with self.state.task_lock:
                    entry = self.state.task_plans.get(plan_route[2])
                    expected = "propose_rtl_links" if plan_route[1] == "rtl" else "extract_requirement"
                    if not entry or entry[1].snapshot_id != params["snapshot"] or entry[1].kind != expected:
                        return self.error(409, "Plan is unavailable")
                    page = _rtl_plan_page(entry[2], self.state.task_adapters, int(params.get("start", 0)),
                        int(params.get("size", 50)), int(params["assignment"]) if "assignment" in params else None,
                        params.get("unprocessed") == "1")
                return self.send(encode(dict(data=page)))
            pairs = parse_qsl(url.query,keep_blank_values=True,max_num_fields=24)
            params = dict(pairs)
            if len(params) != len(pairs):
                return self.error(400,"Duplicate argument")
            if not versions:
                return self.error(409,"Load snapshot first")
            if url.path == "/api/v1/rtl-candidates":
                direct = {"snapshot", "artifact", "module", "symbol", "mode"}
                trace = {"snapshot", "artifact", "module", "requirement"}
                condition = trace | {"condition"}
                deferred = trace | {"deferChecks"}
                candidate_check = trace | {"checkSignal", "checkStart", "checkEnd"}
                check_page = candidate_check | {"checkOffset"}
                if (set(params) not in (direct, trace, condition, deferred, candidate_check, check_page)
                        or any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]{0,255}", params[k])
                               for k in (("module", "symbol") if set(params) == direct else
                                         ("module", "checkSignal") if set(params) in (candidate_check, check_page) else ("module",)))
                        or set(params) == direct and params["mode"] not in ("write", "read", "control", "upstream", "downstream")
                        or set(params) in (trace, condition, deferred, candidate_check, check_page) and not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,127}", params["requirement"])
                        or set(params) == deferred and params["deferChecks"] != "1"
                        or set(params) in (candidate_check, check_page) and any(not re.fullmatch(r"[0-9]{1,18}", params[k])
                                                                  for k in ("checkStart", "checkEnd"))
                        or set(params) == check_page and not re.fullmatch(r"[0-9]{1,7}", params["checkOffset"])
                        or set(params) == condition and not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", params["condition"])):
                    return self.error(400, "Invalid RTL candidate query")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                art = params["artifact"]
                if (model is None or art not in model.sources
                        or model.sources[art].path.suffix.lower() not in (".sv", ".svh", ".v")):
                    return self.error(409, "RTL snapshot unavailable")
                if not self.state.search_slots.acquire(blocking=False):
                    return self.error(429, "RTL search is busy")
                try:
                    from sael.analysis.rtl_candidate_search import RtlCandidateIndex, acceptance_bundles, acceptance_signal_index
                    module = params["module"]
                    index = model.rtl_candidate_indexes.get_or_build((art, module), lambda:
                        RtlCandidateIndex(model.sv_module_index(art, module), art, model.snapshot_id, model.profile, module))
                    if set(params) == direct and params["mode"] in ("upstream", "downstream"):
                        return self.send(encode(index.trace(params["symbol"], params["mode"], module,
                            snapshot_id=model.snapshot_id, profile_id=model.profile)))
                    if set(params) in (trace, condition, deferred, candidate_check, check_page):
                        requirement = model.records.get(params["requirement"])
                        if (not requirement or requirement["kind"] != "Requirement"
                                or model.profile not in requirement["applicability"]["profiles"]):
                            return self.error(409, "Requirement unavailable in profile")
                        acceptance = requirement.get("acceptance", [])
                        from sael.core.spec_expression import describe_acceptance, acceptance_references, acceptance_search_limits
                        if set(params) in (candidate_check, check_page):
                            signal = params["checkSignal"]
                            candidate = index.write_candidate(signal, module, int(params["checkStart"]), int(params["checkEnd"]))
                            if candidate is None:
                                return self.error(409, "Indexed write candidate unavailable")
                            from sael.analysis.boolean_trace_check import assignment_source, check_assignment, check_four_state
                            span = candidate["span"]
                            quote = model.sources[art].range_text(span["startLine"], span["startColumn"],
                                span["endLine"], span["endColumn"], 4096)
                            quote = assignment_source(quote, candidate["assignmentForm"])
                            widths = index.widths_for(candidate["symbol"])
                            offset = int(params.get("checkOffset", "0"))
                            if offset > 1_000_000:
                                return self.error(400, "Invalid acceptance offset")
                            selected, next_offset = acceptance_signal_index(model, requirement['id'], acceptance).page(signal, offset)
                            checks = []
                            for ac in selected:
                                result = check_assignment(ac["condition"], ac["expected"], quote, signal_widths=widths)
                                result["fourState"] = check_four_state(ac["condition"], ac["expected"], quote,
                                                                       signal_widths=widths)
                                checks.append(dict(acceptanceId=ac["id"], **result))
                            return self.send(encode(dict(snapshotId=model.snapshot_id, checks=checks, nextOffset=next_offset)))
                        if set(params) == condition:
                            ac = next((a for a in acceptance if a["id"] == params["condition"]), None)
                            if ac is None:
                                return self.error(409, "Acceptance unavailable")
                            refs = acceptance_references([ac], [describe_acceptance(ac)])
                            symbols = sorted(s for s, ref in refs.items() if "condition" in ref["roles"])
                            if len(symbols) > 32:
                                return self.error(409, "Condition exceeds signal search budget")
                            pages = [index.related_conditions(symbols, mode, module) for mode in ("read", "control")] if symbols else []
                            from sael.analysis.boolean_trace_check import check_hypothetical_assignment
                            checked = four_checked = 0
                            for page in pages:
                                for candidate in page["candidates"]:
                                    if candidate["assignmentForm"] not in ("continuous_statement", "continuous_expression"):
                                        continue
                                    if checked >= 20:
                                        candidate["hypothesis"] = dict(status="unknown", reason="Boolean check budget exceeded")
                                        continue
                                    checked += 1
                                    span = candidate["span"]
                                    try:
                                        quote = model.sources[art].range_text(span["startLine"], span["startColumn"],
                                            span["endLine"], span["endColumn"], 4096)
                                        result = check_hypothetical_assignment(ac["condition"], ac["expected"], quote,
                                            candidate["assignmentForm"], four_state=four_checked < 8,
                                            signal_widths=index.widths_for(candidate["symbol"]))
                                        if "fourState" in result:
                                            four_checked += 1
                                        elif result["status"] == "consistent_two_state":
                                            result["fourState"] = dict(status="unknown", reason="Four-state check budget exceeded")
                                    except ValueError:
                                        result = dict(status="unknown", reason="Source range exceeds check budget")
                                    candidate["hypothesis"] = result
                            return self.send(encode(dict(requirementId=requirement["id"], acceptanceId=ac["id"],
                                snapshotId=model.snapshot_id, symbols=symbols, pages=pages,
                                evidence="syntax_identifier_overlap")))
                        conditions = [describe_acceptance(ac) for ac in acceptance]
                        references = acceptance_references(acceptance, conditions)
                        signals = sorted(references)
                        valid = [s for s in signals if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]{0,255}", s)]
                        if len(valid) > 32:
                            return self.error(409, "Requirement exceeds signal search budget")
                        groups = []
                        for signal in valid:
                            for mode in ("write", "read", "control"):
                                page = index.search([signal], mode, snapshot_id=model.snapshot_id,
                                    profile_id=model.profile, scope=module, limit=5)
                                groups.append(dict(signal=signal, mode=mode, **page,
                                    acceptanceIds=references[signal]["acceptanceIds"],
                                    signalRoles=references[signal]["roles"]))
                        sources = []
                        for anchor_id in requirement["sourceAnchors"]:
                            anchor = model.records.get(anchor_id)
                            span = model.anchor_spans.get(anchor_id)
                            if anchor and span and anchor_id in model.resolved:
                                sources.append(dict(anchorId=anchor_id, artifact=anchor["artifact"], span=span))
                        from sael.analysis.boolean_trace_check import assignment_source, check_assignment, check_four_state
                        checks = four_checks = 0
                        for group in (() if set(params) == deferred else groups):
                            if group["mode"] != "write":
                                continue
                            for candidate in group["candidates"]:
                                candidate["checks"] = []
                                for ac in acceptance:
                                    if (ac["id"] not in group["acceptanceIds"] or
                                            group["signal"] not in ac["observables"] and not any(
                                                d["acceptanceId"] == ac["id"] and d["expected"]["kind"] == "observed_equality"
                                                and d["expected"]["target"]["text"] == group["signal"] for d in conditions)):
                                        continue
                                    if checks >= 64:
                                        candidate["checks"].append(dict(acceptanceId=ac["id"], status="unknown",
                                            reason="Boolean check budget exceeded"))
                                        continue
                                    checks += 1
                                    span = candidate["span"]
                                    try:
                                        quote = model.sources[art].range_text(span["startLine"], span["startColumn"],
                                            span["endLine"], span["endColumn"], 4096)
                                        quote = assignment_source(quote, candidate["assignmentForm"])
                                        widths = index.widths_for(candidate["symbol"])
                                        result = check_assignment(ac["condition"], ac["expected"], quote,
                                                                  signal_widths=widths)
                                        if result["status"] in ("consistent_two_state", "unknown"):
                                            if four_checks < 16:
                                                result["fourState"] = check_four_state(ac["condition"], ac["expected"], quote,
                                                                                       signal_widths=widths)
                                                four_checks += 1
                                            else:
                                                result["fourState"] = dict(status="unknown", reason="Four-state budget exceeded")
                                    except ValueError:
                                        result = dict(status="unknown", reason="Source range exceeds check budget")
                                    candidate["checks"].append(dict(acceptanceId=ac["id"], **result))
                        per_acceptance = {ac["id"]: acceptance_references([ac], [description])
                                          for ac, description in zip(acceptance, conditions)}
                        return self.send(encode(dict(requirementId=requirement["id"],
                            sourceAnchors=requirement["sourceAnchors"], sources=sources, acceptance=acceptance,
                            conditions=conditions,
                            groups=groups, checksDeferred=set(params) == deferred,
                            bundles=acceptance_bundles(per_acceptance, groups, [a["id"] for a in acceptance],
                                snapshot_id=model.snapshot_id, profile_id=model.profile,
                                descriptions={d['acceptanceId']: acceptance_search_limits(d) for d in conditions}),
                            unresolvedSignals=[s for s in signals if s not in valid],
                            evidence="observable_name_and_syntax_only", snapshotId=model.snapshot_id)))
                    result = index.search([params["symbol"]], params["mode"], snapshot_id=model.snapshot_id,
                                          profile_id=model.profile, scope=module)
                    return self.send(encode(result))
                except (ValueError, OSError, source_index.Changed):
                    return self.error(409, "RTL candidate index unavailable")
                finally:
                    self.state.search_slots.release()
            if url.path == "/api/v1/gaps":
                allowed = {"snapshot", "start", "size", "group", "code", "q", "state", "assignee"}
                if (not {"snapshot", "start", "size"} <= set(params) or not set(params) <= allowed
                        or any(not params[k].isascii() or not params[k].isdecimal() or len(params[k]) > 10
                               for k in ("start", "size"))
                        or not 1 <= int(params["size"]) <= 100
                        or params.get("group", "undefined") not in (
                            "undefined", "basis_unconfirmed", "conflict", "unknown", "spec_missing", "other")
                        or not re.fullmatch(r"[a-z_]{0,40}", params.get("code", ""))
                        or params.get("state", "all") not in ("all", "candidate", "confirmed", "rejected", "stale")
                        or len(params.get("assignee", "")) > 100
                        or len(params.get("q", "")) > 100):
                    return self.error(400, "Invalid gap arguments")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot unavailable")
                try:
                    from sael.combination.interaction_preview import gap_candidates
                    from sael.combination.formal_gap_read import registered_gap_page_basis, registered_gap_reviews
                    formal = registered_gap_page_basis(model)
                    try:
                        all_records = gap_candidates(model)
                    except FileNotFoundError:
                        if not formal:
                            raise
                        all_records = []
                    formal_ids = {g["id"] for g in formal}
                    all_records = [g for g in all_records if g["id"] not in formal_ids] + formal
                    import sael.analysis.gap_workbench as gap_workbench
                    all_records += gap_workbench.archived_gaps(model, all_records)
                    needle = params.get("q", "").casefold()
                    states = gap_workbench.review_states(model, [g for g in all_records if not g.get("formal")])
                    formal_states = registered_gap_reviews(model, formal) if formal else {}
                    states.update(formal_states)
                    for gap in formal:
                        gap['reviewState'] = formal_states.get(gap['id'], {}).get('review', 'candidate')
                        gap['disposition'] = formal_states.get(gap['id'], {}).get('disposition')
                    review_of = {g["id"]: states.get(g["id"], {}).get("review", "candidate") for g in all_records}
                    records = [g for g in all_records
                               if (not params.get("group") or g["group"] == params["group"])
                               and (not params.get("code") or g.get("code") == params["code"])
                               and (params.get("state", "all") == "all" or review_of[g["id"]] == params["state"])
                               and (not params.get("assignee")
                                    or states.get(g["id"], {}).get("assignee") == params["assignee"])
                               and (not needle or needle in " ".join(
                                   [g["id"], g["group"], str(g.get("code", ""))] + g.get("caseRefs", [])
                                   + g.get("expectationRefs", []) + g.get("sourceAnchorRefs", [])).casefold())]
                    review_counts = gap_workbench.review_counts(model, [g for g in all_records if not g.get("formal")])
                    review_counts["confirmed"] += sum(g.get("reviewState") == "confirmed" for g in formal)
                    review_counts["resolved"] += sum(g.get("reviewState") == "confirmed" and
                                                     g.get("disposition") == "resolved" for g in formal)
                    review_counts["acceptedRisk"] += sum(g.get("reviewState") == "confirmed" and
                                                         g.get("disposition") == "accepted_risk" for g in formal)
                    review_counts["candidate"] = sum(review_of[g["id"]] == "candidate"
                                                     for g in all_records)
                    review_counts["undecided"] = sum(review_of[g["id"]] == "stale"
                                                     for g in all_records)
                except FileNotFoundError:
                    return self.error(404, "Interaction preview unavailable")
                start, size = int(params["start"]), int(params["size"])
                counts = {}
                for item in all_records:
                    counts[item["group"]] = counts.get(item["group"], 0) + 1
                return self.send(encode(dict(
                    snapshotId=model.snapshot_id, total=len(records), counts=counts,
                    next=start + size if start + size < len(records) else None,
                    gaps=records[start:start + size], **review_counts)))
            if url.path == "/api/v1/gap-impact-page":
                if (set(params) != {"snapshot", "gap", "collection", "offset"}
                        or not re.fullmatch(r"GAP-[A-F0-9]{16}", params.get("gap", ""))
                        or not params.get("offset", "").isascii() or not params["offset"].isdecimal()
                        or len(params["offset"]) > 7):
                    return self.error(400, "Invalid gap impact context")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot unavailable")
                import sael.analysis.gap_workbench as gap_workbench
                try:
                    return self.send(encode(gap_workbench.impact_page(
                        model, params["gap"], params["collection"], int(params["offset"]))))
                except (KeyError, ValueError, OSError, sqlite3.Error):
                    return self.error(409, "Gap impact unavailable")
            if url.path == "/api/v1/gap-review":
                if (not {"snapshot", "gap"} <= set(params) or not set(params) <= {"snapshot", "gap", "after"}
                        or not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,127}", params.get("gap", ""))
                        or "after" in params and (not params["after"].isascii() or not params["after"].isdecimal()
                                                  or len(params["after"]) > 16)):
                    return self.error(400, "Invalid gap review context")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot unavailable")
                import sael.analysis.gap_workbench as gap_workbench
                try:
                    record = model.records.get(params["gap"], {})
                    if record.get("kind") == "GapRecord":
                        from sael.combination.formal_gap_read import registered_gap_detail
                        return self.send(encode(registered_gap_detail(model, params["gap"], int(params.get("after", "0")))))
                    if "after" in params or not re.fullmatch(r"GAP-[A-F0-9]{16}", params["gap"]):
                        return self.error(400, "Invalid candidate gap context")
                    return self.send(encode(gap_workbench.view(model, params["gap"])))
                except (KeyError, ValueError, OSError, sqlite3.Error):
                    return self.error(409, "Gap review unavailable")
            if url.path == "/api/v1/gap-draft-work":
                required = {"snapshot", "profile", "case", "expectation", "draft", "revision", "offset"}
                if (set(params) not in (required, required | {"requirement", "collection"})
                        or ("requirement" in params and (not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,127}", params["requirement"])
                            or params["collection"] not in ("obligations", "patterns")))
                        or not all(re.fullmatch(r"[A-Z][A-Z0-9_-]{0,127}", params[k]) for k in ("case", "expectation"))
                        or not re.fullmatch(r"GDR-[A-F0-9]{32}", params["draft"])
                        or not re.fullmatch(r"[1-9][0-9]{0,14}", params["revision"])
                        or not re.fullmatch(r"[0-9]{1,7}", params["offset"])):
                    return self.error(400, "Invalid draft work context")
                model = versions[0] if versions else None
                if model is None or (model.snapshot_id, model.profile) != (params["snapshot"], params["profile"]):
                    return self.error(409, "Snapshot or profile changed")
                import sael.analysis.gap_drafts as gap_drafts
                try:
                    args = (model, params["case"], params["expectation"], params["draft"], int(params["revision"]))
                    if "requirement" in params:
                        result = gap_drafts.draft_nested_work_page(*args, params["requirement"], params["collection"], int(params["offset"]))
                    else:
                        result = gap_drafts.draft_work_page(*args, int(params["offset"]))
                    return self.send(encode(result))
                except gap_drafts.DraftConflict as exc:
                    return self.error(409, str(exc))
                except (KeyError, ValueError, OSError, sqlite3.Error):
                    return self.error(400, "Draft work unavailable")
            if url.path == "/api/v1/gap-drafts":
                base = {"snapshot", "case", "expectation"}
                if (set(params) not in (base, base | {"offset"}, base | {"draft"}, base | {"draft", "before"},
                                       base | {"draft", "export"}, base | {"draft", "rechecks"})
                        or "rechecks" in params and params["rechecks"] != "1"
                        or "offset" in params and (not params["offset"].isascii() or not params["offset"].isdecimal()
                            or len(params["offset"]) > 7)
                        or "draft" in params and not re.fullmatch(r"GDR-[A-F0-9]{32}", params["draft"])
                        or "export" in params and (not params["export"].isascii() or not params["export"].isdecimal()
                            or len(params["export"]) > 15 or int(params["export"]) < 1)
                        or "before" in params and (not params["before"].isascii() or not params["before"].isdecimal()
                            or len(params["before"]) > 15 or int(params["before"]) < 1) or any(
                        not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,127}", params[k]) for k in ("case", "expectation"))):
                    return self.error(400, "Invalid draft context")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot unavailable")
                import sael.analysis.gap_drafts as gap_drafts
                try:
                    if "export" in params:
                        if not versions or model is not versions[0]:
                            return self.error(409, "Snapshot changed")
                        return self.send(redacted_export(gap_drafts.export_review(model, params["case"],
                            params["expectation"], params["draft"], int(params["export"])), self.state.token))
                    if "rechecks" in params:
                        return self.send(encode(dict(rechecks=gap_drafts.list_rechecks(model, params["draft"]))))
                    if "draft" in params:
                        history, cursor = gap_drafts.draft_history(model, params["case"], params["expectation"],
                            params["draft"], int(params["before"]) if "before" in params else None)
                        return self.send(encode(dict(history=history, nextBefore=cursor)))
                    context = gap_drafts.context(model, params["case"], params["expectation"])
                    offset = int(params.get("offset", "0"))
                    context["drafts"], context["draftCount"] = gap_drafts.list_drafts(model, params["case"], params["expectation"], offset)
                    context["nextDraftOffset"] = offset+20 if offset+20 < context["draftCount"] else None
                except (KeyError, ValueError, OSError, source_index.Changed, sqlite3.Error):
                    return self.error(409, "Draft context unavailable")
                return self.send(encode(context))
            if url.path in ("/api/v1/interaction-preview", "/api/v1/interaction-record-preview"):
                keys = set(params) - {"gaps", "draft", "execution", "specification"}
                if keys not in ({"snapshot", "start", "size"}, {"snapshot", "case", "start", "size"},
                                {"snapshot", "row", "col", "size", "relation"},
                                {"snapshot", "left", "right", "relation", "start", "size"},
                                {"snapshot", "multi", "start", "size"},
                                {"snapshot", "multi", "ops", "start", "size"}):
                    return self.error(400, "Invalid interaction arguments")
                if params.get("gaps", "0") not in ("0", "1") or (
                        "gaps" in params and "case" in keys):
                    return self.error(400, "Invalid interaction arguments")
                if "multi" in keys and (params["multi"] != "1" or "ops" in keys and
                        (len(params["ops"].split(",")) > 8 or any(not re.fullmatch(
                            r"[A-Z][A-Z0-9_-]{0,127}", op) for op in params["ops"].split(",")))):
                    return self.error(400, "Invalid operation filter")
                numbers = (keys & {"start", "size", "row", "col"}) | ({"draft"} if "draft" in params else set())
                if any(not params[k].isascii() or not params[k].isdecimal()
                        or len(params[k]) > 10 for k in numbers):
                    return self.error(400, "Invalid interaction page")
                if "draft" in params and int(params["draft"]) < 1:
                    return self.error(400, "Invalid interaction draft")
                if "execution" in params and ("case" in keys or params["execution"] not in (
                        "all", "not_run", "stale", "fail", "pass", "partial", "inconclusive")):
                    return self.error(400, "Invalid interaction arguments")
                if "specification" in params and ("case" in keys or params["specification"] not in (
                        "all", "stated", "undefined", "basis_unconfirmed", "conflict", "unknown")):
                    return self.error(400, "Invalid interaction specification filter")
                if any(not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,127}", params[k])
                       for k in keys & {"case", "left", "right"}):
                    return self.error(400, "Invalid interaction case")
                if "relation" in params and params["relation"] not in (
                        "same_edge", "before", "during", "overlap", "interrupted_by"):
                    return self.error(400, "Invalid interaction relation")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot unavailable")
                try:
                    from sael.combination.interaction_preview import interaction_page
                    from sael.combination.interaction_drafts import InteractionDraftConflict
                    from sael.core.decision_drafts import DecisionDraftConflict
                    result = interaction_page(model, start=int(params.get("start", "0")),
                        size=int(params.get("size", "50")), case_id=params.get("case"),
                        matrix=(int(params["row"]), int(params["col"]), params["relation"]) if "row" in params else None,
                        pair=(params["relation"], params["left"], params["right"]) if "left" in params else None,
                        multi_ops=tuple(params["ops"].split(",")) if "ops" in params else () if "multi" in keys else None,
                        gaps_only=params.get("gaps") == "1", execution=params.get("execution"),
                        specification=params.get("specification"),
                        draft_revision=int(params["draft"]) if "draft" in params and url.path == "/api/v1/interaction-preview" else None,
                        record_revision=int(params["draft"]) if "draft" in params and url.path == "/api/v1/interaction-record-preview" else None)
                except FileNotFoundError:
                    return self.error(404, "Interaction preview unavailable")
                except (InteractionDraftConflict, DecisionDraftConflict) as exc:
                    return self.error(409, str(exc))
                except KeyError:
                    return self.error(404, "Interaction case unavailable")
                except (ValueError, TypeError):
                    return self.error(400, "Invalid interaction preview")
                return self.send(encode(result))
            if url.path == "/api/v1/interaction-record-draft":
                if (set(params) not in ({"snapshot"}, {"snapshot", "case"})
                        or "case" in params and not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,127}", params["case"])):
                    return self.error(400, "Invalid interaction record context")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot unavailable")
                from sael.combination import interaction_record_drafts as drafts
                try:
                    context = drafts.load(model)
                    if "case" not in params:
                        context.pop("records")
                        context.pop("sourceBases", None)
                        return self.send(encode(context))
                    operations, cases, _ = drafts.source(model)
                    original = cases[params["case"]]
                    context["operations"] = operations
                    context["case"] = context["records"].get(original["id"], dict(original, lifecycle="draft",
                                                                                 baseSnapshotId=model.snapshot_id))
                    bases = context.pop("sourceBases", {})
                    if context["stale"]:
                        context["currentSource"] = dict(original, lifecycle="draft", baseSnapshotId=model.snapshot_id)
                        context["rebaseItems"] = [
                            dict(id=key, base=bases.get(key), candidate=value,
                                 current=dict(cases[key], lifecycle="draft", baseSnapshotId=model.snapshot_id)
                                 if key in cases else None)
                            for key, value in context["records"].items()]
                    del context["records"]
                    return self.send(encode(context))
                except KeyError:
                    return self.error(404, "Interaction case unavailable")
            if url.path == "/api/v1/interaction-draft":
                if set(params) != {"snapshot"}:
                    return self.error(400, "Invalid interaction draft context")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot unavailable")
                import sael.combination.interaction_drafts as interaction_drafts
                try:
                    return self.send(encode(interaction_drafts.load(model)))
                except FileNotFoundError:
                    return self.error(404, "Interaction preview unavailable")
            if url.path == "/api/v1/decision-rule-review":
                if (set(params) not in ({"snapshot", "rule"}, {"snapshot", "rule", "draft"})
                        or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", params.get("rule", ""))
                        or "draft" in params and (not params["draft"].isascii() or not params["draft"].isdecimal()
                                                or len(params["draft"]) > 15 or int(params["draft"]) < 1)):
                    return self.error(400, "Invalid rule review context")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot unavailable")
                import sael.review.decision_rule_review as decision_rule_review
                try:
                    return self.send(encode(decision_rule_review.view(model, int(params.get("draft", 0)), params["rule"], excerpts=True)))
                except decision_rule_review.RuleReviewConflict as exc:
                    return self.error(409, str(exc))
                except (ValueError, KeyError, OSError, sqlite3.Error):
                    return self.error(400, "Rule review unavailable")
            if url.path == "/api/v1/decision-record-draft":
                if (not {"snapshot", "table"} <= set(params)
                        or set(params) - {"snapshot", "table", "start", "revision", "size", "filter", "gaps", "q", "diff"}
                        or not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,127}", params["table"])
                        or "diff" in params and set(params) != {"snapshot", "table", "diff"}
                        or ("start" in params) != ("revision" in params)
                        or "start" not in params and set(params) & {"size", "filter", "gaps", "q"}
                        or params.get("gaps", "0") not in {"0", "1"} or len(params.get("q", "")) > 128
                        or len(params.get("filter", "")) > 2048
                        or any(not params[k].isascii() or not params[k].isdecimal() or len(params[k]) > 128
                               for k in ("start", "revision", "size", "diff") if k in params)):
                    return self.error(400, "Invalid decision record context")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot unavailable")
                from sael.core import decision_record_drafts as drafts
                try:
                    if "diff" in params:
                        return self.send(encode(drafts.diff(model, params["table"], int(params["diff"]))))
                    if "start" in params:
                        filters = json.loads(params["filter"], object_pairs_hook=model_loader.unique) if "filter" in params else None
                        return self.send(encode(drafts.preview(model, params["table"], int(params["revision"]),
                            int(params["start"]), int(params.get("size", "20")), filters=filters,
                            gaps=params.get("gaps") == "1", search=params.get("q", ""))))
                    return self.send(encode(drafts.load(model, params["table"])))
                except drafts.DecisionDraftConflict as exc:
                    return self.error(409, str(exc))
                except KeyError:
                    return self.error(404, "Decision table unavailable")
                except ValueError:
                    return self.error(400, "Invalid decision record page")
            if url.path == "/api/v1/decision-draft":
                if (not {"snapshot"} <= set(params) or not set(params) <= {"snapshot", "diff"}
                        or "diff" in params and (not params["diff"].isascii() or not params["diff"].isdecimal()
                                                or not 1 <= len(params["diff"]) <= 15 or int(params["diff"]) < 1)):
                    return self.error(400, "Invalid decision draft context")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot unavailable")
                import sael.core.decision_drafts as decision_drafts
                try:
                    if "diff" in params:
                        return self.send(encode(decision_drafts.diff(model, int(params["diff"]))))
                    return self.send(encode(decision_drafts.load(model)))
                except FileNotFoundError:
                    return self.error(404, "Decision preview unavailable")
                except decision_drafts.DecisionDraftConflict as exc:
                    return self.error(409, str(exc))
            if url.path == "/api/v1/decision-preview":
                required = {"snapshot", "start", "size"}
                if (not required <= set(params) or not set(params) <= required | {"filter", "gaps", "draft", "q", "table"}
                        or "table" in params and not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,127}", params["table"])
                        or len(params.get("q", "")) > 128
                        or params.get("gaps", "0") not in ("0", "1")
                        or "draft" in params and (not params["draft"].isascii() or not params["draft"].isdecimal()
                                                   or not 1 <= len(params["draft"]) <= 15 or int(params["draft"]) < 1)
                        or len(params.get("filter", "")) > 2048
                        or not params["start"].isascii() or not params["start"].isdecimal() or len(params["start"]) > 128
                        or not params["size"].isdecimal() or len(params["size"]) > 3):
                    return self.error(400, "Invalid decision preview page")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot unavailable")
                try:
                    from sael.combination.combination_preview import decision_page
                    from sael.core.decision_drafts import DecisionDraftConflict
                    filters = json.loads(params["filter"], object_pairs_hook=model_loader.unique) if "filter" in params else None
                    result = decision_page(model, int(params["start"]), int(params["size"]), filters,
                                           params.get("gaps") == "1", int(params["draft"]) if "draft" in params else False,
                                           params.get("q", ""), table_id=params.get("table"))
                except FileNotFoundError:
                    return self.error(404, "Decision preview unavailable")
                except DecisionDraftConflict as exc:
                    return self.error(409, str(exc))
                except (ValueError, KeyError, TypeError):
                    return self.error(400, "Invalid decision preview")
                return self.send(encode(result))
            if url.path == "/api/v1/sv-fold-window":
                required = {"artifact", "hash", "first", "last"}
                if (set(params) not in (required, required | {"moduleLine"}) or any(
                        not params[k].isdecimal() or len(params[k]) > 12
                        for k in ("first", "last", "moduleLine") if k in params)):
                    return self.error(400, "Invalid fold window")
                first, last = int(params["first"]), int(params["last"])
                if not 1 <= first <= last or last - first >= 192:
                    return self.error(400, "Invalid fold window")
                src = self.state.source_for(params["artifact"], params["hash"])
                model = next((m for m in versions if m.sources.get(params["artifact"]) is src), None)
                artifact = model.records.get(params["artifact"]) if model else None
                if src is None or not artifact or artifact.get("artifactKind") != "rtl":
                    return self.error(409, "RTL snapshot unavailable")
                if not self.state.definition_slots.acquire(blocking=False):
                    return self.error(429, "Fold lookup is busy")
                try:
                    result = (model.sv_fold_detail_window(params["artifact"], int(params["moduleLine"]), first, last)
                              if "moduleLine" in params else model.sv_fold_window(params["artifact"], first, last))
                except (ValueError, source_index.Changed):
                    return self.error(409, "RTL fold window unavailable")
                finally:
                    self.state.definition_slots.release()
                return self.send(encode(result))
            if url.path == "/api/v1/sv-outline":
                if (set(params) != {"artifact", "hash", "start", "size"}
                        or any(not params[k].isdecimal() or len(params[k]) > 10 for k in ("start", "size"))):
                    return self.error(400, "Invalid outline arguments")
                start, size = int(params["start"]), int(params["size"])
                if start > 10**9 or not 1 <= size <= 100:
                    return self.error(400, "Invalid outline page")
                src = self.state.source_for(params["artifact"], params["hash"])
                model = next((m for m in versions if m.sources.get(params["artifact"]) is src), None)
                artifact = model.records.get(params["artifact"]) if model else None
                if src is None or not artifact or artifact.get("artifactKind") != "rtl":
                    return self.error(409, "RTL snapshot unavailable")
                if not self.state.definition_slots.acquire(blocking=False):
                    return self.error(429, "Outline lookup is busy")
                try:
                    result = model.sv_outline_page(params["artifact"], start, size)
                except (ValueError, source_index.Changed):
                    return self.error(409, "RTL outline unavailable")
                finally:
                    self.state.definition_slots.release()
                return self.send(encode(result))
            if url.path == "/api/v1/sv-definition":
                required = {"artifact", "hash", "line", "column"}
                if set(params) not in (required, required | {"deferred"}) or params.get("deferred", "1") != "1" or any(
                        not params[k].isdecimal() or len(params[k]) > 12 for k in ("line", "column")):
                    return self.error(400, "Invalid definition coordinates")
                src = self.state.source_for(params["artifact"], params["hash"])
                model = next((m for m in versions if m.sources.get(params["artifact"]) is src), None)
                artifact = model.records.get(params["artifact"]) if model else None
                if src is None or not artifact or artifact.get("artifactKind") != "rtl":
                    return self.error(409, "RTL snapshot unavailable")
                if "deferred" in params:
                    from sael.parsers.sv_adapter import definition_in_profile
                    try:
                        with self.open_source(src) as stream:
                            src.check(stream)
                        key = (model.snapshot_id, params["artifact"], int(params["line"]), int(params["column"]))
                        status, result = self.state.definition_jobs.lookup(key, lambda:
                            definition_in_profile(model, params["artifact"], key[2], key[3]))
                    except (ValueError, OSError, source_index.Changed):
                        return self.error(409, "RTL definition unavailable")
                    if status == "busy":
                        return self.error(429, "Definition lookup is busy")
                    if status == "running":
                        return self.send(encode(dict(state="running")), 202)
                    return self.send(encode(result))
                if not self.state.definition_slots.acquire(blocking=False):
                    return self.error(429, "Definition lookup is busy")
                try:
                    from sael.parsers.sv_adapter import definition_in_profile
                    result = definition_in_profile(model, params["artifact"], int(params["line"]), int(params["column"]))
                finally:
                    self.state.definition_slots.release()
                return self.send(encode(result))
            if url.path == "/api/v1/global-source-search":
                required = {"snapshot", "term", "index", "line", "column", "searchId"}
                if (set(params) != required or not re.fullmatch(r"[a-f0-9]{32}", params["searchId"])
                        or any(not params[k].isdecimal() or len(params[k]) > 12 for k in ("index", "line", "column"))):
                    return self.error(400, "Invalid global search arguments")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot changed")
                if not self.state.search_slots.acquire(blocking=False):
                    return self.error(429, "Source search is busy")
                cancel = None
                try:
                    cancel = self.state.source_searches.begin(params["searchId"])
                    catalog = self.state.global_source_catalog(model)
                    result = source_index.global_source_page(catalog, model.sources, params["term"],
                        int(params["index"]), int(params["line"]), int(params["column"]), cancel)
                except (MatrixCancelled, source_index.IndexCancelled):
                    return self.error(409, "Source search canceled")
                except MatrixBusy:
                    return self.error(429, "Source search is busy")
                finally:
                    if cancel is not None:
                        self.state.source_searches.finish(params["searchId"])
                    self.state.search_slots.release()
                return self.send(encode(result))
            if url.path == "/api/v1/source-search":
                if set(params) - {"artifact", "hash", "term", "line", "column", "searchId"} or not all(
                        params.get(k) for k in ("artifact", "hash", "term")):
                    return self.error(400, "Invalid search arguments")
                search_id = params.get("searchId")
                if search_id is not None and not re.fullmatch(r"[a-f0-9]{32}", search_id):
                    return self.error(400, "Invalid search ID")
                src = self.state.source_for(params["artifact"], params["hash"])
                if src is None:
                    return self.error(409, "Snapshot changed")
                line, column = params.get("line", "1"), params.get("column", "1")
                if any(not n.isdecimal() or len(n) > 12 for n in (line, column)):
                    return self.error(400, "Invalid search cursor")
                if not self.state.search_slots.acquire(blocking=False):
                    return self.error(429, "Source search is busy")
                cancel = None
                try:
                    if search_id:
                        cancel = self.state.source_searches.begin(search_id)
                    result = src.search_page(params["term"], int(line), int(column), cancel=cancel)
                except (MatrixCancelled, source_index.IndexCancelled):
                    return self.error(409, "Source search canceled")
                except MatrixBusy:
                    return self.error(429, "Source search is busy")
                finally:
                    if cancel is not None:
                        self.state.source_searches.finish(search_id)
                    self.state.search_slots.release()
                return self.send(encode(result))
            if url.path == "/api/v1/source-overview":
                if set(params) != {"artifact", "hash"} or not all(params.values()):
                    return self.error(400, "Artifact and hash are required")
                src = self.state.source_for(params["artifact"], params["hash"])
                if src is None:
                    return self.error(409, "Snapshot changed")
                return self.send(encode(dict(artifactId=params["artifact"], contentHash=src.hash,
                                             **src.overview())))
            if url.path == "/api/v1/sv-context":
                if (set(params) != {"artifact", "hash", "first"} or not params["first"].isdecimal()
                        or len(params["first"]) > 12):
                    return self.error(400, "Invalid source context")
                src = self.state.source_for(params["artifact"], params["hash"])
                if src is None:
                    return self.error(409, "Snapshot changed")
                first = int(params["first"])
                if not 1 <= first <= src.lines:
                    return self.error(400, "Invalid source line")
                started = time.perf_counter()
                context = src.sv_context(first)
                elapsed = (time.perf_counter() - started) * 1000
                return self.send(encode(context), server_timing=f"sv-context;dur={elapsed:.3f}")
            if url.path in {"/api/v1/source-preview", "/api/v1/source-columns", "/api/v1/markdown-context"}:
                allowed = ({"artifact", "hash", "first", "blocks", "math"} if url.path.endswith("context") else
                           {"artifact", "hash", "first", "count"} if url.path.endswith("preview") else {
                    "artifact", "hash", "line", "column"})
                if set(params) - allowed or not params.get("artifact") or not params.get("hash"):
                    return self.error(400, "Invalid source window")
                src = self.state.source_for(params["artifact"], params["hash"])
                if src is None:
                    return self.error(409, "Snapshot changed")
                numbers = {name: params.get(name, "1") for name in allowed - {"artifact", "hash"}}
                numbers.pop("blocks", None)
                blocks = params.get("blocks")
                math = params.get("math")
                numbers.pop("math", None)
                if blocks is not None and not url.path.endswith("context"):
                    return self.error(400, "Invalid Markdown context")
                if math not in (None, "1") or (math and blocks != "1") or blocks not in (None, "1") or any(not value.isdecimal() or len(value) > 12 for value in numbers.values()):
                    return self.error(400, "Invalid source coordinates")
                if url.path.endswith("context"):
                    result = (src.markdown_blocks(int(numbers["first"]), include_math=bool(math)) if blocks else
                              src.markdown_fence(int(numbers["first"])))
                elif url.path.endswith("preview"):
                    count = int(params.get("count", PAGE))
                    if not 1 <= count <= PAGE:
                        return self.error(400, "Invalid source preview count")
                    result = src.preview(int(numbers["first"]), count)
                else:
                    result = src.columns(int(numbers["line"]), int(numbers["column"]))
                return self.send(encode(result))
            if url.path == "/api/v1/source-diff-columns":
                import sael.source.source_diff as source_diff
                required = {"snapshot", "artifact", "revision", "side", "line", "column"}
                if set(params) != required or not all(params.get(key) for key in required):
                    return self.error(400, "Source column parameters are required")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot changed")
                if any(not params[key].isascii() or not params[key].isdecimal()
                       or len(params[key]) > 10 for key in ("line", "column")):
                    return self.error(400, "Invalid source column")
                result = source_diff.source_columns(model, self.state.project, params["artifact"],
                    params["revision"], params["side"], int(params["line"]), int(params["column"]))
                return self.send(encode(dict(snapshotId=model.snapshot_id, data=result)))
            if url.path == "/api/v1/source-diff":
                import sael.source.source_diff as source_diff
                if set(params) - {"snapshot", "artifact", "revision", "first"} or not all(
                        params.get(key) for key in ("snapshot", "artifact", "revision")):
                    return self.error(400, "snapshot, artifact and revision are required")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot changed")
                first = params.get("first", "1")
                if not first.isdecimal() or len(first) > 10:
                    return self.error(400, "Invalid source window")
                result = source_diff.compare(model, self.state.project, params["artifact"],
                                             params["revision"], int(first))
                return self.send(encode(dict(snapshotId=model.snapshot_id, data=result)))
            if url.path == "/api/v1/requirement-source-check":
                import sael.traceability.requirement_source_check as requirement_source_check
                if set(params) != {"snapshot", "requirement"} or not all(params.values()):
                    return self.error(400, "Snapshot and requirement are required")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot changed")
                result = requirement_source_check.compare(model, params["requirement"])
                return self.send(encode(dict(snapshotId=model.snapshot_id, data=result)))
            if url.path == "/api/v1/trace-diff":
                import sael.traceability.trace_diff as trace_diff
                if set(params) - {"snapshot", "trace", "revision", "start", "oldPath"} or not all(
                        params.get(key) for key in ("snapshot", "trace", "revision")):
                    return self.error(400, "Snapshot, trace and revision are required")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot changed")
                start = params.get("start", "0")
                if not start.isdecimal() or len(start) > 5:
                    return self.error(400, "Invalid trace diff page")
                result = trace_diff.compare(model, self.state.project, params["trace"],
                                            params["revision"], int(start), old_path=params.get("oldPath"))
                return self.send(encode(dict(snapshotId=model.snapshot_id, data=result)))
            if url.path == "/api/v1/pattern-diff":
                import sael.verification.pattern_diff as pattern_diff
                if set(params) - {"snapshot", "pattern", "revision", "start"} or not all(
                        params.get(key) for key in ("snapshot", "pattern", "revision")):
                    return self.error(400, "Snapshot, pattern and revision are required")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot changed")
                start = params.get("start", "0")
                if not start.isdecimal() or len(start) > 5:
                    return self.error(400, "Invalid pattern diff page")
                result = pattern_diff.compare(model, self.state.project, params["pattern"],
                                              params["revision"], int(start))
                return self.send(encode(dict(snapshotId=model.snapshot_id, data=result)))
            if url.path == "/api/v1/rtl-structure-diff":
                import sael.analysis.rtl_diff as rtl_diff
                if set(params) - {"snapshot", "artifact", "revision", "start", "searchId"} or not all(
                        params.get(key) for key in ("snapshot", "artifact", "revision")):
                    return self.error(400, "Snapshot, artifact and revision are required")
                if "searchId" in params and not re.fullmatch(r"[a-f0-9]{32}", params["searchId"]):
                    return self.error(400, "Invalid comparison ID")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot changed")
                start = params.get("start", "0")
                if not start.isdecimal() or len(start) > 6:
                    return self.error(400, "Invalid RTL diff page")
                cancel = None
                try:
                    if "searchId" in params:
                        cancel = self.state.source_searches.begin(params["searchId"])
                    result = rtl_diff.compare(model, self.state.project, params["artifact"],
                                              params["revision"], int(start), cancel=cancel)
                except (MatrixCancelled, source_index.IndexCancelled):
                    return self.error(409, "Comparison canceled")
                except MatrixBusy:
                    return self.error(429, "Comparison is busy")
                finally:
                    if cancel is not None:
                        self.state.source_searches.finish(params["searchId"])
                return self.send(encode(dict(snapshotId=model.snapshot_id, data=result)))
            if url.path == "/api/v1/spec-section-diff":
                import sael.analysis.spec_diff as spec_diff
                if set(params) - {"snapshot", "artifact", "revision", "start", "searchId"} or not all(
                        params.get(key) for key in ("snapshot", "artifact", "revision")):
                    return self.error(400, "Snapshot, artifact and revision are required")
                if "searchId" in params and not re.fullmatch(r"[a-f0-9]{32}", params["searchId"]):
                    return self.error(400, "Invalid comparison ID")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot changed")
                start = params.get("start", "0")
                if not start.isdecimal() or len(start) > 6:
                    return self.error(400, "Invalid specification diff page")
                cancel = None
                try:
                    if "searchId" in params:
                        cancel = self.state.source_searches.begin(params["searchId"])
                    result = spec_diff.compare(model, self.state.project, params["artifact"],
                                               params["revision"], int(start), cancel=cancel)
                except (MatrixCancelled, source_index.IndexCancelled):
                    return self.error(409, "Comparison canceled")
                except MatrixBusy:
                    return self.error(429, "Comparison is busy")
                finally:
                    if cancel is not None:
                        self.state.source_searches.finish(params["searchId"])
                for change in result["changes"]:
                    change["affectedLinks"] = reviews.affected_links_for_spec_change(model, change["id"])
                return self.send(encode(dict(snapshotId=model.snapshot_id, data=result)))
            if url.path == "/api/v1/memory-contract/comparison":
                import sael.core.memory_contract as memory_contract
                if set(params) != {"snapshot"}:
                    return self.error(400, "snapshot is required")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot changed")
                try:
                    from sael.source.memory_comparison_cases import project_memory_cases
                    cases = project_memory_cases(model)
                    if not cases:
                        return self.send(encode(dict(snapshotId=model.snapshot_id, data=dict(
                            status="unknown", items=[], total=0, reason="no reviewed memory contract data"))))
                    items = [memory_contract.comparison_payload(
                        c["memory"], c.get("pre", {}), c.get("accesses", []), c.get("observations", {}),
                        model.snapshot_id, c.get("profile"), c.get("previousOutput"),
                        bank_policy=c.get("bankPolicy"), lifecycle=c.get("lifecycle")) for c in cases]
                except (ValueError, KeyError, TypeError) as error:
                    return self.send(encode(dict(snapshotId=model.snapshot_id, data=dict(
                        status="unknown", items=[], total=0, reason="memory contract data is invalid: %s" % error))))
                return self.send(encode(dict(snapshotId=model.snapshot_id, data=dict(
                    status="available", items=items, total=len(items)))))
            if url.path == "/api/v1/interrupt-contract/analysis":
                import sael.core.interrupt_contract as interrupt_contract
                import sael.core.interrupt_model as interrupt_model
                if set(params) != {"snapshot"}:
                    return self.error(400, "snapshot is required")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot changed")
                cases = getattr(model, "interrupt_contract_cases", None)
                if not cases:
                    return self.send(encode(dict(snapshotId=model.snapshot_id, data=dict(
                        status="unknown", items=[], total=0, reason="no reviewed interrupt contract data"))))
                try:
                    profiles = {c.get("profile") for c in cases}
                    if len(profiles) != 1:
                        raise ValueError("profile differs among reviewed cases")
                    items = []
                    for c in cases:
                        item = interrupt_contract.source_payload(
                            c["id"], c["spec"], model.snapshot_id, c.get("profile"),
                            **{k: c[k] for k in ("csr_register", "destination_domain", "crossing", "clocks", "relations") if k in c})
                        source = dict(id=c["id"], anchorRef=(item["sourceAnchorRefs"] or [None])[0])
                        item["routes"] = interrupt_model.route_view(
                            [source], c.get("routes", []), c.get("csr_fields", ()), c.get("destinations", ()))
                        item["trace"] = interrupt_contract.trace_view(c["spec"], c.get("trace", []), item["sourceAnchorRefs"])
                        items.append(item)
                except (ValueError, KeyError, TypeError) as error:
                    return self.send(encode(dict(snapshotId=model.snapshot_id, data=dict(
                        status="unknown", items=[], total=0, reason="interrupt contract data is invalid: %s" % error))))
                return self.send(encode(dict(snapshotId=model.snapshot_id, data=dict(
                    status="available", profile=profiles.pop(), items=items, total=len(items)))))
            if url.path == "/api/v1/power-contract/view":
                import sael.core.power_contract as power_contract
                import sael.core.evaluation_window as evaluation_window
                if "snapshot" not in params or set(params) - {"snapshot", "evaluationWindow"}:
                    return self.error(400, "snapshot is required")
                try:
                    window_spec = json.loads(params["evaluationWindow"]) if params.get("evaluationWindow") else None
                except ValueError:
                    return self.error(400, "evaluationWindow is invalid JSON")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot changed")
                cases = getattr(model, "power_contract_cases", None)
                if not cases:
                    return self.send(encode(dict(snapshotId=model.snapshot_id, data=dict(
                        status="unknown", items=[], total=0, reason="no reviewed power contract data"))))
                try:
                    items = []
                    for c in cases:
                        profile = c.get("profile", c["contract"].get("profileId"))
                        window = evaluation_window.window_from_spec(window_spec, model.snapshot_id, profile)
                        items.append(dict(id=c["id"], view=power_contract.build_view(
                            c["contract"], model.snapshot_id, profile, window)))
                except (ValueError, KeyError, TypeError) as error:
                    return self.send(encode(dict(snapshotId=model.snapshot_id, data=dict(
                        status="unknown", items=[], total=0, reason="power contract data is invalid: %s" % error))))
                return self.send(encode(dict(snapshotId=model.snapshot_id, data=dict(
                    status="available", items=items, total=len(items)))))
            if url.path == "/api/v1/soc-consistency/view":
                import sael.core.soc_consistency as soc_consistency
                if set(params) != {"snapshot"}:
                    return self.error(400, "snapshot is required")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot changed")
                from sael.analysis.soc_consistency_view import load_view
                try:
                    data = load_view(self.state.project, snapshot=model.snapshot_id, profile=model.profile)
                except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                    data = dict(status="unknown", items=[], total=0, reason="invalid SoC candidate: %s" % error)
                return self.send(encode(dict(snapshotId=model.snapshot_id, profileId=model.profile, data=data)))
            if url.path == "/api/v1/transaction-ordering/view":
                import sael.analysis.transaction_ordering as transaction_ordering
                from sael.analysis.transaction_ordering_view_bridge import analyze_ordering_view
                if set(params) != {"snapshot"}:
                    return self.error(400, "snapshot is required")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot changed")
                cases = getattr(model, "transaction_ordering_cases", None)
                if not cases:
                    return self.send(encode(dict(snapshotId=model.snapshot_id, profileId=model.profile, data=dict(
                        status="unknown", items=[], total=0, reason="no reviewed transaction ordering data"))))
                try:
                    items = []
                    for c in cases:
                        contract = c["contract"]
                        profile = c.get("profile", contract.get("profile"))
                        if contract.get("snapshot") != model.snapshot_id or contract.get("profile") != profile:
                            raise ValueError("snapshot or profile mismatch")
                        result = analyze_ordering_view(contract, c["events"], observation_complete=c.get("observationComplete") is True)
                        items.append(dict(id=c["id"], profile=profile, orderingRules=contract.get("orderingRules") or [],
                                          result=result,
                                          comparison=transaction_ordering.compare_reports(result, c.get("report"))))
                except (ValueError, KeyError, TypeError, AttributeError) as error:
                    return self.send(encode(dict(snapshotId=model.snapshot_id, profileId=model.profile, data=dict(
                        status="unknown", items=[], total=0, reason="transaction ordering data is invalid: %s" % error))))
                return self.send(encode(dict(snapshotId=model.snapshot_id, profileId=model.profile, data=dict(
                    status="available", items=items, total=len(items)))))
            if url.path == "/api/v1/rtl-signals":
                pairs = parse_qsl(url.query, keep_blank_values=True, max_num_fields=6)
                q = dict(pairs)
                if (len(q) != len(pairs) or not {"snapshot", "artifact", "module"} <= q.keys()
                        or set(q) - {"snapshot", "artifact", "module", "prefix", "start", "size"}
                        or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]{0,255}", q["module"])
                        or not re.fullmatch(r"[A-Za-z0-9_$]{0,256}", q.get("prefix", ""))
                        or not re.fullmatch(r"[0-9]{1,7}", q.get("start", "0"))
                        or not re.fullmatch(r"[0-9]{1,3}", q.get("size", "50"))):
                    return self.error(400, "Invalid signal query")
                model = next((m for m in versions if m.snapshot_id == q["snapshot"]), None)
                artifact = q["artifact"]
                record = model.records.get(artifact, {}) if model else {}
                if (not model or record.get("artifactKind") != "rtl" or artifact not in model.sources
                        or model.profile not in record.get("profiles", [])):
                    return self.error(409, "RTL artifact unavailable")
                if not self.state.search_slots.acquire(blocking=False):
                    return self.error(429, "RTL index busy")
                try:
                    from sael.analysis.rtl_signal_catalog import signal_page
                    with self.open_source(model.sources[artifact]) as stream:
                        model.sources[artifact].check(stream)
                    index = model.sv_module_index(artifact, q["module"])
                    data = signal_page(index, q["module"], q.get("prefix", ""),
                                       int(q.get("start", "0")), int(q.get("size", "50")))
                    return self.send(encode(dict(snapshotId=model.snapshot_id, data=data)))
                except ValueError as error:
                    return self.error(400, str(error))
                finally:
                    self.state.search_slots.release()
            if url.path in {"/api/v1/hierarchy", "/api/v1/hierarchy/net", "/api/v1/interface-contract/connections"}:
                import sael.parsers.hierarchy as hierarchy
                allowed = {"snapshot", "module", "start", "size"}
                if url.path.endswith("/net"):
                    allowed.add("signal")
                    if not params.get("signal"):
                        return self.error(400, "signal is required")
                if set(params) - allowed or not params.get("snapshot"):
                    return self.error(400, "snapshot and module are required")
                model = next((m for m in versions if m.snapshot_id == params["snapshot"]), None)
                if model is None:
                    return self.error(409, "Snapshot changed")
                module = params.get("module", "")
                if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]{0,255}", module):
                    return self.error(400, "Invalid module name")
                start, size = params.get("start", "0"), params.get("size", "50")
                if not start.isdecimal() or not size.isdecimal() or len(start) > 7 or len(size) > 3:
                    return self.error(400, "Invalid hierarchy page")
                if int(start) > 1_000_000 or not 1 <= int(size) <= 100:
                    return self.error(400, "Invalid hierarchy page")
                if url.path.startswith("/api/v1/interface-contract/"):
                    import sael.core.interface_contract as interface_contract
                    cache = getattr(model, "interface_catalog_cache", None)
                    if cache is None:
                        cache = model.interface_catalog_cache = {}
                    result = cache.get(module)
                    if result is None:
                        def fetch_page(offset, count):
                            page = hierarchy.children(model, module, offset, count)
                            return {**page, "snapshot": model.snapshot_id, "profile": model.profile}
                        result = interface_contract.connection_catalog(fetch_page)
                        if len(cache) >= 8:
                            cache.clear()
                        cache[module] = result
                    result = {**result, "items": result["items"][int(start):int(start) + int(size)],
                              "start": int(start)}
                else:
                    result = hierarchy.children(model, module, int(start), int(size), params.get("signal"))
                return self.send(encode(dict(snapshotId=model.snapshot_id, profileId=model.profile, data=result)))
            requested = params.get("snapshot")
            if url.path.startswith("/api/v1/") and requested in self.state.retired_snapshot_ids:
                return self.error(404, "Snapshot is no longer retained; reindex the project")
            model = next((m for m in versions if m.snapshot_id == requested),versions[0])
            with self.state.view_lock if not hasattr(model,"view") else nullcontext():
                if not hasattr(model,"view"):
                    model.view = View(model)
            import sael.combination.combination_read_api as combination_read_api
            if combination_read_api.matches(url.path):
                status, result = combination_read_api.get(model.view, url.path, params)
            else:
                status, result = model.view.get(url.path,params)
            if url.path == "/api/v1/snapshots/current" and status == 200 and self.state.problem:
                result["data"]["indexState"] = "failed"
            return self.send(encode(result),status)
        self.error(404,"Unknown route")

    def do_POST(self):
        self._response_started = False
        self._body_read = False
        try:
            self.handle_post()
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            return
        except Exception:
            self.internal_error()

    def handle_post(self):
        if not self.authorize(write=True):
            return
        if self.path not in ("/api/v1/interaction-record-draft", "/api/v1/decision-record-draft", "/api/v1/review-thread-receipt", "/api/v1/review-thread-search", "/api/v1/fsm-draft-preview", "/api/v1/pattern-editor/issue-id", "/api/v1/review-group-preview", "/api/v1/perspective-requeue", "/api/v1/human-review-action", "/api/v1/run-action", "/api/v1/budget-preview", "/api/v1/planner-revise", "/api/v1/origin-action", "/api/v1/atomic-revise", "/api/v1/atomic-review", "/api/v1/specification-inventory", "/api/v1/projects", "/api/v1/decision-case-review", "/api/v1/decision-rule-review", "/api/v1/partition-target-assessment", "/api/v1/partition-frontier", "/api/v1/partition-explore", "/api/v1/partition-review", "/api/v1/partition-drafts", "/api/v1/integer-partition-preview", "/api/v1/plan-assessment", "/api/v1/artifact-refresh", "/api/v1/ai-question-preview", "/api/v1/ai-answer-preview", "/api/v1/ai-review-view", "/api/v1/interaction-draft", "/api/v1/decision-draft", "/api/v1/gap-drafts", "/api/v1/gap-draft-bundle", "/api/v1/gap-draft-rechecks", "/api/v1/gap-review", "/api/v1/proposals","/api/v1/proposal-batch","/api/v1/reviews","/api/v1/manual-requirements","/api/v1/index/cancel","/api/v1/source-pin","/api/v1/matrix/cancel","/api/v1/source-search/cancel","/api/v1/spec-import","/api/v1/rtl-import","/api/v1/profile-sources","/api/v1/review-export","/api/v1/waveform/cancel","/api/v1/waveform/timing-binding",
                             "/api/v1/gui-release-workbench", "/api/v1/workflow-progress", "/api/v1/elaboration/jobs", "/api/v1/tasks/rtl/plan", "/api/v1/tasks/rtl/plan-jobs",
                             "/api/v1/tasks/rtl/execute", "/api/v1/tasks/patterns/plan", "/api/v1/tasks/patterns/plan-jobs",
                             "/api/v1/tasks/patterns/execute", "/api/v1/tasks/patterns/save",
                             "/api/v1/tasks/checkpoints/plan", "/api/v1/tasks/checkpoints/execute",
                             "/api/v1/tasks/checkpoints/save",
                             "/api/v1/tasks/impacts/plan", "/api/v1/tasks/impacts/execute",
                             "/api/v1/tasks/requirements/plan", "/api/v1/tasks/requirements/plan-jobs", "/api/v1/tasks/requirements/execute",
                             "/api/v1/tasks/requirements/save", "/api/v1/tasks/reviews/plan",
                             "/api/v1/tasks/reviews/execute", "/api/v1/rtl-semantic-review",
                             "/api/v1/verification-semantic-review", "/api/v1/implementation-approval", "/api/v1/spec-review", "/api/v1/coverage-resolution",
                             "/api/v1/formal-workbench", "/api/v1/signoff-preview", "/api/v1/impact-evidence-review", "/api/v1/source-identity-review", "/api/v1/review-threads") and not re.fullmatch(
                                 r"(?:/api/v1/diagram/selection-resolve|/api/v1/elaboration/jobs/[A-Z][A-Z0-9_-]*/cancel|/api/v1/tasks/(?:(?:rtl|patterns)/jobs/[A-Z][A-Z0-9_-]*/(?:cancel|resume)|(?:rtl|requirements|patterns)/plan-jobs/[A-Z][A-Z0-9_-]*/cancel))", self.path) and self.path not in ("/api/v1/source-range-batch", "/api/v1/pattern-editor/draft", "/api/v1/pattern-editor/generation-preview", "/api/v1/sta-slack-candidate", "/api/v1/cdc-rule-candidate", "/api/v1/eda-candidate-import", "/api/v1/spec-editor/validate"):
            return self.error(404,"Unknown route")
        if self.headers.get("X-SAEL-Confirm") != "yes":
            return self.error(403,"Explicit confirmation required")
        try:
            try:
                size = security_confidentiality.request_content_length(self.headers, 2**20)
            except ValueError:
                return self.error(400,"Expected bounded JSON")
            raw_body = self.rfile.read(size)
            self._body_read = True
            if len(raw_body) != size:
                self.close_connection = True
                return self.error(400, "Incomplete request body")
            def reject_constant(value):
                raise ValueError("Non-finite JSON numbers are forbidden")
            body = json.loads(raw_body,object_pairs_hook=model_loader.unique, parse_constant=reject_constant)
            if not isinstance(body,dict):
                return self.error(400,"Expected object")
            if self.path == "/api/v1/spec-editor/validate":
                from sael.source.spec_editor_validation import validate_draft
                if (set(body) != {"snapshotId", "profileId", "draft"} or not isinstance(body["draft"], dict)
                        or not isinstance(body["draft"].get("operations"), list)
                        or len(body["draft"]["operations"]) > 1000):
                    return self.error(400, "Invalid specification draft")
                current = self.state.versions[0] if self.state.versions else None
                if not current or (body["snapshotId"], body["profileId"]) != (current.snapshot_id, current.profile):
                    return self.error(409, "Snapshot or profile changed")
                result = validate_draft(current, body["draft"], profile_id=body["profileId"])
                return self.send(encode(result), 409 if result["state"] in ("conflict", "unknown") else 200)
            if self.path == "/api/v1/review-thread-receipt":
                import sael.review.review_comment_store as review_comment_store
                current = self.state.versions[0] if self.state.versions else None
                if (set(body) not in ({"snapshotId", "profileId", "requestId"},
                                      {"snapshotId", "profileId", "requestId", "action"})
                        or body.get("action") not in (None, "cancel") or not current
                        or not isinstance(body["snapshotId"], str) or not 1 <= len(body["snapshotId"]) <= 256
                        or body["profileId"] != current.profile):
                    return self.error(409, "Reload the snapshot")
                try:
                    receipt = (review_comment_store.cancel_submission(self.state.project, current, body["requestId"])
                               if body.get("action") == "cancel" else
                               review_comment_store.submission_receipt(self.state.project, current, body["requestId"]))
                except ValueError:
                    return self.error(400, "Invalid request ID")
                if receipt is not None and receipt["baseSnapshotId"] != body["snapshotId"]:
                    return self.error(409, "Receipt belongs to another snapshot")
                return self.send(encode(dict(snapshotCurrent=body["snapshotId"] == current.snapshot_id,
                                             found=receipt is not None, thread=receipt,
                                             canceled=body.get("action") == "cancel" and receipt is None)))
            if self.path == "/api/v1/review-thread-search":
                import sael.review.review_comment_store as review_comment_store
                if set(body) - {"snapshotId", "profileId", "anchor", "target", "offset", "limit", "status", "query", "threadId"}:
                    return self.error(400, "Invalid thread search")
                current = self.state.versions[0] if self.state.versions else None
                if not current or body.get("snapshotId") != current.snapshot_id or body.get("profileId") != current.profile:
                    return self.error(409, "Reload the snapshot")
                try:
                    page = review_comment_store.thread_page(self.state.project, current,
                        body.get("anchor"), body.get("target"), body.get("offset", 0),
                        body.get("limit", 50), body.get("status"), body.get("query", ""), body.get("threadId"))
                except (TypeError, ValueError):
                    return self.error(400, "Invalid thread search")
                return self.send(encode(dict(snapshotId=current.snapshot_id, profileId=current.profile, **page)))
            if self.path == "/api/v1/eda-candidate-import":
                from sael.integration import eda_candidate_import as eda_import
                common = {"snapshotId", "profileId", "action", "candidate", "summary"}
                action = body.get("action")
                if (action not in ("review", "publish") or set(body) !=
                        (common if action == "review" else common | {"reviewDigest", "reason", "confirmed"})):
                    return self.error(400, "Invalid EDA import request")
                with self.state.lock:
                    current = self.state.versions[0] if self.state.versions else None
                    if not current or (body["snapshotId"], body["profileId"]) != (current.snapshot_id, current.profile):
                        return self.error(409, "Snapshot or profile changed")
                    try:
                        if action == "review":
                            result = eda_import.review(current, body["candidate"], body["summary"])
                        else:
                            if body["confirmed"] is not True:
                                return self.error(400, "Explicit publication confirmation required")
                            with publication_lock(self.state.project):
                                latest = model_loader.load(self.state.project, self.state.profile, previous=current, verify=True)
                                if latest.fatal or latest.snapshot_id != current.snapshot_id:
                                    return self.error(409, "Project changed; reload and review again")
                                result = eda_import.publish(latest, body["candidate"], body["summary"],
                                                            body["reviewDigest"], body["reason"])
                                updated = self.state.publish(model_loader.load(self.state.project, self.state.profile, previous=latest))
                                result["newSnapshotId"] = updated.snapshot_id
                    except (Changed, OSError) as exc:
                        return self.error(409, str(exc))
                    except (ValueError, TypeError, KeyError) as exc:
                        return self.error(400, str(exc))
                return self.send(encode(result))
            if self.path in ("/api/v1/sta-slack-candidate", "/api/v1/cdc-rule-candidate"):
                if self.path == "/api/v1/sta-slack-candidate":
                    from sael.integration.sta_slack_review import candidate
                else:
                    from sael.integration.cdc_rule_review import candidate
                with self.state.lock:
                    model = self.state.versions[0] if self.state.versions else None
                if not model or body.get("snapshotId") != model.snapshot_id or body.get("profileId") != model.profile:
                    return self.error(409, "Snapshot or profile changed")
                try:
                    result = candidate(model, body)
                except Changed:
                    return self.error(409, "Report changed")
                except (ValueError, TypeError, KeyError, OSError) as exc:
                    return self.error(400, str(exc))
                with self.state.lock:
                    if not self.state.versions or self.state.versions[0] is not model:
                        return self.error(409, "Snapshot or profile changed")
                return self.send(encode(result))
            if self.path == "/api/v1/fsm-draft-preview":
                from sael.analysis.fsm_view_model import preview_draft
                with self.state.lock:
                    model = self.state.versions[0] if self.state.versions else None
                    if set(body) != {"snapshotId", "profileId", "fsm"}:
                        return self.error(400, "Invalid FSM draft request")
                    if not model or body["snapshotId"] != model.snapshot_id or body["profileId"] != model.profile:
                        return self.error(409, "Snapshot or profile changed")
                    fsm = body["fsm"]
                    record = model.records.get(fsm.get("id")) if isinstance(fsm, dict) else None
                    if not record or record.get("kind") != "Fsm":
                        return self.error(400, "Unknown FSM")
                    try:
                        result = preview_draft(fsm)
                    except (ValueError, TypeError, KeyError) as exc:
                        return self.error(400, str(exc))
                return self.send(encode(dict(snapshotId=model.snapshot_id, profileId=model.profile, **result)))
            if self.path == "/api/v1/source-range-batch":
                if (set(body) != {"snapshotId", "ranges"} or not isinstance(body["ranges"], list)
                        or not 1 <= len(body["ranges"]) <= 64):
                    return self.error(400, "Invalid source range batch")
                model = self.state.versions[0] if self.state.versions else None
                if not model or body["snapshotId"] != model.snapshot_id:
                    return self.error(409, "Snapshot changed")
                readers, items, total = {}, [], 0
                try:
                    with ExitStack() as stack:
                        for index, item in enumerate(body["ranges"]):
                            if (not isinstance(item, dict) or set(item) != {"artifact", "hash", "span"}
                                    or not isinstance(item["artifact"], str) or not isinstance(item["hash"], str)
                                    or not isinstance(item["span"], dict)):
                                raise ValueError("Invalid source range")
                            span = item["span"]
                            keys = ("startLine", "startColumn", "endLine", "endColumn")
                            if set(span) != set(keys) or any(type(span[k]) is not int or not 1 <= span[k] < 10**12 for k in keys):
                                raise ValueError("Invalid source coordinates")
                            source = model.sources.get(item["artifact"])
                            if source is None or source.hash != item["hash"]:
                                items.append(dict(index=index, status="stale"))
                                continue
                            if item["artifact"] not in readers:
                                if len(readers) >= 16:
                                    raise ValueError("Too many source files")
                                readers[item["artifact"]] = stack.enter_context(source_index.ValidationReader(source))
                            try:
                                text = readers[item["artifact"]].range_text(*(span[k] for k in keys))
                            except (ValueError, UnicodeError):
                                items.append(dict(index=index, status="invalid"))
                                continue
                            total += len(text.encode("utf-8"))
                            if total > 512 * 1024:
                                raise ValueError("Source range batch exceeds limit")
                            items.append(dict(index=index, status="ok", text=text))
                except (Changed, OSError):
                    return self.error(409, "Source changed")
                except ValueError as exc:
                    return self.error(400, str(exc))
                return self.send(encode(dict(snapshotId=model.snapshot_id, items=items)))
            if self.path == "/api/v1/pattern-editor/generation-preview":
                from sael.verification import pattern_editor_store, pattern_to_sva, pattern_to_uvm
                with self.state.lock:
                    model = self.state.versions[0] if self.state.versions else None
                    if not model:
                        return self.error(409, "Snapshot unavailable")
                    if set(body) != {"draftRequest", "bindings"} or not isinstance(body["draftRequest"], dict) \
                            or not isinstance(body["bindings"], dict):
                        return self.error(400, "Invalid generation preview")
                    draft = body["draftRequest"]
                    if draft.get("action") != "preview":
                        return self.error(400, "Preview only")
                    try:
                        checked = pattern_editor_store.process(model, draft)
                        pattern = draft["pattern"]
                        result = dict(uvm=pattern_to_uvm.convert(pattern, body["bindings"].get("uvm")),
                                      sva=pattern_to_sva.convert(pattern, body["bindings"].get("sva")),
                                      diagnostics=checked["diagnostics"])
                    except pattern_editor_store.DraftConflict as exc:
                        return self.error(409, str(exc))
                    except (ValueError, TypeError, KeyError, sqlite3.Error) as exc:
                        return self.error(400, str(exc))
                return self.send(encode(dict(snapshotId=model.snapshot_id, profileId=model.profile, **result)))
            if self.path == "/api/v1/pattern-editor/draft":
                from sael.verification import pattern_editor_store
                with self.state.lock:
                    model = self.state.versions[0] if self.state.versions else None
                    if not model:
                        return self.error(409, "Snapshot unavailable")
                    try:
                        result = pattern_editor_store.process(model, body)
                    except pattern_editor_store.DraftConflict as exc:
                        return self.error(409, str(exc))
                    except (ValueError, TypeError, KeyError, sqlite3.Error) as exc:
                        return self.error(400, str(exc))
                return self.send(encode(dict(snapshotId=model.snapshot_id, profileId=model.profile, **result)))
            if self.path == "/api/v1/pattern-editor/issue-id":
                from sael.verification.pattern_editor_ids import issue_row_id
                with self.state.lock:
                    model = self.state.versions[0] if self.state.versions else None
                    if set(body) != {"snapshotId", "patternId", "revision", "kind", "issued"}:
                        return self.error(400, "Invalid pattern draft request")
                    if not model or body["snapshotId"] != model.snapshot_id:
                        return self.error(409, "Snapshot changed")
                    pattern = model.records.get(body["patternId"])
                    if not pattern or pattern.get("kind") != "VerificationPattern" or pattern["revision"] != body["revision"]:
                        return self.error(409, "Pattern revision changed")
                    try:
                        row_id = issue_row_id(pattern, body["kind"], body["issued"])
                    except (TypeError, ValueError) as exc:
                        return self.error(400, str(exc))
                return self.send(encode(dict(id=row_id, snapshotId=model.snapshot_id, revision=pattern["revision"])))
            if self.path == "/api/v1/review-threads":
                import sael.review.review_comment_store as review_comment_store
                from sael.review.reviews import Conflict
                with self.state.lock:
                    current = self.state.versions[0] if self.state.versions else None
                    if not current:
                        return self.error(409, "Reload the snapshot")
                    try:
                        thread = review_comment_store.update(self.state.project, current, body)
                    except Conflict as exc:
                        return self.error(409, str(exc))
                    except PermissionError as exc:
                        return self.error(403, str(exc))
                    except (ValueError, KeyError, TypeError) as exc:
                        return self.error(400, str(exc))
                return self.send(encode(dict(thread=thread)))
            if self.path == "/api/v1/signoff-preview":
                import sael.verification.verification_signoff as signoff
                model = self.state.versions[0] if self.state.versions else None
                if not model or set(body) != {"snapshot", "document"} or body["snapshot"] != model.snapshot_id:
                    return self.error(409, "Reload the snapshot")
                doc = body["document"]
                if not isinstance(doc, dict) or not isinstance(doc.get("baseline"), dict) or not isinstance(doc.get("gates"), list):
                    return self.error(400, "Invalid signoff document")
                baseline = doc["baseline"]
                if baseline.get("snapshotId") != model.snapshot_id or model.profile not in (baseline.get("profileRefs") or []):
                    return self.error(409, "Signoff baseline does not match the current snapshot and profile")
                try:
                    evaluation = signoff.evaluate_gates(baseline, doc["gates"])
                    table = signoff.gate_table(evaluation)
                    details = {g["id"]: signoff.drill_down(g, r) for g, r in zip(doc["gates"], evaluation["gates"])}
                    report = signoff.export(baseline, doc["gates"], doc.get("decisions") or [],
                                            doc.get("evidenceAudit") or [], doc.get("scopeApproval"))
                except (KeyError, TypeError, ValueError, AttributeError) as exc:
                    return self.error(400, "Invalid signoff document: " + str(exc))
                return self.send(encode(dict(snapshotId=model.snapshot_id, profileId=model.profile,
                                             table=table, details=details, report=report)))
            if self.path == "/api/v1/perspective-requeue":
                fields = {"snapshot", "scope", "generation", "occurrence", "perspective", "actor", "reason"}
                with self.state.lock:
                    current = self.state.versions[0] if self.state.versions else None
                    if set(body) != fields or current is None or body["snapshot"] != current.snapshot_id:
                        return self.error(409, "Reload the snapshot")
                    import sael.core.perspective_workbench as perspective_workbench
                    try:
                        data = perspective_workbench.request_requeue(self.state.project, current.snapshot_id,
                            current.profile, body["scope"], body["generation"], body["occurrence"],
                            body["perspective"], body["actor"], body["reason"])
                    except (KeyError, ValueError, OSError) as exc:
                        return self.error(409, "Requeue request invalid: " + str(exc))
                return self.send(encode(dict(snapshotId=current.snapshot_id, data=data)))
            if self.path == "/api/v1/source-identity-review":
                import sael.source.source_identity_view as source_identity_view
                from sael.source.source_identity import Conflict
                snapshot = body.pop("snapshot", None)
                with self.state.lock:
                    current = self.state.versions[0] if self.state.versions else None
                    if current is None or snapshot != current.snapshot_id:
                        return self.error(409, "Reload the snapshot")
                    try:
                        data = source_identity_view.review(self.state.project, current, body)
                    except (Conflict, FileNotFoundError, OSError):
                        return self.error(409, "Source or review changed; reload and compare again")
                    except ValueError:
                        return self.error(400, "Invalid source review")
                return self.send(encode(dict(snapshotId=snapshot, data=data)))
            if self.path == "/api/v1/impact-evidence-review":
                import sael.analysis.impact_evidence_reuse as reuse
                fields = {"snapshot", "baseline", "run", "expectedDigest", "expectedVersion", "requestId", "actor",
                          "decision", "reason", "basis", "inputChangeBasis", "dependencyComplete", "unresolvedScope", "frontier"}
                if (set(body) != fields or not isinstance(body["run"], str)
                        or not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,199}", body["run"])):
                    return self.error(400, "Invalid evidence review")
                with self.state.lock, publication_lock(self.state.project):
                    versions = self.state.versions
                    current = versions[0] if versions else None
                    baseline = next((m for m in versions[1:] if m.snapshot_id == body["baseline"]), None)
                    if not current or current.snapshot_id != body["snapshot"] or not baseline:
                        return self.error(409, "Snapshot changed or baseline unavailable")
                    latest = model_loader.load(self.state.project, self.state.profile, previous=current, verify=True)
                    if latest.fatal:
                        return self.error(422, "Invalid project")
                    if latest.snapshot_id != current.snapshot_id:
                        self.state.publish(latest)
                        return self.error(409, "Snapshot changed")
                    try:
                        review = reuse.record_review(baseline, current, body["run"], expected_digest=body["expectedDigest"],
                            expected_version=body["expectedVersion"], request_id=body["requestId"], actor=body["actor"],
                            decision=body["decision"], reason=body["reason"], basis=body["basis"],
                            input_change_basis=body["inputChangeBasis"], dependency_complete=body["dependencyComplete"],
                            unresolved_scope=body["unresolvedScope"], frontier=body["frontier"])
                    except (KeyError, TypeError, ValueError, OSError) as exc:
                        return self.error(409, str(exc))
                return self.send(encode(dict(snapshotId=current.snapshot_id, data=review)))
            if self.path == "/api/v1/formal-workbench":
                import sael.verification.formal_workbench_gateway as formal
                model = self.state.versions[0] if self.state.versions else None
                if not model or set(body) != {"snapshot", "operation", "payload", "actor", "reason"} or body["snapshot"] != model.snapshot_id:
                    return self.error(409, "Snapshot changed or invalid formal request")
                if body["operation"] not in {"scopes", "models", "obligations", "inspect", "translation", "locate"}:
                    with self.state.lock, publication_lock(self.state.project):
                        latest = model_loader.load(self.state.project, self.state.profile, previous=model, verify=True)
                        if latest.fatal:
                            return self.error(422, "Invalid project")
                        if latest.snapshot_id != model.snapshot_id:
                            self.state.publish(latest)
                            return self.error(409, "Snapshot changed")
                try:
                    data = formal.dispatch(self.state.project, model.snapshot_id, model.profile, body["operation"],
                        body["payload"], body["actor"], body["reason"])
                except (KeyError, TypeError, ValueError, OSError) as exc:
                    return self.error(409, str(exc))
                return self.send(encode(dict(snapshotId=model.snapshot_id, data=data)))
            if self.path == "/api/v1/coverage-resolution":
                import sael.verification.coverage_resolution as resolution
                import sael.source.readonly_scope_cache as readonly_scope_cache
                if (set(body) != {"snapshot", "scope", "operation", "payload"}
                        or not self.state.versions or body["snapshot"] != self.state.versions[0].snapshot_id):
                    return self.error(409, "Snapshot changed")
                _, scope = readonly_scope_cache.current_scope(self.state.project, body["snapshot"],
                    self.state.versions[0].profile, body["scope"])
                if scope is None or not isinstance(body["payload"], dict):
                    return self.error(400, "Invalid coverage scope or payload")
                p, op, root = body["payload"], body["operation"], self.state.project
                try:
                    if op == "history" and set(p) <= {"family", "axis"}:
                        data = resolution.history(root, scope, **p)
                    elif op == "residual" and set(p) <= {"snapshotId", "view", "offset", "group"}:
                        data = resolution.residual_page(root, scope, p["snapshotId"], view=p.get("view", "remaining"),
                            offset=p.get("offset", 0), group=p.get("group"))
                    elif op == "groups" and set(p) <= {"snapshotId", "groupIds", "offset"}:
                        data = resolution.groups(root, scope, p["snapshotId"], group_ids=p.get("groupIds"), offset=p.get("offset", 0))
                    elif op == "preview" and set(p) == {"snapshotId", "ids"}:
                        data = resolution.preview(root, scope, p["snapshotId"], p["ids"])
                    elif op == "generated-cell" and set(p) == {"snapshotId", "memberId"}:
                        data = resolution.generated_cell(root, scope, p["snapshotId"], p["memberId"])
                    elif op in ("assignment-preview", "assign", "assignments", "queue-preview", "queue"):
                        from sael.verification import coverage_reprocessing as reprocessing
                        if op == "assignment-preview" and set(p) == {"snapshotId", "ids", "assignee", "reason"}:
                            data = reprocessing.plan(root, scope, p["snapshotId"], p["ids"], p["assignee"], p["reason"])
                        elif op == "assign" and set(p) == {"snapshotId", "ids", "assignee", "reason", "previewDigest"}:
                            data = reprocessing.assign(root, scope, p["snapshotId"], p["ids"], p["assignee"], p["reason"], p["previewDigest"])
                        elif op == "assignments" and set(p) <= {"snapshotId", "offset"}:
                            data = reprocessing.requests(root, scope, p["snapshotId"], p.get("offset", 0))
                        elif op == "queue-preview" and set(p) == {"snapshotId", "requestId"}:
                            data = reprocessing.queue_preview(root, scope, p["snapshotId"], p["requestId"])
                        elif op == "queue" and set(p) == {"snapshotId", "requestId", "previewDigest"}:
                            data = reprocessing.queue(root, scope, p["snapshotId"], p["requestId"], p["previewDigest"])
                        else:
                            return self.error(400, "Invalid assignment operation")
                    elif op == "selection" and set(p) <= {"snapshotId", "view", "group", "offset"}:
                        data = resolution.selection_page(root, scope, p["snapshotId"], view=p.get("view", "remaining"),
                            group=p.get("group"), offset=p.get("offset", 0))
                    elif op == "compare" and set(p) <= {"oldBinding", "oldId", "newBinding", "newId", "offset"}:
                        data = resolution.compare(root, scope, p["oldBinding"], p["oldId"], p["newBinding"], p["newId"],
                            offset=p.get("offset", 0))
                    else:
                        return self.error(400, "Invalid coverage operation")
                except (KeyError, TypeError, ValueError, OSError) as exc:
                    return self.error(409, str(exc))
                return self.send(encode(dict(snapshotId=body["snapshot"], data=data)))
            if self.path == "/api/v1/spec-review":
                import sael.review.spec_review_store as spec_review
                page_fields = {"operation", "snapshotId", "profileId", "kind", "offset"}
                if body.get("operation") == "page" and page_fields <= set(body) <= page_fields | {"order", "state", "priority", "queueId"}:
                    model = self.state.versions[0] if self.state.versions else None
                    if not model or (body["snapshotId"], body["profileId"]) != (model.snapshot_id, model.profile):
                        return self.error(409, "Snapshot changed")
                    result = spec_review.page(model, body["kind"], body["offset"],
                        order=body.get("order", "source"), state=body.get("state", "all"),
                        priority=body.get("priority", "all"), queue_id=body.get("queueId"))
                elif body.get("operation") == "history" and set(body) == {"operation", "snapshotId", "profileId", "targetId", "kind", "targetDigest", "before"}:
                    model = self.state.versions[0] if self.state.versions else None
                    if not model or (body["snapshotId"], body["profileId"]) != (model.snapshot_id, model.profile):
                        return self.error(409, "Snapshot changed")
                    result = spec_review.history(model, body["targetId"], body["kind"], body["targetDigest"], body["before"])
                elif body.get("operation") == "receipt" and set(body) == {"operation", "decision"}:
                    model = self.state.versions[0] if self.state.versions else None
                    if not model:
                        return self.error(409, "Snapshot changed")
                    result = spec_review.receipt(model, body["decision"], getpass.getuser())
                elif body.get("operation") == "write" and set(body) == {"operation", "decision"}:
                    with self.state.lock, publication_lock(self.state.project):
                        model = model_loader.load(self.state.project, self.state.profile,
                            previous=self.state.versions[0] if self.state.versions else None, verify=True)
                        if model.fatal:
                            return self.error(422, "Invalid project")
                        if not self.state.versions or model.snapshot_id != self.state.versions[0].snapshot_id:
                            self.state.publish(model)
                            return self.error(409, "Snapshot changed")
                        try:
                            result = spec_review.write(model, body["decision"], getpass.getuser())
                        except ValueError as exc:
                            if "conflict" in str(exc) or "changed" in str(exc):
                                return self.error(409, str(exc))
                            raise
                else:
                    return self.error(400, "Invalid specification review request")
                return self.send(encode(result))
            if self.path == "/api/v1/implementation-approval":
                from sael.verification import implementation_approval_store as approval
                from sael.verification.verification_source_inventory import build_index
                if set(body) != {"snapshotId", "profileId", "decision"}:
                    return self.error(400, "Invalid implementation approval request")
                with self.state.lock, publication_lock(self.state.project):
                    model = model_loader.load(self.state.project, self.state.profile,
                        previous=self.state.versions[0] if self.state.versions else None, verify=True)
                    if model.fatal:
                        return self.error(422, "Invalid project")
                    if (not self.state.versions or model.snapshot_id != self.state.versions[0].snapshot_id
                            or (body["snapshotId"], body["profileId"]) != (model.snapshot_id, model.profile)):
                        self.state.publish(model)
                        return self.error(409, "Snapshot changed")
                    try:
                        key = model.snapshot_id, model.profile
                        with self.state.verification_inventory_lock:
                            index = self.state.verification_inventories.get(key)
                            if index is None:
                                index = build_index(model)
                                self.state.verification_inventories[key] = index
                                while len(self.state.verification_inventories) > 2:
                                    self.state.verification_inventories.popitem(last=False)
                        result = approval.write(model, index, body["decision"], getpass.getuser())
                    except ValueError as exc:
                        if "conflict" in str(exc) or "changed" in str(exc):
                            return self.error(409, str(exc))
                        raise
                return self.send(encode(result))
            if self.path == "/api/v1/verification-semantic-review":
                import sael.verification.verification_semantic_store as semantic
                if body.get("operation") == "read" and set(body) == {"operation", "snapshotId", "profileId", "traceId"}:
                    model = self.state.versions[0] if self.state.versions else None
                    if not model or (body["snapshotId"], body["profileId"]) != (model.snapshot_id, model.profile):
                        return self.error(409, "Snapshot changed")
                    result = semantic.read(model, body["traceId"])
                elif body.get("operation") == "preview-aspects" and set(body) == {
                        "operation", "snapshotId", "profileId", "traceId", "traceDigest", "role", "observed", "expected"}:
                    model = self.state.versions[0] if self.state.versions else None
                    if not model or (body["snapshotId"], body["profileId"]) != (model.snapshot_id, model.profile):
                        return self.error(409, "Snapshot changed")
                    try:
                        result = semantic.preview(model, body["traceId"], body["traceDigest"], body["role"],
                                                  body["observed"], body["expected"])
                    except (ValueError, TypeError) as exc:
                        return self.error(409 if "changed" in str(exc) else 400, str(exc))
                elif body.get("operation") == "write" and set(body) == {"operation", "judgment"}:
                    with self.state.lock, publication_lock(self.state.project):
                        model = model_loader.load(self.state.project, self.state.profile,
                            previous=self.state.versions[0] if self.state.versions else None, verify=True)
                        if model.fatal:
                            return self.error(422, "Invalid project")
                        if not self.state.versions or model.snapshot_id != self.state.versions[0].snapshot_id:
                            self.state.publish(model)
                            return self.error(409, "Snapshot changed")
                        try:
                            result = semantic.write(model, body["judgment"], getpass.getuser())
                        except ValueError as exc:
                            if "conflict" in str(exc) or "changed" in str(exc):
                                return self.error(409, str(exc))
                            raise
                else:
                    return self.error(400, "Invalid semantic review request")
                return self.send(encode(result))
            if self.path == "/api/v1/rtl-semantic-review":
                import sael.analysis.rtl_semantic_store as semantic
                operation = body.get("operation")
                if operation == "read":
                    if set(body) != {"operation", "snapshotId", "profileId", "traceId", "instance"}:
                        return self.error(400, "Invalid semantic review request")
                    model = self.state.versions[0] if self.state.versions else None
                    if not model or (body["snapshotId"], body["profileId"]) != (model.snapshot_id, model.profile):
                        return self.error(409, "Snapshot changed")
                    result = semantic.read(model, body["traceId"], body["instance"])
                elif operation in ("execution", "execution-records"):
                    fields = {"operation", "snapshotId", "profileId", "traceId", "instance", "offset"}
                    if operation == "execution-records":
                        fields.update(("patternId", "checkpointId"))
                    if set(body) != fields:
                        return self.error(400, "Invalid execution evidence request")
                    model = self.state.versions[0] if self.state.versions else None
                    if not model or (body["snapshotId"], body["profileId"]) != (model.snapshot_id, model.profile):
                        return self.error(409, "Snapshot changed")
                    from sael.verification.checkpoint_evidence import CheckpointEvidence
                    with model.checkpoint_evidence_lock:
                        if model.checkpoint_evidence_index is None:
                            model.checkpoint_evidence_index = CheckpointEvidence(model)
                        evidence_index = model.checkpoint_evidence_index
                    if operation == "execution":
                        result = semantic.execution_page(model, body["traceId"], body["instance"],
                                                         evidence_index, body["offset"])
                    else:
                        result = semantic.execution_records(model, body["traceId"], body["instance"], evidence_index,
                                                            body["patternId"], body["checkpointId"], body["offset"])
                elif operation in ("reverse", "signal"):
                    import sael.analysis.rtl_reverse_inventory as reverse
                    required = {"operation", "snapshotId", "profileId", "artifactId", "module", "offset"}
                    if operation == "signal":
                        required.add("symbol")
                    if set(body) != required:
                        return self.error(400, "Invalid reverse inventory request")
                    if operation == "signal" and (not isinstance(body["symbol"], str) or
                            not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]{0,255}", body["symbol"])):
                        return self.error(400, "Invalid signal name")
                    model = self.state.versions[0] if self.state.versions else None
                    if not model or (body["snapshotId"], body["profileId"]) != (model.snapshot_id, model.profile):
                        return self.error(409, "Snapshot changed")
                    art, module = body["artifactId"], body["module"]
                    record = model.records.get(art, {})
                    if (record.get("artifactKind") != "rtl" or model.profile not in model_loader.profiles(record)
                            or art not in model.sources or not isinstance(module, str)
                            or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]{0,255}", module)):
                        return self.error(400, "RTL artifact and module required")
                    if not self.state.search_slots.acquire(blocking=False):
                        return self.error(429, "RTL inventory is busy")
                    try:
                        inventory = model.rtl_reverse_indexes.get_or_build((art, module),
                            lambda: reverse.Inventory(model, art, module))
                        result = (inventory.signal_page(model, body["symbol"], body["offset"])
                                  if operation == "signal" else inventory.page(model, body["offset"]))
                    finally:
                        self.state.search_slots.release()
                elif operation == "write" and set(body) == {"operation", "judgment"}:
                    with self.state.lock, publication_lock(self.state.project):
                        model = model_loader.load(self.state.project, self.state.profile,
                            previous=self.state.versions[0] if self.state.versions else None, verify=True)
                        if model.fatal:
                            return self.error(422, "Invalid project")
                        if not self.state.versions or model.snapshot_id != self.state.versions[0].snapshot_id:
                            self.state.publish(model)
                            return self.error(409, "Snapshot changed")
                        try:
                            result = semantic.write(model, body["judgment"], getpass.getuser())
                        except ValueError as exc:
                            if "conflict" in str(exc) or "changed" in str(exc):
                                return self.error(409, str(exc))
                            raise
                else:
                    return self.error(400, "Invalid semantic review operation")
                return self.send(encode(dict(data=result)))
            if self.path == "/api/v1/gui-release-workbench":
                from sael.core import gui_release_workbench
                versions = self.state.versions
                if (set(body) != {"snapshot", "profile", "operation", "payload", "reason"}
                        or not isinstance(body["payload"], dict) or not versions
                        or (body["snapshot"], body["profile"]) != (versions[0].snapshot_id, versions[0].profile)):
                    return self.error(409, "GUI release scope changed")
                context = dict(projectId=versions[0].config["projectId"], snapshotId=versions[0].snapshot_id,
                               profileId=versions[0].profile, instanceId=self.state.instance_id)
                try:
                    result = gui_release_workbench.action(self.state.project, context, body["operation"],
                        body["payload"], getpass.getuser(), body["reason"])
                except (ValueError, KeyError, OSError, sqlite3.Error, TypeError) as exc:
                    return self.error(400, str(exc))
                return self.send(encode(result))
            if self.path == "/api/v1/workflow-progress":
                import sael.core.workflow_progress as workflow_progress
                versions = self.state.versions
                if (not versions or body.get("snapshot") != versions[0].snapshot_id
                    or body.get("profile") != versions[0].profile):
                    return self.error(409, "Workflow snapshot changed")
                try:
                    args = (self.state.project, body["snapshot"], body["profile"], body["scenario"])
                    if body.get("operation") == "read":
                        result = workflow_progress.read(*args, target=body.get("target"))
                    elif body.get("operation") == "write":
                        result = workflow_progress.write(*args, body["version"], body["state"], body["note"], body["refs"],
                                                         target=body.get("target"))
                    else:
                        return self.error(400, "Unknown workflow operation")
                except (KeyError, ValueError) as exc:
                    return self.error(409, str(exc))
                return self.send(encode(result))
            if self.path == "/api/v1/human-review-action":
                if (set(body) != {"snapshot", "scope", "operation", "payload"} or not self.state.versions or
                    body["snapshot"] != self.state.versions[0].snapshot_id or not isinstance(body["payload"], dict)
                    or not isinstance(body["scope"], str) or not body["scope"]):
                    return self.error(400, "Invalid human review request")
                import sael.core.origin_workbench as origin_workbench
                import sael.review.human_review_store as human_review_store
                try:
                    _, scope = origin_workbench.current_scope(self.state.project, body["snapshot"],
                        self.state.versions[0].profile, body["scope"])
                    p = body["payload"]
                    if body["operation"] == "page":
                        result = human_review_store.read_page(self.state.project, scope, p["metric"],
                            p.get("offset", 0), p.get("limit", 50), target=p.get("target"))
                    elif body["operation"] == "summary":
                        result = human_review_store.review_summary(self.state.project, scope, p["metric"])
                    elif body["operation"] == "history":
                        if set(p) - {"metric", "target", "before", "limit"}:
                            return self.error(400, "Invalid review history query")
                        result = human_review_store.decision_history(self.state.project, scope, p["metric"],
                            p["target"], p.get("before"), p.get("limit", 25))
                    elif body["operation"] == "receipt":
                        if set(p) != {"metric", "target", "key", "previewDigest"}:
                            return self.error(400, "Invalid decision receipt query")
                        result = human_review_store.decision_receipt(self.state.project, scope, p["metric"],
                            p["target"], p["key"], p["previewDigest"])
                    elif body["operation"] == "bulk-receipt":
                        if set(p) != {"metric", "members", "actor", "reason", "key", "previewDigest"}:
                            return self.error(400, "Invalid bulk receipt query")
                        result = human_review_store.bulk_decision_receipt(self.state.project, scope, p["metric"],
                            p["members"], p["actor"], p["reason"], p["key"], p["previewDigest"])
                    elif body["operation"] in ("preview", "commit"):
                        result = human_review_store.decide(self.state.project, scope, p["metric"], p["target"],
                            p["actor"], p["decision"], p["reason"], p["version"], p["key"],
                            p.get("previewDigest"), body["operation"] == "commit", due=p.get("due"), owner=p.get("owner"))
                    elif body["operation"] in ("bulk-preview", "bulk-commit"):
                        result = human_review_store.bulk_approve(self.state.project, scope, p["metric"], p["members"],
                            p["actor"], p["reason"], p["key"], p.get("previewDigest"),
                            body["operation"] == "bulk-commit", p.get("confirmedTargets", ()),
                            p.get("commonConfirmed") is True)
                    elif body["operation"] == "sample-create":
                        result = human_review_store.audit_sample_create(self.state.project, scope, p["metric"],
                            p["actor"], p["size"], p["seed"])
                    elif body["operation"] == "sample-read":
                        result = human_review_store.audit_sample_read(self.state.project, scope, p["metric"], p["id"])
                    elif body["operation"] == "sample-check":
                        result = human_review_store.audit_sample_check(self.state.project, scope, p["metric"],
                            p["id"], p["target"], p["version"], p["actor"])
                    elif body["operation"] == "gate-input":
                        result = human_review_store.gate_input(self.state.project, scope, p["metric"], p["gateId"])
                        result = dict(denominatorState=result["denominatorState"],
                            expected=len(result["expected"]) if "expected" in result else None,
                            approved=len(result["approved"]) if "approved" in result else None,
                            expectedSetDigest=result.get("expectedSetDigest"), evidenceRefs=result.get("evidenceRefs"))
                    else:
                        return self.error(400, "Unknown human review operation")
                except (KeyError, ValueError, OSError) as exc:
                    return self.error(409, str(exc))
                return self.send(encode(dict(snapshotId=body["snapshot"], data=result)))
            if self.path == "/api/v1/run-action":
                if (set(body) != {"snapshot", "task", "operation", "actor", "reason", "shardDigest", "payload"} or
                    not self.state.versions or body["snapshot"] != self.state.versions[0].snapshot_id or
                    not all(isinstance(body[k], str) for k in ("task", "operation", "actor", "reason", "shardDigest"))):
                    return self.error(400, "Invalid run action")
                import sael.verification.run_workbench as run_workbench
                from sael.verification.run_ledger import LedgerError
                try:
                    result = run_workbench.action(self.state.project, body["snapshot"], self.state.versions[0].profile,
                        body["task"], body["operation"], body["actor"], body["reason"], body["shardDigest"], body["payload"])
                except (KeyError, ValueError, OSError, LedgerError) as exc:
                    return self.error(409, str(exc))
                return self.send(encode(dict(snapshotId=body["snapshot"], data=result)))
            if self.path == "/api/v1/budget-preview":
                if (set(body) != {"snapshot", "task", "options"} or not self.state.versions or
                    body["snapshot"] != self.state.versions[0].snapshot_id):
                    return self.error(409, "Reload the snapshot")
                if not isinstance(body["task"], str) or not isinstance(body["options"], dict):
                    return self.error(400, "Invalid budget preview")
                import sael.core.planner_workbench as planner_workbench
                try:
                    result = planner_workbench.budget_preview(self.state.project, body["snapshot"],
                        self.state.versions[0].profile, body["task"], body["options"])
                except (KeyError, ValueError) as exc:
                    return self.error(409, str(exc))
                return self.send(encode(dict(snapshotId=body["snapshot"], data=result)))
            if self.path == "/api/v1/planner-revise":
                fields = {"snapshot", "tasks", "operation", "splitReason", "actor", "reason",
                          "shardDigest", "previewDigest", "commit"}
                if (set(body) != fields or not self.state.versions or
                    body["snapshot"] != self.state.versions[0].snapshot_id):
                    return self.error(409, "Reload the snapshot")
                if (not isinstance(body["tasks"], list) or not all(isinstance(t, str) for t in body["tasks"]) or
                    not all(isinstance(body[k], str) for k in ("operation", "actor", "reason", "shardDigest")) or
                    type(body["commit"]) is not bool or
                    not (body["previewDigest"] is None or isinstance(body["previewDigest"], str))):
                    return self.error(400, "Invalid plan edit")
                import sael.core.planner_workbench as planner_workbench
                try:
                    result = planner_workbench.revise(self.state.project, body["snapshot"], self.state.versions[0].profile,
                        body["tasks"], body["operation"], body["splitReason"], body["actor"], body["reason"],
                        body["shardDigest"], body["previewDigest"], body["commit"])
                except (KeyError, ValueError) as exc:
                    return self.error(409, str(exc))
                return self.send(encode(dict(snapshotId=body["snapshot"], data=result)))
            if self.path == "/api/v1/origin-action":
                if (set(body) != {"snapshot", "scope", "action", "payload", "actor", "reason"} or
                    not self.state.versions or body["snapshot"] != self.state.versions[0].snapshot_id):
                    return self.error(409, "Reload the snapshot")
                if (not all(isinstance(body[k], str) for k in ("scope", "action", "actor", "reason")) or
                    not isinstance(body["payload"], dict)):
                    return self.error(400, "Invalid origin action")
                import sael.core.origin_workbench as origin_workbench
                p, profile = body["payload"], self.state.versions[0].profile
                try:
                    if body["action"] == "submit":
                        result = origin_workbench.submit(self.state.project, body["snapshot"], profile, body["scope"],
                            p["run"], p["item"], p["kind"], body["actor"], body["reason"])
                    else:
                        result = origin_workbench.review_bound(self.state.project, body["snapshot"], profile,
                            body["scope"], p["id"], body["action"], p["value"], body["actor"], body["reason"],
                            p.get("humanReview"), p.get("foundIn"))
                except KeyError:
                    return self.error(404, "Unknown origin record")
                except ValueError as exc:
                    return self.error(409, str(exc))
                return self.send(encode(dict(snapshotId=body["snapshot"], data=result)))
            if self.path == "/api/v1/atomic-revise":
                if (set(body) != {"snapshot", "run", "changes", "actor", "previewDigest"} or
                    not self.state.versions or body["snapshot"] != self.state.versions[0].snapshot_id):
                    return self.error(409, "Reload the snapshot")
                if (type(body["run"]) is not int or not isinstance(body["changes"], dict) or
                    not isinstance(body["actor"], str) or
                    not (body["previewDigest"] is None or isinstance(body["previewDigest"], str))):
                    return self.error(400, "Invalid revision")
                import sael.core.atomic_workbench as atomic_workbench
                try:
                    result = atomic_workbench.revise_bound(self.state.project, body["snapshot"],
                        self.state.versions[0].profile, body["run"], body["changes"], body["actor"], body["previewDigest"])
                except KeyError:
                    return self.error(404, "Unknown run")
                except ValueError as exc:
                    return self.error(409, str(exc))
                return self.send(encode(dict(snapshotId=body["snapshot"], data=result)))
            if self.path == "/api/v1/atomic-review":
                if (set(body) != {"snapshot", "run", "draft", "decision", "actor", "note"} or
                    not self.state.versions or body["snapshot"] != self.state.versions[0].snapshot_id):
                    return self.error(409, "Reload the snapshot")
                if (type(body["run"]) is not int or not all(isinstance(body[k], str) for k in
                    ("draft", "decision", "actor", "note"))):
                    return self.error(400, "Invalid review")
                import sael.core.atomic_workbench as atomic_workbench
                try:
                    atomic_workbench.decide_bound(self.state.project, body["snapshot"], self.state.versions[0].profile,
                        body["run"], body["draft"], body["decision"], body["actor"], body["note"])
                except KeyError:
                    return self.error(404, "Unknown draft")
                except ValueError as exc:
                    return self.error(409, str(exc))
                return self.send(encode(dict(snapshotId=body["snapshot"], saved=True)))
            if self.path == "/api/v1/specification-inventory":
                import sael.core.spec_inventory as spec_inventory
                if not self.state.versions or body.get("snapshot") != self.state.versions[0].snapshot_id:
                    return self.error(409, "Reload the snapshot")
                snapshot = body["snapshot"]
                jobs = spec_inventory.INVENTORY_JOBS
                if set(body) == {"snapshot", "action"} and body["action"] == "start":
                    try:
                        jid = jobs.start(self.state.project, snapshot, self.state.versions[0].profile)
                    except ValueError:
                        return self.error(409, "Inventory job already running or queue full")
                    result = jobs.status(jid, self.state.project, snapshot)
                elif set(body) == {"snapshot", "action", "jobId"} and body["action"] == "cancel":
                    try:
                        result = jobs.status(body["jobId"], self.state.project, snapshot, cancel=True)
                    except KeyError:
                        return self.error(404, "Unknown inventory job")
                else:
                    return self.error(400, "Invalid inventory action")
                return self.send(encode(dict(snapshotId=snapshot, data=result)))
            if self.path == "/api/v1/projects":
                sessions = getattr(self.server, "project_sessions", None)
                if sessions is None:
                    return self.error(503, "Project selection is unavailable")
                if body.get("action") == "list" and set(body) == {"action"}:
                    result = dict(projects=sessions.catalog(), currentProjectId=sessions.project_id(self.state.project))
                elif (body.get("action") == "open"
                      and set(body) in ({"action", "projectId"}, {"action", "projectId", "profileId"})):
                    if "profileId" in body and not isinstance(body["profileId"], str):
                        return self.error(422, "Invalid profile")
                    result = dict(url=sessions.open(body.get("projectId"), body.get("profileId")))
                else:
                    return self.error(422, "Unknown project action")
                return self.send(encode(dict(data=result)))
            if self.path == "/api/v1/partition-target-assessment":
                import sael.combination.partition_frontier as partition_frontier
                from sael.core.plan_assessments import Conflict
                with self.state.lock, publication_lock(self.state.project):
                    previous = self.state.versions[0] if self.state.versions else None
                    model = model_loader.load(self.state.project, self.state.profile, previous=previous, verify=True)
                    if model.fatal:
                        return self.error(422, "Invalid project")
                    if previous is None or model.snapshot_id != previous.snapshot_id:
                        model = self.state.publish(model)
                    try:
                        result = partition_frontier.assess(model, body)
                    except Conflict as exc:
                        return self.error(409, str(exc))
                return self.send(encode(dict(data=result)))
            if self.path == "/api/v1/partition-frontier":
                import sael.combination.partition_frontier as partition_frontier
                from sael.core.plan_assessments import Conflict
                with self.state.lock, publication_lock(self.state.project):
                    previous = self.state.versions[0] if self.state.versions else None
                    model = model_loader.load(self.state.project, self.state.profile, previous=previous, verify=True)
                    if model.fatal:
                        return self.error(422, "Invalid project")
                    if previous is None or model.snapshot_id != previous.snapshot_id:
                        model = self.state.publish(model)
                    try:
                        result = partition_frontier.update(model, body)
                    except Conflict as exc:
                        return self.error(409, str(exc))
                return self.send(encode(dict(data=result)))
            if self.path == "/api/v1/partition-explore":
                import sael.combination.partition_space as partition_space
                with self.state.lock:
                    model = self.state.versions[0] if self.state.versions else None
                    if model is None or body.get("snapshotId") != model.snapshot_id:
                        return self.error(409, "Snapshot changed")
                    result = partition_space.page(model, body)
                return self.send(encode(dict(data=result)))
            if self.path in ("/api/v1/partition-drafts", "/api/v1/partition-review"):
                import sael.combination.partition_drafts as partition_drafts
                import sael.core.plan_assessments as plan_assessments
                with self.state.lock, publication_lock(self.state.project):
                    previous = self.state.versions[0] if self.state.versions else None
                    model = model_loader.load(self.state.project, self.state.profile, previous=previous, verify=True)
                    if model.fatal:
                        return self.error(422, "Invalid project")
                    if previous is None or model.snapshot_id != previous.snapshot_id:
                        model = self.state.publish(model)
                    try:
                        if self.path.endswith("partition-review"):
                            result = partition_drafts.review(model, body)
                        else:
                            if not isinstance(body.get("proposal"), dict) or body["proposal"].get("snapshotId") != model.snapshot_id:
                                return self.error(409, "Snapshot changed")
                            result = partition_drafts.save(model, body)
                    except plan_assessments.Conflict as exc:
                        return self.error(409, str(exc))
                return self.send(encode(dict(data=result)))
            if self.path == "/api/v1/integer-partition-preview":
                import sael.combination.integer_partitions as integer_partitions
                with self.state.lock:
                    model = self.state.versions[0] if self.state.versions else None
                    if model is None or body.get("snapshotId") != model.snapshot_id:
                        return self.error(409, "Snapshot changed")
                    result = integer_partitions.preview(model, body)
                return self.send(encode(dict(data=result)))
            if self.path == "/api/v1/plan-assessment":
                import sael.core.plan_assessments as plan_assessments
                with self.state.lock, publication_lock(self.state.project):
                    previous = self.state.versions[0] if self.state.versions else None
                    model = model_loader.load(self.state.project, self.state.profile, previous=previous, verify=True)
                    if model.fatal:
                        return self.error(422, "Invalid project")
                    if previous is None or model.snapshot_id != previous.snapshot_id:
                        model = self.state.publish(model)
                    try:
                        result = plan_assessments.submit(model, body)
                    except plan_assessments.Conflict as exc:
                        return self.error(409, str(exc))
                return self.send(encode(result))
            if self.path == "/api/v1/artifact-refresh":
                import sael.source.artifact_refresh as artifact_refresh
                required = {"snapshotId", "artifactId", "reason"}
                if (set(body) not in (required, required | {"planDigest"})
                        or not all(isinstance(v, str) for v in body.values())):
                    return self.error(422, "Invalid artifact refresh request")
                with self.state.lock:
                    previous = self.state.versions[0] if self.state.versions else None
                    if previous is None or previous.snapshot_id != body["snapshotId"]:
                        return self.error(409, "Reload the snapshot")
                    if "planDigest" in body:
                        data = artifact_refresh.apply(previous, body["artifactId"], body["reason"], body["planDigest"])
                        updated = self.state.publish(model_loader.load(self.state.project, self.state.profile,
                            previous=previous, verify=True))
                        data["newSnapshotId"] = updated.snapshot_id
                    else:
                        current = model_loader.load(self.state.project, self.state.profile, previous=previous, verify=True)
                        if current.fatal or current.snapshot_id != body["snapshotId"]:
                            if not current.fatal:
                                self.state.publish(current)
                            return self.error(409, "Reload the snapshot")
                        data = artifact_refresh.plan(current, body["artifactId"], body["reason"])[0]
                return self.send(encode(dict(data=data)))
            if self.path in ("/api/v1/ai-question-preview", "/api/v1/ai-answer-preview"):
                from sael.ai.ai_answer_preview import question_bundle
                from sael.ai.ai_answer_preview import preview_answer
                with self.state.lock:
                    model = self.state.versions[0] if self.state.versions else None
                    if model is None or body.get("snapshotId") != model.snapshot_id:
                        return self.error(409, "Answer snapshot is no longer current.")
                # Source reads can take time on large projects. The captured
                # snapshot is immutable; do not block other requests during IO.
                result = (question_bundle if self.path.endswith("question-preview") else preview_answer)(model, body)
                with self.state.lock:
                    if not self.state.versions or self.state.versions[0].snapshot_id != model.snapshot_id:
                        return self.error(409, "Answer snapshot is no longer current.")
                return self.send(encode(result))
            if self.path == "/api/v1/ai-review-view":
                import sael.ai.ai_review_view as ai_review_view
                with self.state.lock:
                    model = self.state.versions[0] if self.state.versions else None
                    if model is None or body.get("snapshotId") != model.snapshot_id:
                        return self.error(409, "Answer snapshot is no longer current.")
                result = ai_review_view.build(model, body, self.state.external_send_enabled)
                return self.send(encode(result))
            if self.path == "/api/v1/gap-review":
                if "actionId" in body:
                    required = {"snapshotId", "gapId", "actionId", "digest", "actor", "acknowledged"}
                    if (set(body) != required or type(body["acknowledged"]) is not bool
                            or not all(isinstance(body[k], str) for k in required - {"acknowledged"})):
                        return self.error(400, "Invalid formal gap approval")
                    from dataclasses import asdict
                    from sael.review.gap_approval import approve_registered
                    from sael.analysis.gap_review import GapConflict
                    with self.state.lock, publication_lock(self.state.project):
                        previous = self.state.versions[0] if self.state.versions else None
                        model = model_loader.load(self.state.project, self.state.profile, previous=previous, verify=True)
                        if model.fatal:
                            return self.error(422, "Invalid project")
                        if previous is None or model.snapshot_id != previous.snapshot_id:
                            model = self.state.publish(model)
                        action = model.records.get(body["actionId"], {})
                        if action.get("gapRef") != body["gapId"]:
                            return self.error(409, "Action does not refer to this gap")
                        try:
                            state, applied = approve_registered(model, body["actionId"], body["digest"],
                                body["snapshotId"], body["actor"], body["acknowledged"])
                        except GapConflict as exc:
                            return self.error(409, str(exc))
                    return self.send(encode(dict(state=asdict(state), applied=applied)))
                import sael.analysis.gap_workbench as gap_workbench
                from sael.analysis.gap_review import GapConflict
                with self.state.lock, publication_lock(self.state.project):
                    previous = self.state.versions[0] if self.state.versions else None
                    model = model_loader.load(self.state.project, self.state.profile, previous=previous, verify=True)
                    if model.fatal:
                        return self.error(422, "Invalid project")
                    if previous is None or model.snapshot_id != previous.snapshot_id:
                        model = self.state.publish(model)
                    try:
                        result = gap_workbench.submit(model, body)
                    except GapConflict as exc:
                        return self.error(409, str(exc))
                return self.send(encode(result))
            if self.path == "/api/v1/interaction-record-draft":
                from sael.combination import interaction_record_drafts as drafts
                required = {"snapshotId", "baseDigest", "revision", "case", "reason", "rebase"}
                if set(body) not in (required, required | {"reviewed"}):
                    return self.error(400, "Invalid interaction record request")
                with self.state.lock, publication_lock(self.state.project):
                    previous = self.state.versions[0] if self.state.versions else None
                    model = model_loader.load(self.state.project, self.state.profile, previous=previous, verify=True)
                    if model.fatal:
                        return self.error(422, "Invalid project")
                    if previous is None or model.snapshot_id != previous.snapshot_id:
                        model = self.state.publish(model)
                    try:
                        result = drafts.save(model, snapshot=body["snapshotId"], base_digest=body["baseDigest"],
                            revision=body["revision"], case=body["case"], reason=body["reason"],
                            rebase=body["rebase"], reviewed=body.get("reviewed"))
                    except drafts.DecisionDraftConflict as exc:
                        return self.error(409, str(exc))
                return self.send(encode(result))
            if self.path == "/api/v1/interaction-draft":
                import sael.combination.interaction_drafts as interaction_drafts
                required = {"snapshotId", "baseDigest", "revision", "table", "reason"}
                if set(body) not in (required, required | {"rebase"}):
                    return self.error(400, "Invalid interaction draft request")
                with self.state.lock, publication_lock(self.state.project):
                    previous = self.state.versions[0] if self.state.versions else None
                    model = model_loader.load(self.state.project, self.state.profile, previous=previous, verify=True)
                    if model.fatal:
                        return self.error(422, "Invalid project")
                    if previous is None or model.snapshot_id != previous.snapshot_id:
                        model = self.state.publish(model)
                    try:
                        result = interaction_drafts.save(model, snapshot=body["snapshotId"],
                            digest=body["baseDigest"], revision=body["revision"], table=body["table"],
                            reason=body["reason"], rebase=body.get("rebase", False))
                    except interaction_drafts.InteractionDraftConflict as exc:
                        return self.error(409, str(exc))
                return self.send(encode(result))
            if self.path == "/api/v1/decision-case-review":
                import sael.review.decision_case_review as decision_case_review
                from sael.core.decision_drafts import DecisionDraftConflict
                with self.state.lock, publication_lock(self.state.project):
                    previous = self.state.versions[0] if self.state.versions else None
                    model = model_loader.load(self.state.project, self.state.profile, previous=previous, verify=True)
                    if model.fatal:
                        return self.error(422, "Invalid project")
                    if previous is None or model.snapshot_id != previous.snapshot_id:
                        model = self.state.publish(model)
                    try:
                        result = decision_case_review.submit(model, body)
                    except (decision_case_review.CaseReviewConflict, DecisionDraftConflict) as exc:
                        return self.error(409, str(exc))
                return self.send(encode(result))
            if self.path == "/api/v1/decision-rule-review":
                import sael.review.decision_rule_review as decision_rule_review
                with self.state.lock, publication_lock(self.state.project):
                    previous = self.state.versions[0] if self.state.versions else None
                    model = model_loader.load(self.state.project, self.state.profile, previous=previous, verify=True)
                    if model.fatal:
                        return self.error(422, "Invalid project")
                    if previous is None or model.snapshot_id != previous.snapshot_id:
                        model = self.state.publish(model)
                    try:
                        result = decision_rule_review.submit(model, body)
                    except decision_rule_review.RuleReviewConflict as exc:
                        return self.error(409, str(exc))
                return self.send(encode(result))
            if self.path == "/api/v1/decision-record-draft":
                from sael.core import decision_record_drafts as drafts
                if set(body) != {"snapshotId", "tableId", "baseDigest", "revision", "table", "reason", "rebase"}:
                    return self.error(400, "Invalid decision record request")
                if not isinstance(body["tableId"], str) or not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,127}", body["tableId"]):
                    return self.error(400, "Invalid decision table ID")
                with self.state.lock, publication_lock(self.state.project):
                    previous = self.state.versions[0] if self.state.versions else None
                    model = model_loader.load(self.state.project, self.state.profile, previous=previous, verify=True)
                    if model.fatal:
                        return self.error(422, "Invalid project")
                    if previous is None or model.snapshot_id != previous.snapshot_id:
                        model = self.state.publish(model)
                    try:
                        result = drafts.save(model, body["tableId"], snapshot=body["snapshotId"],
                            base_digest=body["baseDigest"], revision=body["revision"], table=body["table"],
                            reason=body["reason"], rebase=body["rebase"])
                    except drafts.DecisionDraftConflict as exc:
                        return self.error(409, str(exc))
                    except KeyError:
                        return self.error(404, "Decision table unavailable")
                return self.send(encode(result))
            if self.path == "/api/v1/decision-draft":
                import sael.core.decision_drafts as decision_drafts
                required = {"snapshotId", "baseDigest", "revision", "table", "reason"}
                if set(body) not in (required, required | {"rebase"}):
                    return self.error(400, "Invalid decision draft request")
                with self.state.lock, publication_lock(self.state.project):
                    previous = self.state.versions[0] if self.state.versions else None
                    model = model_loader.load(self.state.project, self.state.profile, previous=previous, verify=True)
                    if model.fatal:
                        return self.error(422, "Invalid project")
                    if previous is None or model.snapshot_id != previous.snapshot_id:
                        model = self.state.publish(model)
                    try:
                        result = decision_drafts.save(model, expected_snapshot=body["snapshotId"],
                            expected_digest=body["baseDigest"], expected_revision=body["revision"],
                            table=body["table"], reason=body["reason"], rebase=body.get("rebase", False))
                    except decision_drafts.DecisionDraftConflict as exc:
                        return self.error(409, str(exc))
                return self.send(encode(result))
            if self.path == "/api/v1/gap-draft-bundle":
                import sael.analysis.gap_drafts as gap_drafts
                if set(body) != {"snapshotId", "profileId", "entries"}:
                    raise ValueError("Invalid review bundle")
                with self.state.lock:
                    previous = self.state.versions[0] if self.state.versions else None
                    model = model_loader.load(self.state.project, self.state.profile, previous=previous, verify=True)
                    if model.fatal or (body["snapshotId"], body["profileId"]) != (model.snapshot_id, model.profile):
                        return self.error(409, "Snapshot or profile changed")
                    try:
                        result = gap_drafts.export_bundle(model, body["entries"])
                    except gap_drafts.DraftConflict as exc:
                        return self.error(409, str(exc))
                return self.send(redacted_export(result, self.state.token))
            if self.path == "/api/v1/gap-draft-rechecks":
                import sael.analysis.gap_drafts as gap_drafts
                fields = {"caseId", "expectationId", "draftId", "expectedRevision", "expectedSnapshotId", "profileId",
                          "requestId", "reason"}
                if (set(body) != fields or any(not isinstance(body[k], str) for k in fields - {"expectedRevision"})
                        or type(body["expectedRevision"]) is not int or body["expectedRevision"] < 1
                        or any(not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,127}", body[k]) for k in ("caseId", "expectationId"))
                        or not re.fullmatch(r"GDR-[A-F0-9]{32}", body["draftId"])):
                    raise ValueError("Invalid recheck request")
                with self.state.lock, publication_lock(self.state.project):
                    previous = self.state.versions[0] if self.state.versions else None
                    model = model_loader.load(self.state.project, self.state.profile, previous=previous, verify=True)
                    if model.fatal:
                        return self.error(422, "Invalid project")
                    if previous is None or model.snapshot_id != previous.snapshot_id:
                        model = self.state.publish(model)
                    if (body["expectedSnapshotId"], body["profileId"]) != (model.snapshot_id, model.profile):
                        return self.error(409, "Snapshot or profile changed")
                    basis = gap_drafts.context(model, body["caseId"], body["expectationId"])
                    def verify_recheck_basis():
                        latest = model_loader.load(self.state.project, self.state.profile, previous=model, verify=True)
                        changed = latest.fatal or latest.snapshot_id != model.snapshot_id
                        if not changed:
                            try:
                                changed = gap_drafts.context(latest, body["caseId"], body["expectationId"])["previewDigest"] != basis["previewDigest"]
                            except (KeyError, ValueError):
                                changed = True
                        if changed:
                            if not latest.fatal:
                                self.state.publish(latest)
                            raise gap_drafts.DraftConflict("Snapshot or preview changed during recheck")
                    try:
                        result = gap_drafts.recheck(model, body["caseId"], body["expectationId"], body["draftId"],
                                                    body["expectedRevision"], body["requestId"], body["reason"],
                                                    verify_current=verify_recheck_basis)
                    except gap_drafts.DraftConflict as exc:
                        return self.error(409, str(exc))
                    except (KeyError, OSError, sqlite3.Error):
                        return self.error(409, "Recheck unavailable")
                return self.send(encode(result))
            if self.path == "/api/v1/gap-drafts":
                import sael.analysis.gap_drafts as gap_drafts
                with self.state.lock, publication_lock(self.state.project):
                    previous = self.state.versions[0] if self.state.versions else None
                    model = model_loader.load(self.state.project, self.state.profile, previous=previous, verify=True)
                    if model.fatal:
                        return self.error(422, "Invalid project")
                    if previous is None or model.snapshot_id != previous.snapshot_id:
                        model = self.state.publish(model)
                    def verify_draft_basis():
                        latest = model_loader.load(self.state.project, self.state.profile, previous=model, verify=True)
                        changed = latest.fatal or latest.snapshot_id != model.snapshot_id
                        if not changed:
                            try:
                                changed = gap_drafts.context(latest, body['caseId'], body['expectationId'])['previewDigest'] != body['previewDigest']
                            except (KeyError, ValueError):
                                changed = True
                        if changed:
                            if not latest.fatal:
                                self.state.publish(latest)
                            raise gap_drafts.DraftConflict("Snapshot or preview changed")
                    try:
                        result = gap_drafts.save(model, body, verify_current=verify_draft_basis)
                    except gap_drafts.DraftConflict as exc:
                        return self.error(409, str(exc))
                return self.send(encode(result))
            if self.path == "/api/v1/elaboration/jobs":
                if set(body) != {"snapshotId"} or not isinstance(body["snapshotId"], str):
                    raise ValueError("snapshotId is required")
                with self.state.lock:
                    model = next((m for m in self.state.versions if m.snapshot_id == body["snapshotId"]), None)
                    baseline = next((m for m in self.state.versions[1:]
                                     if getattr(m, "elaboration_result", None) is not None), None) \
                        if self.state.versions and model is self.state.versions[0] else None
                if model is None:
                    raise Changed("Reload the snapshot")
                try:
                    job = self.state.elaboration_jobs.start(model, baseline=baseline)
                except RuntimeError:
                    return self.error(503, "Elaboration is busy")
                return self.send(encode(dict(data=job)), 202)
            elaboration_cancel = re.fullmatch(r"/api/v1/elaboration/jobs/([A-Z][A-Z0-9_-]*)/cancel", self.path)
            if elaboration_cancel:
                if set(body) != {"snapshotId"} or not isinstance(body["snapshotId"], str):
                    raise ValueError("snapshotId is required")
                return self.send(encode(dict(data=self.state.elaboration_jobs.get(elaboration_cancel[1], body["snapshotId"], cancel=True))))
            if self.path == "/api/v1/tasks/rtl/plan-jobs":
                return self.send(encode(dict(data=self.state.start_rtl_plan(body))), 202)
            if self.path == "/api/v1/tasks/requirements/plan-jobs":
                return self.send(encode(dict(data=self.state.start_rtl_plan(body, kind="requirements"))), 202)
            if self.path == "/api/v1/tasks/patterns/plan-jobs":
                return self.send(encode(dict(data=self.state.start_rtl_plan(body, kind="patterns"))), 202)
            plan_cancel = re.fullmatch(r"/api/v1/tasks/(rtl|requirements|patterns)/plan-jobs/([A-Z][A-Z0-9_-]*)/cancel", self.path)
            if plan_cancel:
                if set(body) != {"snapshotId"} or not isinstance(body["snapshotId"], str):
                    raise ValueError("snapshotId is required")
                return self.send(encode(dict(data=self.state.rtl_plan_job(plan_cancel[2], body["snapshotId"], cancel=True, kind=plan_cancel[1]))))
            if self.path == "/api/v1/waveform/cancel":
                import sael.verification.waveform as waveform
                if set(body) != {"snapshotId", "artifactId"} or not all(isinstance(v, str) for v in body.values()):
                    return self.error(400, "Invalid waveform cancellation")
                model = next((m for m in self.state.versions if m.snapshot_id == body["snapshotId"]), None)
                source = model.sources.get(body["artifactId"]) if model else None
                if not source or source.path.suffix.lower() != ".vcd":
                    return self.error(404, "Registered VCD not found")
                waveform.jobs.cancel(source, source_index.cache_dir(model.root))
                return self.send(encode(dict(canceling=True)))
            if self.path == '/api/v1/diagram/selection-resolve':
                import sael.source.diagram as diagram
                if (not isinstance(body, dict) or set(body) != {'snapshotId', 'profileId', 'diagramId', 'targets'}
                        or not all(isinstance(body[k], str) for k in ('snapshotId', 'profileId', 'diagramId'))
                        or not isinstance(body['targets'], list) or not 1 <= len(body['targets']) <= 128
                        or not all(isinstance(t, dict) for t in body['targets'])):
                    return self.error(400, 'Invalid diagram selection')
                model = next((m for m in self.state.versions if m.snapshot_id == body['snapshotId']
                              and m.profile == body['profileId']), None)
                if not model:
                    return self.error(409, 'Diagram snapshot or profile unavailable; reload')
                artifact = body['diagramId']
                record = model.records.get(artifact, {})
                if record.get('artifactKind') != 'diagram' or not record.get('diagramView') or artifact not in model.sources:
                    return self.error(404, 'Registered diagram unavailable')
                return self.send(encode(diagram.resolve_targets(model, artifact, body['targets'])))
            if self.path == "/api/v1/waveform/timing-binding":
                import sael.analysis.timing_binding as timing_binding
                import sael.verification.waveform as waveform
                head = {"snapshotId", "artifactId", "binding"}
                if (set(body) not in (head | {"request"}, head | {"reverse"})
                        or not isinstance(body["snapshotId"], str) or not isinstance(body["artifactId"], str)
                        or not isinstance(body["binding"], dict)
                        or not isinstance(body.get("request", body.get("reverse")), dict)
                        or ("request" in body and (not isinstance(body["request"].get("signalIds", []), list)
                                                   or not all(isinstance(i, str) for i in body["request"].get("signalIds", []))))):
                    return self.error(400, "Invalid timing binding request")
                model = self.state.versions[0] if self.state.versions else None
                if model is None or model.snapshot_id != body['snapshotId']:
                    return self.send(encode(dict(state='ready', status='versionMismatch', reason='snapshot')))
                if body['binding'].get('profileId') != model.profile:
                    return self.send(encode(dict(state='ready', status='versionMismatch', reason='profile')))
                source = model.sources.get(body["artifactId"]) if model else None
                if not source or source.path.suffix.lower() != ".vcd":
                    return self.error(404, "Registered VCD not found")
                with self.open_source(source) as stream:
                    source.check(stream)
                status, path = waveform.jobs.start(source, source_index.cache_dir(model.root))
                if status != "ready":
                    return self.send(encode(dict(state=status)), 202 if status in ("running", "busy") else 200)
                try:
                    meta, wave_signals = timing_binding.load(path)
                    if "request" in body:
                        ids = body["request"].get("signalIds")
                        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
                            return self.error(400, "Invalid timing binding request")
                        result = timing_binding.resolve(body["binding"], body["request"], meta, wave_signals)
                        if result["status"] == "ok":
                            result["start"], result["end"] = str(result["start"]), str(result["end"])
                    else:
                        rev = body["reverse"]
                        tick = rev.get("tick")
                        base_fields = {"waveSignalId", "tick", "domainId"}
                        version_fields = {'timingId', 'revision', 'contentHash'}
                        if (set(rev) != base_fields | version_fields
                                or any(not isinstance(rev[k], str) or not rev[k] for k in version_fields)
                                or type(rev["waveSignalId"]) is not int
                                or not isinstance(tick, str) or not re.fullmatch(r"[0-9]{1,19}", tick)
                                or not isinstance(rev["domainId"], str)):
                            return self.error(400, "Invalid timing binding request")
                        result = timing_binding.reverse(body["binding"], meta, wave_signals,
                                                        rev["waveSignalId"], int(tick), rev["domainId"],
                                                        {k: rev[k] for k in version_fields})
                except (sqlite3.Error, AttributeError, TypeError):
                    return self.error(400, "Invalid timing binding request")
                return self.send(encode(dict(state="ready", **result)))
            if self.path == "/api/v1/review-export":
                import sael.review.review_export as review_export
                if (set(body) not in ({"snapshotId", "requirements", "kind"},
                                      {"snapshotId", "requirements", "kind", "runId"})
                        or not isinstance(body["snapshotId"], str)
                        or not isinstance(body["requirements"], list)
                        or not 1 <= len(body["requirements"]) <= 100
                        or any(not isinstance(r, str) for r in body["requirements"])
                        or body["kind"] not in ("json", "csv", "markdown", "html")
                        or ("runId" in body and not isinstance(body["runId"], str))):
                    return self.error(400, "Invalid review export")
                model = next((m for m in self.state.versions if m.snapshot_id == body["snapshotId"]), None)
                if not model:
                    return self.error(409, "Reload the snapshot")
                data = review_export.pack(model, body["requirements"], body.get("runId"))
                return self.send(redacted_export(dict(data=dict(text=review_export.render(data, body["kind"]),
                                                       snapshotId=model.snapshot_id)), self.state.token))
            if self.path == "/api/v1/profile-sources":
                from sael.source import profile_sources
                if (set(body) not in ({"snapshotId", "files"}, {"snapshotId", "files", "planDigest"})
                        or not isinstance(body["snapshotId"], str)
                        or not isinstance(body["files"], list) or not 1 <= len(body["files"]) <= 32
                        or any(not isinstance(p, str) or not 1 <= len(p) <= 512 for p in body["files"])
                        or ("planDigest" in body and not isinstance(body["planDigest"], str))):
                    return self.error(400, "Invalid profile sources")
                with self.state.lock:
                    model = self.state.versions[0] if self.state.versions else None
                    if not model or model.snapshot_id != body["snapshotId"]:
                        return self.error(409, "Reload the snapshot")
                    if "planDigest" in body:
                        model = model_loader.load(self.state.project, self.state.profile, previous=model, verify=True)
                        result = profile_sources.apply(model, body["files"], body["snapshotId"], body["planDigest"])
                        updated = self.state.publish(model_loader.load(self.state.project, self.state.profile, previous=model))
                    else:
                        result, _, _ = profile_sources.plan(model, body["files"])
                        updated = model
                return self.send(encode(dict(snapshotId=updated.snapshot_id, data=result)))
            if self.path == "/api/v1/rtl-import":
                from sael.source import rtl_import
                if (set(body) not in ({"snapshotId", "files"}, {"snapshotId", "files", "planDigest"})
                        or not isinstance(body["snapshotId"], str)
                        or not isinstance(body["files"], list) or not 1 <= len(body["files"]) <= 32
                        or any(not isinstance(p, str) or not 1 <= len(p) <= 512 for p in body["files"])
                        or ("planDigest" in body and not isinstance(body["planDigest"], str))):
                    return self.error(400, "Invalid RTL import")
                with self.state.lock:
                    model = self.state.versions[0] if self.state.versions else None
                    if not model or model.snapshot_id != body["snapshotId"]:
                        return self.error(409, "Reload the snapshot")
                    if "planDigest" in body:
                        model = model_loader.load(self.state.project, self.state.profile, previous=model, verify=True)
                        result = rtl_import.apply(model, body["files"], body["snapshotId"], body["planDigest"])
                        updated = self.state.publish(model_loader.load(self.state.project, self.state.profile, previous=model))
                    else:
                        result, _ = rtl_import.plan(model, body["files"])
                        updated = model
                return self.send(encode(dict(snapshotId=updated.snapshot_id, data=result)))
            if self.path == "/api/v1/spec-import":
                import sael.source.spec_import as spec_import
                if (set(body) not in ({"snapshotId", "files"}, {"snapshotId", "files", "planDigest"})
                        or not isinstance(body["snapshotId"], str)
                        or not isinstance(body["files"], list) or not 1 <= len(body["files"]) <= 32
                        or any(not isinstance(p, str) or not 1 <= len(p) <= 512 for p in body["files"])
                        or ("planDigest" in body and not isinstance(body["planDigest"], str))):
                    return self.error(400, "Invalid specification import")
                with self.state.lock:
                    model = self.state.versions[0] if self.state.versions else None
                    if not model or model.snapshot_id != body["snapshotId"]:
                        return self.error(409, "Reload the snapshot")
                    if "planDigest" in body:
                        model = model_loader.load(self.state.project, self.state.profile, previous=model, verify=True)
                        result = spec_import.apply(model, body["files"], body["snapshotId"], body["planDigest"])
                        updated = self.state.publish(model_loader.load(self.state.project, self.state.profile, previous=model))
                    else:
                        result, _ = spec_import.plan(model, body["files"], collect_records=False)
                        updated = model
                return self.send(encode(dict(snapshotId=updated.snapshot_id, data=result)))
            if self.path == "/api/v1/source-search/cancel":
                if (set(body) != {"searchId"} or not isinstance(body["searchId"], str)
                        or not re.fullmatch(r"[a-f0-9]{32}", body["searchId"])):
                    return self.error(400, "Invalid source search cancellation")
                self.state.source_searches.cancel(body["searchId"])
                return self.send(encode(dict(data=dict(canceled=True))))
            if self.path == "/api/v1/matrix/cancel":
                if (set(body) != {"snapshotId", "searchId"} or
                        not isinstance(body["snapshotId"], str) or
                        not isinstance(body["searchId"], str) or
                        not re.fullmatch(r"[a-f0-9]{32}", body["searchId"])):
                    return self.error(400, "Invalid search cancellation")
                model = next((m for m in self.state.versions if m.snapshot_id == body["snapshotId"]), None)
                if not model or not model.browse:
                    return self.error(409, "Reload the snapshot")
                model.browse.matrix_searches.cancel(body["searchId"])
                return self.send(encode(dict(data=dict(canceled=True))))
            if self.path == "/api/v1/source-pin":
                if set(body) != {"snapshotId", "artifactId", "hash"} or not all(
                        isinstance(value, str) for value in body.values()):
                    return self.error(400, "Snapshot, artifact and hash are required")
                model = next((m for m in self.state.versions if m.snapshot_id == body["snapshotId"]), None)
                src = model.sources.get(body["artifactId"]) if model else None
                if not src or src.hash != body["hash"]:
                    return self.error(409, "Snapshot changed")
                self.state.archive.pin(body["artifactId"], src)
                return self.send(encode(dict(data=dict(archived=True))))
            if self.path == "/api/v1/manual-requirements":
                with self.state.lock, publication_lock(self.state.project):
                    model = model_loader.load(self.state.project,self.state.profile,previous=self.state.versions[0] if self.state.versions else None,verify=True)
                    key = reviews.write_manual_requirement(model, body)
                    updated = self.state.publish(model_loader.load(self.state.project,self.state.profile,previous=model))
                return self.send(encode(dict(snapshotId=updated.snapshot_id,profileId=updated.profile,
                    data=dict(recordId=key,newSnapshotId=updated.snapshot_id),diagnostics=[],nextCursor=None)))
            if self.path == "/api/v1/index/cancel":
                if set(body) != {"jobId"} or not isinstance(body["jobId"], str):
                    raise ValueError("index cancellation requires jobId")
                result = self.state.cancel_index_job(body["jobId"])
                return self.send(encode(dict(data=result)), 202)
            job_action = re.fullmatch(r"/api/v1/tasks/(rtl|patterns)/jobs/([A-Z][A-Z0-9_-]*)/(cancel|resume)", self.path)
            if job_action:
                if set(body) != {"snapshotId"} or not isinstance(body["snapshotId"], str):
                    raise ValueError("job action requires snapshotId")
                actions = {("rtl", "cancel"): self.state.cancel_rtl_job, ("rtl", "resume"): self.state.resume_rtl_job,
                           ("patterns", "cancel"): self.state.cancel_pattern_job,
                           ("patterns", "resume"): self.state.resume_pattern_job}
                action = actions[job_action.group(1), job_action.group(3)]
                result = action(job_action.group(2), body["snapshotId"])
                status = 202 if job_action.group(3) == "resume" else 200
                return self.send(encode(dict(snapshotId=result["snapshotId"],
                    profileId=result["profileId"], data=result, diagnostics=[], nextCursor=None)), status)
            if self.path == "/api/v1/tasks/rtl/plan":
                result = self.state.plan_rtl_task(body)
                return self.send(encode(dict(snapshotId=result["snapshotId"],
                    profileId=result["profileId"], data=result,
                    diagnostics=[{"ruleId": "AI-ROUTE-" + result["status"].upper(),
                                  "severity": "warning", "blocking": result["status"] != "queued",
                                  "profileId": result["profileId"], "message": message}
                                 for message in result["diagnostics"]], nextCursor=None)))
            if self.path == "/api/v1/tasks/rtl/execute":
                result = self.state.execute_rtl_task(body)
                return self.send(encode(dict(snapshotId=result["snapshotId"],
                    profileId=result["profileId"], data=result, diagnostics=[], nextCursor=None)), 202)
            if self.path == "/api/v1/tasks/patterns/plan":
                result = self.state.plan_pattern_task(body)
                return self.send(encode(dict(snapshotId=result["snapshotId"],
                    profileId=result["profileId"], data=result,
                    diagnostics=[{"ruleId": "AI-ROUTE-" + result["status"].upper(),
                                  "severity": "warning", "blocking": result["status"] != "queued",
                                  "profileId": result["profileId"], "message": message}
                                 for message in result["diagnostics"]], nextCursor=None)))
            if self.path == "/api/v1/tasks/patterns/execute":
                result = self.state.execute_pattern_task(body)
                return self.send(encode(dict(snapshotId=result["snapshotId"],
                    profileId=result["profileId"], data=result, diagnostics=[], nextCursor=None)), 202)
            if self.path == "/api/v1/tasks/patterns/save":
                result = self.state.save_pattern_candidate(body)
                return self.send(encode(dict(snapshotId=result["snapshotId"],
                    profileId=result["profileId"], data=result, diagnostics=[], nextCursor=None)))
            if self.path == "/api/v1/tasks/checkpoints/plan":
                result = self.state.plan_checkpoint_links(body)
                return self.send(encode(dict(snapshotId=result["snapshotId"], profileId=result["profileId"], data=result,
                    diagnostics=[{"ruleId": "AI-ROUTE-" + result["status"].upper(), "severity": "warning",
                        "blocking": result["status"] != "queued", "profileId": result["profileId"], "message": message}
                        for message in result["diagnostics"]], nextCursor=None)))
            if self.path == "/api/v1/tasks/checkpoints/execute":
                result = self.state.execute_checkpoint_links(body)
                return self.send(encode(dict(snapshotId=result["snapshotId"], profileId=result["profileId"], data=result,
                    diagnostics=[], nextCursor=None)), 202)
            if self.path == "/api/v1/tasks/checkpoints/save":
                result = self.state.save_checkpoint_link_candidate(body)
                return self.send(encode(dict(snapshotId=result["snapshotId"], profileId=result["profileId"], data=result,
                    diagnostics=[], nextCursor=None)))
            if self.path == "/api/v1/tasks/impacts/plan":
                result = self.state.plan_change_impact(body)
                return self.send(encode(dict(snapshotId=result["snapshotId"], profileId=result["profileId"], data=result,
                    diagnostics=[{"ruleId": "AI-ROUTE-" + result["status"].upper(), "severity": "warning",
                        "blocking": result["status"] != "queued", "profileId": result["profileId"], "message": message}
                        for message in result["diagnostics"]], nextCursor=None)))
            if self.path == "/api/v1/tasks/impacts/execute":
                result = self.state.execute_change_impact(body)
                return self.send(encode(dict(snapshotId=result["snapshotId"], profileId=result["profileId"], data=result,
                    diagnostics=[], nextCursor=None)), 202)
            if self.path == "/api/v1/tasks/requirements/plan":
                result = self.state.plan_requirement_task(body)
                return self.send(encode(dict(snapshotId=result["snapshotId"], profileId=result["profileId"], data=result,
                    diagnostics=[{"ruleId": "AI-ROUTE-" + result["status"].upper(), "severity": "warning",
                        "blocking": result["status"] != "queued", "profileId": result["profileId"], "message": message}
                        for message in result["diagnostics"]], nextCursor=None)))
            if self.path == "/api/v1/tasks/requirements/execute":
                result = self.state.execute_requirement_task(body)
                return self.send(encode(dict(snapshotId=result["snapshotId"], profileId=result["profileId"],
                    data=result, diagnostics=[], nextCursor=None)), 202)
            if self.path == "/api/v1/tasks/requirements/save":
                result = self.state.save_requirement_candidate(body)
                return self.send(encode(dict(snapshotId=result["snapshotId"], profileId=result["profileId"],
                    data=result, diagnostics=[], nextCursor=None)))
            if self.path == "/api/v1/tasks/reviews/plan":
                result = self.state.plan_conflict_review(body)
                return self.send(encode(dict(snapshotId=result["snapshotId"], profileId=result["profileId"], data=result,
                    diagnostics=[{"ruleId": "AI-ROUTE-" + result["status"].upper(), "severity": "warning",
                        "blocking": result["status"] != "queued", "profileId": result["profileId"], "message": message}
                        for message in result["diagnostics"]], nextCursor=None)))
            if self.path == "/api/v1/tasks/reviews/execute":
                result = self.state.execute_conflict_review(body)
                return self.send(encode(dict(snapshotId=result["snapshotId"], profileId=result["profileId"],
                    data=result, diagnostics=[], nextCursor=None)), 202)
            with self.state.lock, publication_lock(self.state.project):
                model = model_loader.load(self.state.project,self.state.profile,previous=self.state.versions[0] if self.state.versions else None,verify=True)
                if model.fatal:
                    return self.error(422,"Invalid project")
                if body.get("expectedSnapshotId") != model.snapshot_id:
                    self.state.publish(model)
                    return self.error(409,"Conflict. Reload and verify the latest version.")
                if self.path == "/api/v1/review-group-preview":
                    result = reviews.preview_review_group(self.state.project, model, body)
                    return self.send(encode(dict(snapshotId=model.snapshot_id, profileId=model.profile,
                                                 data=result, diagnostics=[], nextCursor=None)))
                key = (reviews.write_proposal_batch(self.state.project,model,body)
                       if self.path == "/api/v1/proposal-batch"
                       else reviews.write(self.state.project,model,self.path,body))
                updated = self.state.publish(model_loader.load(self.state.project,self.state.profile,previous=model))
            self.send(encode(dict(snapshotId=updated.snapshot_id,profileId=updated.profile,
                                  data=(dict(recordIds=key,newSnapshotId=updated.snapshot_id) if isinstance(key,list)
                                        else dict(recordId=key,newSnapshotId=updated.snapshot_id)),
                                  diagnostics=[],nextCursor=None)))
        except PermissionError as exc:
            self.error(403,str(exc))
        except sqlite3.Error:
            self.error(503,"Task checkpoint storage is unavailable")
        except (Changed, reviews.Conflict, OSError):
            self.error(409,"Conflict. Reload and verify the latest version.")
        except RuntimeError as exc:
            self.error(429,str(exc))
        except (ValueError, TypeError, KeyError) as exc:
            self.error(422,str(exc))


def open_workbench_browser(url):
    """Best-effort browser launch; the printed URL remains available on failure."""
    import webbrowser
    try:
        if not webbrowser.open(url, new=2):
            print("Browser could not be opened. Open the printed URL manually.", file=sys.stderr, flush=True)
    except (OSError, webbrowser.Error):
        print("Browser could not be opened. Open the printed URL manually.", file=sys.stderr, flush=True)


class WorkbenchHTTPServer(ThreadingHTTPServer):
    """Keep a second local Workbench from sharing a Windows listener."""
    # A viewer opens several concurrent requests while changing selections.
    # The default TCP listen backlog of five can delay connections under bursts.
    request_queue_size = 128

    def server_bind(self):
        import socket
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


ADVISORY_NOTICE = ("Advisory only: no independent CI or protected approval path is connected, "
                   "so AEL does not enforce external editing and AI candidates are not a protected change.")


def load_ai_work_policy(environ=os.environ):
    path = environ.get('SAEL_AI_WORK_POLICY')
    if not path:
        return None
    return json.loads(Path(path).read_text(encoding='utf-8'))


def load_policy_approval_authority(environ=os.environ):
    """Load host-managed reviewer approvals from a separate administrator-controlled file."""
    from sael.ai.ai_policy_gate import PolicyApprovalAuthority
    path = environ.get('SAEL_AI_POLICY_APPROVALS')
    if not path:
        return PolicyApprovalAuthority()
    records = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(records, list) or any(not isinstance(r, dict) for r in records):
        raise ValueError('AI policy approvals must be a list of records')
    return PolicyApprovalAuthority(records)


def ai_work_policy_notices(ai_work_policy):
    notices = [ADVISORY_NOTICE]
    if ai_work_policy is None:
        notices.insert(0, "AI work policy is not configured: AI candidate dispatch is refused (no_policy).")
    return notices


def run(project=PROJECT,port=8765,profile=None,*,task_providers=(),task_adapters=None,
        external_send_enabled=False,provider_config=None,open_browser=False,project_roots=(),ai_work_policy=None,
        send_policy=None, policy_approval_authority=None):
    if ai_work_policy is None:
        ai_work_policy = load_ai_work_policy()
    for notice in ai_work_policy_notices(ai_work_policy):
        print(notice, file=sys.stderr, flush=True)
    if send_policy is None and os.environ.get('SAEL_SEND_POLICY'):
        from sael.integration import security_confidentiality
        send_policy = security_confidentiality.parse_policy(
            json.loads(Path(os.environ['SAEL_SEND_POLICY']).read_text(encoding='utf-8')))
    if provider_config is not None:
        import sael.ai.providers as providers
        configured_specs, configured_adapters = providers.load_provider_config(provider_config)
        task_providers = (*configured_specs, *task_providers)
        task_adapters = {**configured_adapters, **dict(task_adapters or {})}
    with WorkbenchHTTPServer(("127.0.0.1", port), Handler) as server:
        server.project, server.profile = Path(project).resolve(), profile
        server.task_providers = tuple(task_providers)
        server.task_adapters = dict(task_adapters or {})
        server.ai_work_policy = ai_work_policy
        server.policy_approval_authority = (policy_approval_authority if policy_approval_authority is not None
                                            else load_policy_approval_authority())
        server.send_policy = send_policy
        server.external_send_enabled = external_send_enabled is True
        server.state = State(server)
        from sael.project.project_sessions import ProjectSessions
        def create_project_server(root, sessions, selected_profile):
            child = WorkbenchHTTPServer(("127.0.0.1", 0), Handler)
            try:
                child.project, child.profile = root, selected_profile
                child.task_providers, child.task_adapters = (), {}
                child.external_send_enabled = False
                child.project_sessions = sessions
                child.state = State(child)
                return child
            except BaseException:
                child.server_close()
                raise
        sessions = ProjectSessions(server.project, project_roots, create_project_server,
                                   source_index.cache_dir(server.project) / "project-recents.json")
        sessions.register_initial(server)
        server.project_sessions = sessions
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"{url}  {server.project}  profile={profile or 'default'}  index={server.state.index_state}", flush=True)
        server.state.poll()
        if open_browser:
            threading.Thread(target=open_workbench_browser, args=(url,), daemon=True).start()
        try:
            server.serve_forever()
        finally:
            sessions.close(server)
