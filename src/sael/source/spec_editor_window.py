"""Bounded specification editor windows over the published source index.

Offsets in source maps are absolute UTF-8 byte offsets. Window text preserves
original line endings. No source writes or anchor relocation occur here.
"""
from bisect import bisect_left
import hashlib

from sael.source.spec_editor_payload import _editor_index, related_requirements

WINDOW_LINES = 128
WINDOW_BYTES = 1024 * 1024
MAX_ANCHORS = 32


def _source(model, artifact_id):
    artifact = model.records.get(artifact_id)
    source = model.sources.get(artifact_id)
    if (not artifact or artifact.get("kind") != "Artifact" or artifact.get("artifactKind") != "spec"
            or not source or artifact_id in model.stale):
        raise ValueError("current registered specification required")
    source.check_cached_path()
    return source


def _index(model, artifact_id):
    anchors, references = _editor_index(model)
    indexes = getattr(model, "_spec_window_indexes", None)
    if indexes is None:
        with _lock:
            indexes = getattr(model, "_spec_window_indexes", None)
            if indexes is None:
                indexes = model._spec_window_indexes = {}
    with _lock:
        if artifact_id not in indexes:
            rows = sorted(((span["startLine"], aid, span) for aid, span in anchors.get(artifact_id, ())
                           if span and "startLine" in span), key=lambda row: (row[0], row[1]))
            # Overlaps must remain read-only even when the anchors fall on different pages.
            ordered = sorted((span["startLine"], span["startColumn"], aid,
                              (span["endLine"], span["endColumn"])) for _, aid, span in rows)
            overlaps, group, end = set(), [], (0, 0)
            for line, column, aid, stop in ordered:
                if (line, column) >= end:
                    if len(group) > 1:
                        overlaps.update(group)
                    group, end = [], (0, 0)
                group.append(aid)
                end = max(end, stop)
            if len(group) > 1:
                overlaps.update(group)
            indexes[artifact_id] = ([row[0] for row in rows], rows, overlaps)
        return indexes[artifact_id], references


from threading import Lock
_lock = Lock()


def _element(model, source, stream, aid, span, references, overlaps, include_related=True):
    start = source._byte_offset(stream, span["startLine"], span["startColumn"])
    end = source._byte_offset(stream, span["endLine"], span["endColumn"])
    if not 0 < end - start <= WINDOW_BYTES:
        raise ValueError("anchor exceeds editor window")
    stream.seek(start)
    raw = stream.read(end - start)
    if len(raw) != end - start:
        raise ValueError("incomplete source")
    refs = references.get(aid, ())
    impact = dict(requirements=sorted(rid for rid, kind in refs if kind == "Requirement"),
                  anchors=[aid], patterns=sorted(rid for rid, kind in refs if kind == "VerificationPattern"))
    return dict(id=aid, kind="anchor", text=raw.decode("utf-8"),
                relatedRequirements=related_requirements(model, refs) if include_related else [],
                affectedEntityRefs=sorted(rid for rid, _ in refs), impact=impact,
                sourceMap=dict(resolved=aid not in overlaps, anchorRef=aid, byteSpan=dict(start=start, end=end),
                               digest=hashlib.sha256(raw).hexdigest()))


def read_window(model, artifact_id, *, first=1, anchor_ids=None, anchor_offset=0, focus=None):
    source = _source(model, artifact_id)
    (lines, rows, overlaps), references = _index(model, artifact_id)
    identity = dict(snapshotId=model.snapshot_id, profileId=model.profile,
                    artifactId=artifact_id, baseDigest=source.hash)
    if anchor_ids is not None and (not 1 <= len(anchor_ids) <= MAX_ANCHORS or
                                   len(set(anchor_ids)) != len(anchor_ids)):
        raise ValueError("invalid anchor batch")
    with source.path.open("rb") as stream:
        source.check(stream)
        focus_end = None
        if focus is not None:
            record, span = model.records.get(focus), model.anchor_spans.get(focus)
            if (not record or record.get("kind") != "Anchor" or record.get("artifact") != artifact_id
                    or focus not in model.resolved or not span):
                raise ValueError("unknown anchor")
            first = span["startLine"]
            focus_end = span["endLine"] + (span["endColumn"] != 1)
        if anchor_ids is not None:
            elements = []
            for aid in anchor_ids:
                record, span = model.records.get(aid), model.anchor_spans.get(aid)
                if (not record or record.get("kind") != "Anchor" or record.get("artifact") != artifact_id
                        or aid not in model.resolved or not span):
                    raise ValueError("unknown anchor")
                elements.append(_element(model, source, stream, aid, span, references, overlaps, False))
            # Validation needs source maps only, never the source text.
            for element in elements:
                element.pop("text", None)
            source.check(stream)
            return dict(identity, elements=elements)
        if type(first) is not int or not 1 <= first <= source.lines:
            raise ValueError("invalid first line")
        stop = min(source.lines + 1, first + WINDOW_LINES)
        start = source._byte_offset(stream, first, 1)
        def offset(line):
            return source.stamp[2] if line > source.lines else source._byte_offset(stream, line, 1)
        end = offset(stop)
        while end - start > WINDOW_BYTES and stop > first + 1:
            stop = first + max(1, (stop - first) // 2)
            end = offset(stop)
        if focus_end is not None and focus_end > stop:
            stop = focus_end
            end = offset(stop)
        if end - start > WINDOW_BYTES:
            raise ValueError("source line exceeds editor window")
        stream.seek(start)
        raw = stream.read(end - start)
        if len(raw) != end - start:
            raise ValueError("incomplete source")
        if type(anchor_offset) is not int or anchor_offset < 0:
            raise ValueError("invalid anchor offset")
        elements, deferred = [], []
        left, right = bisect_left(lines, first), bisect_left(lines, stop)
        if focus is not None:
            anchor_offset = next(i - left for i in range(left, right) if rows[i][1] == focus)
        if anchor_offset > right - left:
            raise ValueError("invalid anchor offset")
        cursor, text_bytes = anchor_offset, 0
        for index in range(left + anchor_offset, right):
            _, aid, span = rows[index]
            if len(elements) + len(deferred) >= 256 or text_bytes >= WINDOW_BYTES:
                break
            cursor += 1
            if span.get("endLine", stop + 1) > stop or (
                    span.get("endLine") == stop and span.get("endColumn") != 1):
                deferred.append(dict(id=aid, startLine=span["startLine"], endLine=span["endLine"]))
                continue
            try:
                element = _element(model, source, stream, aid, span, references, overlaps)
                bounds = element["sourceMap"]["byteSpan"]
                if start <= bounds["start"] < bounds["end"] <= end:
                    elements.append(element)
                    text_bytes += bounds["end"] - bounds["start"]
            except ValueError:
                continue
        source.check(stream)
    return dict(identity, sourceText=raw.decode("utf-8"), elements=elements,
                window=dict(firstLine=first, nextLine=stop if stop <= source.lines else None,
                            previousLine=max(1, first - WINDOW_LINES) if first > 1 else None,
                            byteOffset=start, totalLines=source.lines,
                            deferredAnchors=deferred,
                            nextAnchorOffset=cursor if cursor < right - left else None))
