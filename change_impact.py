"""Deterministic snapshot comparison and conservative, local review impact."""
from collections import defaultdict, deque

KINDS = {"Artifact", "Anchor", "Requirement", "Trace", "VerificationPattern",
         "VerificationObligation", "EvidenceRun"}


def compare(baseline, current):
    if baseline.root != current.root or baseline.profile != current.profile:
        raise ValueError("Snapshots must belong to the same project and profile")
    if baseline.snapshot_id == current.snapshot_id:
        raise ValueError("Choose distinct snapshots")
    def active(record):
        applicability = record.get("applicability")
        profiles = (record.get("profiles") or record.get("scope")
                    or (applicability.get("profiles") if isinstance(applicability, dict) else None))
        return ((not profiles or current.profile in profiles)
                and (not record.get("profileId") or record["profileId"] == current.profile))

    before = {k: r for k, r in baseline.records.items() if active(r)}
    after = {k: r for k, r in current.records.items() if active(r)}
    records = dict(before)
    records.update(after)
    changed = {}
    for key, record in records.items():
        if record.get("kind") not in KINDS or not active(record):
            continue
        a = baseline.record_digests.get(key) if key in before else None
        b = current.record_digests.get(key) if key in after else None
        old = baseline.sources.get(key) if key in before else None
        new = current.sources.get(key) if key in after else None
        ah, bh = getattr(old, "hash", None), getattr(new, "hash", None)
        if a != b or ah != bh:
            changed[key] = ("added" if key not in before else "removed" if key not in after
                            else "source_changed" if ah != bh else "record_changed")

    # Both graphs matter: a removed link must still identify its former owners.
    adjacency = defaultdict(set)
    def edge(a, b, reason):
        if a in records and b in records and a != b:
            adjacency[a].add((b, reason))

    for model in (baseline, current):
        for key, record in model.records.items():
            if not active(record):
                continue
            kind = record.get("kind")
            if kind == "Anchor":
                edge(record.get("artifact"), key, "source_anchor")
            elif kind == "Requirement":
                for anchor in record.get("sourceAnchors", ()):
                    edge(anchor, key, "requirement_source")
                if record.get("parent"):
                    edge(record["parent"], key, "child_requirement")
            elif kind == "Trace":
                src, dst = record.get("from", {}).get("id"), record.get("to", {}).get("id")
                for ref in record.get("anchors", ()):
                    edge(ref["anchorId"], key, "trace_anchor")
                edge(src, key, "outgoing_trace")
                edge(key, src, "trace_owner")
                edge(key, dst, "trace_target")
            elif kind == "VerificationPattern":
                for req in record.get("requirements", ()):
                    edge(req, key, "verification_pattern")
                for field in ("stimulus", "expected"):
                    for item in record.get(field, ()):
                        for obligation in item.get("obligationRefs", ()):
                            edge(obligation, key, "obligation_pattern")
            elif kind == "VerificationObligation":
                edge(record.get("requirementId"), key, "verification_obligation")
            elif kind == "EvidenceRun":
                for result in record.get("results", ()):
                    edge(result.get("patternId"), key, "execution_evidence")
                for artifact in record.get("artifacts", ()):
                    edge(artifact, key, "evidence_artifact")

    # Multi-source breadth-first traversal records the shortest explainable
    # path. An indirectly reached artifact is terminal so a single changed
    # requirement cannot fan out through every anchor in a shared RTL file.
    paths = {key: (key, None, None) for key in sorted(changed)}
    queue = deque(paths)
    while queue:
        key = queue.popleft()
        if records[key].get("kind") == "Artifact" and key not in changed:
            continue
        for target, reason in sorted(adjacency.get(key, ())):
            if target not in paths:
                paths[target] = (paths[key][0], key, reason)
                queue.append(target)
    rows = []
    for key in sorted(paths, key=lambda k: (k not in changed, records[k].get("kind", ""), k)):
        root, via, reason = paths[key]
        record = records[key]
        old_source, new_source = baseline.sources.get(key), current.sources.get(key)
        source_change = changed.get(key) == "source_changed"
        rows.append(dict(id=key, kind=record.get("kind"), change=changed.get(key, "review_candidate"),
                         root=root, via=via, reason=reason,
                         present=key in after,
                         beforeDigest=(getattr(old_source, "hash", None) if source_change else
                                       baseline.record_digests.get(key)) if key in changed and key in before else None,
                         afterDigest=(getattr(new_source, "hash", None) if source_change else
                                      current.record_digests.get(key)) if key in changed and key in after else None,
                         resolved=(key in current.resolved) if record.get("kind") == "Anchor" else None))
    return rows


def page(baseline, current, start=0, size=100):
    if type(start) is not int or type(size) is not int or not 0 <= start <= 10**9 or not 1 <= size <= 100:
        raise ValueError("Invalid impact page")
    rows = compare(baseline, current)
    return dict(baselineSnapshotId=baseline.snapshot_id, snapshotId=current.snapshot_id,
                profileId=current.profile, total=len(rows), start=start, items=rows[start:start+size])
