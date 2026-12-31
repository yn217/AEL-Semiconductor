"""PRD-003: many-to-many link reconciliation across spec, RTL, pattern, SVA/checker, coverage and run results.

Every edge is derived from loaded records. Forward (requirement -> target) and reverse
(target -> requirement) indexes are built independently and compared; nothing is counted
from constants. A category with no records is reported as 0, never inferred from RTL.
"""
from collections import defaultdict

import evidence

CATEGORIES = ("spec", "rtl", "pattern", "sva", "checker", "coverage", "result")
_ART_CATEGORY = {"spec": "spec", "rtl": "rtl", "sva": "sva", "checker": "checker", "test": "checker", "coverage": "coverage"}


def _is_req(records, rid):
    return records.get(rid, {}).get("kind") == "Requirement"


def _active_traces(model):
    """Only current, structurally valid, non-rejected traces contribute links."""
    return [r for r in model.records.values() if r.get("kind") == "Trace"
            and r["id"] in model.valid_traces
            and model.reviews.get(r["id"], {}).get("decision") != "rejected"]


def _edges(model):
    """Return (edges, problems, unlinked); edge = (requirement, category, target, via, anchors, (targetRevision, targetDigest))."""
    records = model.records
    edges, problems, unlinked = [], [], []

    def artifact_edge(req, art_id, via, anchors, category=None):
        art = records.get(art_id)
        if not art or art.get("kind") != "Artifact":
            problems.append(dict(code="TARGET-MISSING", requirement=req, target=art_id, via=via))
            return
        cat = category or _ART_CATEGORY.get(art.get("artifactKind"))
        if cat is None:
            problems.append(dict(code="KIND-UNMAPPED", requirement=req, target=art_id, via=via))
            return
        for anchor in anchors:
            if anchor not in model.resolved:
                problems.append(dict(code="ANCHOR-UNRESOLVED", requirement=req, target=anchor, via=via))
        edges.append((req, cat, art_id, via, tuple(sorted(anchors)),
                      (art.get("revision"), art.get("contentHash"))))

    traces = _active_traces(model)
    by_pattern = defaultdict(list)
    for t in traces:
        if t["from"]["id"] in records and records[t["from"]["id"]].get("kind") == "VerificationPattern":
            by_pattern[t["from"]["id"]].append(t)
    patterns = defaultdict(set)
    verifiers = defaultdict(set)
    for r in records.values():
        if r.get("kind") != "Requirement":
            continue
        for anchor in r.get("sourceAnchors", []):
            a = records.get(anchor)
            if a:
                artifact_edge(r["id"], a["artifact"], "sourceAnchors", [anchor])
            else:
                problems.append(dict(code="ANCHOR-UNRESOLVED", requirement=r["id"], target=anchor, via="sourceAnchors"))
    for t in traces:
        src, dst = t["from"]["id"], t["to"]["id"]
        anchors = [a["anchorId"] for a in t.get("anchors", [])]
        if t["relation"] == "implemented_by" and _is_req(records, src):
            artifact_edge(src, dst, t["id"], anchors)
        elif t["relation"] == "verified_by" and _is_req(records, src) and records.get(dst, {}).get("kind") == "VerificationPattern":
            patterns[src].add(dst)
            verifiers[dst].add(src)
            edges.append((src, "pattern", dst, t["id"], (), (records[dst].get("revision"), None)))
        elif t["relation"] == "verified_by" and _is_req(records, src) and records.get(dst, {}).get("kind") == "Artifact":
            verifiers[dst].add(src)
            artifact_edge(src, dst, t["id"], anchors)
    for req, pids in patterns.items():
        for pid in sorted(pids):
            for t in by_pattern.get(pid, []):
                if t["relation"] in ("observed_by", "realized_by"):
                    artifact_edge(req, t["to"]["id"], t["id"], [a["anchorId"] for a in t.get("anchors", [])])
    for t in traces:
        run = records.get(t["to"]["id"], {})
        if t["relation"] == "evidenced_by" and run.get("kind") == "EvidenceRun":
            for req in sorted(verifiers.get(t["from"]["id"], ())):
                edges.append((req, "result", run["id"], t["id"], (), (run.get("revision"), None)))
    for run in records.values():
        if run.get("kind") != "EvidenceRun":
            continue
        for res in run.get("results", []):
            reqs = sorted(verifiers.get(res["patternId"], ()))
            if not reqs:
                unlinked.append(dict(run=run["id"], patternId=res["patternId"], checkpointId=res["checkpointId"]))
            for req in reqs:
                edges.append((req, "result", run["id"], res["patternId"] + "/" + res["checkpointId"], (),
                              (run.get("revision"), None)))
        for cov in run.get("coverageMeasurements", []):
            art = records.get(cov["artifactId"])
            if not _is_req(records, cov["requirementId"]):
                problems.append(dict(code="TARGET-MISSING", requirement=cov["requirementId"], target=cov["requirementId"], via=run["id"]))
            if not art or art.get("kind") != "Artifact" or art.get("artifactKind") != "coverage":
                problems.append(dict(code="TARGET-MISSING", requirement=cov["requirementId"], target=cov["artifactId"], via=run["id"]))
            elif art.get("contentHash") != cov.get("contentHash"):
                problems.append(dict(code="VERSION-MISMATCH", requirement=cov["requirementId"], target=cov["artifactId"], via=run["id"]))
            edges.append((cov["requirementId"], "coverage", cov["artifactId"], run["id"], (),
                          (art.get("revision"), art.get("contentHash")) if art else (None, None)))
    return edges, problems, unlinked


def _reverse_from_targets(model):
    """Target-first walk over raw records, sharing no code path with _edges: {(requirement, category, target)}."""
    records = model.records
    traces = _active_traces(model)

    def reqs_verifying(target):
        return {t["from"]["id"] for t in traces
                if t["relation"] == "verified_by" and t["to"]["id"] == target and _is_req(records, t["from"]["id"])}

    found = set()
    for t in traces:
        if t["relation"] != "verified_by" or not _is_req(records, t["from"]["id"]):
            continue
        dst = records.get(t["to"]["id"], {})
        if dst.get("kind") == "VerificationPattern":
            found.add((t["from"]["id"], "pattern", t["to"]["id"]))
        elif dst.get("kind") == "Artifact" and _ART_CATEGORY.get(dst.get("artifactKind")):
            found.add((t["from"]["id"], _ART_CATEGORY[dst["artifactKind"]], t["to"]["id"]))
    for art in records.values():
        if art.get("kind") != "Artifact" or art.get("artifactKind") not in _ART_CATEGORY:
            continue
        cat = _ART_CATEGORY[art["artifactKind"]]
        for r in records.values():
            if r.get("kind") == "Requirement" and any(
                    records.get(a, {}).get("artifact") == art["id"] for a in r.get("sourceAnchors", [])):
                found.add((r["id"], cat, art["id"]))
        for t in traces:
            if t["to"]["id"] != art["id"]:
                continue
            src = t["from"]["id"]
            if t["relation"] == "implemented_by" and _is_req(records, src):
                found.add((src, cat, art["id"]))
            elif t["relation"] in ("observed_by", "realized_by") and records.get(src, {}).get("kind") == "VerificationPattern":
                found.update((q, cat, art["id"]) for q in reqs_verifying(src))
    for t in traces:
        if t["relation"] == "evidenced_by" and records.get(t["to"]["id"], {}).get("kind") == "EvidenceRun":
            found.update((q, "result", t["to"]["id"]) for q in reqs_verifying(t["from"]["id"]))
    for run in records.values():
        if run.get("kind") != "EvidenceRun":
            continue
        for res in run.get("results", []):
            found.update((q, "result", run["id"]) for q in reqs_verifying(res["patternId"]))
        for cov in run.get("coverageMeasurements", []):
            found.add((cov["requirementId"], "coverage", cov["artifactId"]))
    return found


def _input_mismatches(model):
    current = evidence.input_digests(model)
    problems, skipped = [], []
    for run in model.records.values():
        if run.get("kind") != "EvidenceRun":
            continue
        if run.get("provenance") == "synthetic" or run.get("profileId") != model.profile:
            skipped.append(dict(run=run["id"], reason="synthetic" if run.get("provenance") == "synthetic" else "other_profile"))
            continue
        for key, value in current.items():
            if run.get("inputs", {}).get(key) != value:
                problems.append(dict(code="INPUT-MISMATCH", target=run["id"], via=key))
    return problems, skipped


def reconcile(model):
    edges, problems, unlinked = _edges(model)
    independent = _reverse_from_targets(model)
    forward_keys = {(e[0], e[1], e[2]) for e in edges}
    for req, cat, target in sorted(forward_keys - independent):
        problems.append(dict(code="REVERSE-MISSING", requirement=req, target=target, via=cat))
    for req, cat, target in sorted(independent - forward_keys):
        problems.append(dict(code="FORWARD-MISSING", requirement=req, target=target, via=cat))
    forward = defaultdict(set)
    reverse = defaultdict(set)
    for req, cat, target, via, anchors, version in edges:
        forward[(req, cat)].add((target, via))
        reverse[(target, cat)].add((req, via))
    forward_total = sum(len(v) for v in forward.values())
    reverse_total = sum(len(v) for v in reverse.values())
    for (req, cat), items in forward.items():
        for target, via in items:
            if (req, via) not in reverse[(target, cat)]:
                problems.append(dict(code="REVERSE-MISSING", requirement=req, target=target, via=via))
    for d in model.diagnostics:
        if d.get("blocking"):
            problems.append(dict(code="MODEL-" + d["ruleId"], target=d.get("entityId"), message=d["message"]))
    input_problems, unverified_runs = _input_mismatches(model)
    problems.extend(input_problems)
    counts = {c: len({e[2:4] + (e[0],) for e in edges if e[1] == c}) for c in CATEGORIES}
    targets = {c: len({e[2] for e in edges if e[1] == c}) for c in CATEGORIES}
    links = [dict(requirement=q, category=c, target=t, via=v, targetRevision=ver[0], targetContentHash=ver[1])
             for q, c, t, v, _, ver in sorted(set(edges), key=lambda e: e[:4])]
    return dict(snapshotId=model.snapshot_id, profile=model.profile, edges=len(set(edges)),
                counts=counts, distinctTargets=targets, forward=forward_total, reverse=reverse_total,
                requirements=sorted({e[0] for e in edges}), links=links,
                unlinkedResults=unlinked, unverifiedRuns=unverified_runs,
                manyToMany=dict(
                    requirementsWithMultipleTargets=sorted(
                        {q for (q, c), v in forward.items() if len({t for t, _ in v}) > 1}),
                    targetsWithMultipleRequirements=sorted(
                        {t for (t, c), v in reverse.items() if len({q for q, _ in v}) > 1})),
                problems=problems,
                consistent=forward_total == reverse_total and not problems,
                reverseOf={f"{t}|{c}": sorted({q for q, _ in v}) for (t, c), v in reverse.items()})
