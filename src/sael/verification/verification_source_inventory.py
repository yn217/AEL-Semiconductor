"""Registered verification links and source locations, without semantic verdicts."""

import model_loader
import reviews


def build_index(model):
    index = {}
    for trace in model.by_kind.get("Trace", ()):
        if trace.get("relation") not in {"observed_by", "verified_by", "realized_by"}:
            continue
        if model.profile not in trace.get("scope", ()):
            continue
        source = trace.get("from", {})
        pattern = model.records.get(source.get("id"), {})
        if pattern.get("kind") == "VerificationPattern":
            index.setdefault(pattern["id"], []).append(trace["id"])
    return {k: sorted(v) for k, v in index.items()}


def page(model, index, pattern_id, offset=0):
    pattern = model.records.get(pattern_id, {})
    if pattern.get("kind") != "VerificationPattern" or model.profile not in model_loader.profiles(pattern):
        raise ValueError("Active verification pattern required")
    if type(offset) is not int or not 0 <= offset <= 10**9:
        raise ValueError("Invalid offset")
    ids = index.get(pattern_id, ())
    items = []
    for tid in ids[offset:offset+50]:
        trace = model.records[tid]
        artifact = model.records.get(trace.get("to", {}).get("id"), {})
        anchors = []
        for ref in trace.get("anchors", ()):
            aid = ref["anchorId"]
            anchor = model.records.get(aid, {})
            if aid in model.resolved and anchor.get("artifact") == artifact.get("id"):
                anchors.append(dict(id=aid, span=model.anchor_spans[aid]))
        eligible = bool(anchors) and reviews._eligible(model, trace)
        items.append(dict(traceId=tid, checkpointId=trace["from"].get("fieldId"),
                          relation=trace["relation"], artifactId=artifact.get("id"),
                          path=artifact.get("path"), artifactKind=artifact.get("artifactKind"),
                          anchors=anchors, resolved=bool(eligible),
                          reviewState=reviews.describe(model, trace, include_digest=False)["reviewState"] if eligible else "unresolved"))
    return dict(patternId=pattern_id, profileId=model.profile, total=len(ids), start=offset,
                next=offset+50 if offset+50 < len(ids) else None, items=items)
