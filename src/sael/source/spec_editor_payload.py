"""Bounded, snapshot-pinned source maps for the specification editor.

Only resolved anchors from the indexed snapshot can authorize byte ranges. Large sources remain
available through the regular source viewer until a windowed editor contract is available.
"""
import hashlib

MAX_BYTES = 1024 * 1024


def read_payload(model, artifact_id):
    artifact = model.records.get(artifact_id)
    source = model.sources.get(artifact_id)
    if not artifact or artifact.get("kind") != "Artifact" or artifact.get("artifactKind") != "spec" or not source:
        raise ValueError("registered specification source required")
    if artifact_id in model.stale:
        raise ValueError("source is stale")
    if source.stamp[2] > MAX_BYTES:
        raise ValueError("source exceeds the bounded editor size")
    with source.path.open("rb") as stream:
        source.check(stream)
        raw = stream.read(MAX_BYTES + 1)
        source.check(stream)
    if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != source.hash:
        raise ValueError("source digest changed")
    text = raw.decode("utf-8")
    lines = text.split("\n")
    line_lengths = [len(line.removesuffix("\r")) for line in lines]
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line.encode("utf-8")) + 1)

    # Encode each portion of a long line once, even when many anchors share that line.
    positions = {}
    for aid, span in model.anchor_spans.items():
        if aid not in model.resolved or model.records.get(aid, {}).get("artifact") != artifact_id:
            continue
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
    for record in model.records.values():
        if record.get("kind") in ("Requirement", "VerificationPattern", "VerificationObligation"):
            for aid in record.get("sourceAnchors", []):
                refs.setdefault(aid, []).append(record["id"])
                if model.records.get(aid, {}).get("artifact") == artifact_id:
                    local = anchor_impact.setdefault(aid, dict(requirements=set(), anchors={aid}, patterns=set()))
                    impact["anchors"].add(aid)
                    if record["kind"] == "Requirement":
                        impact["requirements"].add(record["id"])
                        local["requirements"].add(record["id"])
                    elif record["kind"] == "VerificationPattern":
                        impact["patterns"].add(record["id"])
                        local["patterns"].add(record["id"])
    elements = []
    for aid, anchor in model.records.items():
        if anchor.get("kind") != "Anchor" or anchor.get("artifact") != artifact_id:
            continue
        span = model.anchor_spans.get(aid)
        if aid not in model.resolved or not span:
            continue
        try:
            start = offset(span["startLine"], span["startColumn"])
            end = offset(span["endLine"], span["endColumn"])
            if start >= end:
                continue
        except (KeyError, TypeError, ValueError):
            continue
        part = raw[start:end]
        elements.append(dict(id=aid, kind="anchor", text=part.decode("utf-8"),
                             affectedEntityRefs=sorted(refs.get(aid, [])),
                             impact={key: sorted(value) for key, value in
                                     anchor_impact.get(aid, dict(requirements=set(), anchors={aid}, patterns=set())).items()},
                             sourceMap=dict(resolved=True, anchorRef=aid, byteSpan=dict(start=start, end=end),
                                            digest=hashlib.sha256(part).hexdigest())))
    elements.sort(key=lambda e: (e["sourceMap"]["byteSpan"]["start"], e["id"]))
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, artifactId=artifact_id,
                baseDigest=source.hash, sourceText=text, elements=elements,
                impact={key: sorted(value) for key, value in impact.items()})
