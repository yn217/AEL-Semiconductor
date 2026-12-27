"""Compare a requirement statement with its resolved source anchors."""
import re

from source_index import Changed


def normalized(text):
    return re.sub(r"\s+", " ", text).strip()


def compare(model, requirement_id):
    requirement = model.records.get(requirement_id, {})
    if requirement.get("kind") != "Requirement":
        raise ValueError("Unknown requirement")
    statement = requirement["statement"]
    refs = requirement.get("sourceAnchors", [])
    if not refs or len(refs) > 8 or len(statement) > 16384:
        return dict(status="unknown", reason="Source comparison exceeds its scope", sources=[])
    sources = []
    for anchor_id in refs:
        anchor = model.records.get(anchor_id, {})
        span = model.anchor_spans.get(anchor_id)
        artifact = anchor.get("artifact")
        source = model.sources.get(artifact)
        item = dict(anchorId=anchor_id, artifactId=artifact)
        if anchor.get("kind") != "Anchor" or anchor_id not in model.resolved or not span or source is None:
            item["status"] = "unresolved"
        else:
            item["span"] = span
            try:
                item["text"] = source.range_text(span["startLine"], span["startColumn"],
                    span["endLine"], span["endColumn"], 16384)
                item["status"] = "available"
            except (ValueError, OSError, Changed):
                item["status"] = "unavailable"
        sources.append(item)
    if any(s["status"] != "available" for s in sources):
        status = "unknown"
    else:
        quote = normalized(" ".join(s["text"] for s in sources))
        text = normalized(statement)
        status = "empty" if not text or not quote else "contained" if text in quote else "different"
    return dict(requirementId=requirement_id, snapshotId=model.snapshot_id, status=status,
                statement=statement, sources=sources, comparison="whitespace_normalized_substring")
