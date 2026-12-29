"""Bounded, snapshot-pinned source maps for the specification editor.

Only resolved anchors from the indexed snapshot can authorize byte ranges.
Large sources use the separate bounded spec_editor_window reader.
"""
import hashlib
import threading

MAX_BYTES = 1024 * 1024
_INDEX_LOCK = threading.Lock()
REQUIREMENT_FIELDS = ("id", "title", "statement", "applicability", "condition", "effect", "exceptions",
                      "timing", "sourceAnchors", "priority")


def related_requirements(model, refs):
    """Project only requirements applicable to this snapshot's profile."""
    result = []
    for rid, kind in sorted(refs):
        record = model.records.get(rid, {})
        if (kind == "Requirement" and record.get("kind") == "Requirement"
                and model.profile in record.get("applicability", {}).get("profiles", [])):
            result.append({key: record[key] for key in REQUIREMENT_FIELDS if key in record})
    return result


def _editor_index(model):
    """Build once per published model; source text is still checked on every read."""
    index = getattr(model, "_spec_editor_index", None)
    if index is not None:
        return index
    with _INDEX_LOCK:
        index = getattr(model, "_spec_editor_index", None)
        if index is None:
            anchors, references = {}, {}
            for aid, record in model.records.items():
                kind = record.get("kind")
                if kind == "Anchor" and aid in model.resolved and aid in model.anchor_spans:
                    anchors.setdefault(record.get("artifact"), []).append((aid, model.anchor_spans[aid]))
                if kind in ("Requirement", "VerificationPattern", "VerificationObligation"):
                    for ref in record.get("sourceAnchors", []):
                        references.setdefault(ref, []).append((record["id"], kind))
            index = anchors, references
            model._spec_editor_index = index
    return index


def _editor_source(model, artifact_id):
    artifact = model.records.get(artifact_id)
    source = model.sources.get(artifact_id)
    if not artifact or artifact.get("kind") != "Artifact" or artifact.get("artifactKind") != "spec" or not source:
        raise ValueError("registered specification source required")
    if artifact_id in model.stale:
        raise ValueError("source is stale")
    if source.stamp[2] > MAX_BYTES:
        raise ValueError("source exceeds the bounded editor size")
    return source


def read_identity(model, artifact_id):
    """Verify the source without rebuilding or transferring the editor source map."""
    source = _editor_source(model, artifact_id)
    digest = hashlib.sha256()
    size = 0
    with source.path.open("rb") as stream:
        source.check(stream)
        for chunk in iter(lambda: stream.read(64 * 1024), b""):
            size += len(chunk)
            if size > MAX_BYTES:
                raise ValueError("source exceeds the bounded editor size")
            digest.update(chunk)
        source.check(stream)
    if digest.hexdigest() != source.hash:
        raise ValueError("source digest changed")
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, artifactId=artifact_id,
                baseDigest=source.hash)


def read_payload(model, artifact_id):
    source = _editor_source(model, artifact_id)
    with source.path.open("rb") as stream:
        source.check(stream)
        raw = stream.read(MAX_BYTES + 1)
        source.check(stream)
    if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != source.hash:
        raise ValueError("source digest changed")
    text = raw.decode("utf-8")
    anchors, references = _editor_index(model)
    artifact_anchors = anchors.get(artifact_id, ())
    lines = text.split("\n")
    line_lengths = [len(line.removesuffix("\r")) for line in lines]
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line.encode("utf-8")) + 1)

    # Encode each portion of a long line once, even when many anchors share that line.
    positions = {}
    for aid, span in artifact_anchors:
        for side in ("start", "end"):
            line, column = span.get(side + "Line"), span.get(side + "Column")
            if type(line) is int and type(column) is int and 1 <= line <= len(lines) and 1 <= column <= line_lengths[line - 1] + 1:
                positions.setdefault(line, set()).add(column)
    offsets = {}
    for line, columns in positions.items():
        previous, byte = 0, starts[line - 1]
        for column in sorted(columns):
            end = column - 1
            byte += len(lines[line - 1][previous:end].encode("utf-8"))
            offsets[line, column] = byte
            previous = end

    def offset(line, column):
        try:
            return offsets[line, column]
        except KeyError as exc:
            raise ValueError("invalid anchor position") from exc

    refs, anchor_impact = {}, {}
    impact = dict(requirements=set(), anchors=set(), patterns=set())
    for aid, _ in artifact_anchors:
        for rid, kind in references.get(aid, ()):
            refs.setdefault(aid, []).append(rid)
            local = anchor_impact.setdefault(aid, dict(requirements=set(), anchors={aid}, patterns=set()))
            impact["anchors"].add(aid)
            if kind == "Requirement":
                impact["requirements"].add(rid)
                local["requirements"].add(rid)
            elif kind == "VerificationPattern":
                impact["patterns"].add(rid)
                local["patterns"].add(rid)
    elements = []
    for aid, span in artifact_anchors:
        if not span:
            continue
        try:
            start = offset(span["startLine"], span["startColumn"])
            end = offset(span["endLine"], span["endColumn"])
            if start >= end:
                continue
        except (KeyError, TypeError, ValueError):
            continue
        part = raw[start:end]
        requirements = related_requirements(model, ((rid, "Requirement") for rid in refs.get(aid, [])))
        elements.append(dict(id=aid, kind="anchor", text=part.decode("utf-8"), relatedRequirements=requirements,
                             affectedEntityRefs=sorted(refs.get(aid, [])),
                             impact={key: sorted(value) for key, value in
                                     anchor_impact.get(aid, dict(requirements=set(), anchors={aid}, patterns=set())).items()},
                             sourceMap=dict(resolved=True, anchorRef=aid, byteSpan=dict(start=start, end=end),
                                            digest=hashlib.sha256(part).hexdigest())))
    elements.sort(key=lambda e: (e["sourceMap"]["byteSpan"]["start"], e["id"]))
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, artifactId=artifact_id,
                baseDigest=source.hash, sourceText=text, elements=elements,
                impact={key: sorted(value) for key, value in impact.items()})
