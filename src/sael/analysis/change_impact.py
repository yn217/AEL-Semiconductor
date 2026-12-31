"""Deterministic snapshot comparison and conservative, local review impact."""
import hashlib, json
from collections import defaultdict, deque
from threading import Lock

KINDS = {"Artifact", "Anchor", "Requirement", "Trace", "VerificationPattern",
         "VerificationObligation", "EvidenceRun"}
VERIFICATION_KINDS = {"VerificationPattern", "VerificationObligation", "EvidenceRun"}
DEPENDENCY_KINDS = {
    "source_anchor": "source", "source_context": "source",
    "requirement_source": "requirement", "child_requirement": "requirement", "spec_heading": "source",
    "trace_anchor": "trace", "outgoing_trace": "trace", "incoming_trace": "trace", "trace_target": "trace",
    "trace_owner": "ownership",
    "verification_pattern": "verification", "obligation_pattern": "verification",
    "verification_obligation": "verification", "execution_evidence": "verification",
    "evidence_artifact": "verification",
}
NOT_EVALUATED = ["blackbox", "unresolved_hierarchy", "budget"]


def dependency_components(nodes, edges):
    """Iterative Kosaraju SCCs for the traversed graph, including long chains."""
    forward, reverse = defaultdict(list), defaultdict(list)
    self_loops = set()
    for source, target in edges:
        forward[source].append(target)
        reverse[target].append(source)
        if source == target:
            self_loops.add(source)
    visited, order = set(), []
    for node in nodes:
        if node in visited:
            continue
        visited.add(node)
        stack = [(node, iter(forward[node]))]
        while stack:
            current, children = stack[-1]
            child = next(children, None)
            if child is None:
                order.append(current)
                stack.pop()
            elif child not in visited:
                visited.add(child)
                stack.append((child, iter(forward[child])))
    visited, result = set(), {}
    for node in reversed(order):
        if node in visited:
            continue
        visited.add(node)
        component, stack = [], [node]
        while stack:
            current = stack.pop()
            component.append(current)
            for child in reverse[current]:
                if child not in visited:
                    visited.add(child)
                    stack.append(child)
        if len(component) > 1 or node in self_loops:
            identity = min(component)
            for member in component:
                result[member] = (identity, len(component))
    return result


class ImpactRows(list):
    """Cached rows with constant-time predecessor lookup for paged explanations."""
    def __init__(self, rows, baseline=None, current=None):
        super().__init__(rows)
        self.baseline = baseline
        self.current = current
        self.by_id = {r["id"]: r for r in rows}
        self._retest = None
        self._retest_key = None
        self._retest_lock = Lock()
        self._eco = None
        self._eco_key = None
        self._eco_current = None
        self._eco_lock = Lock()

    def eco_review(self, baseline, current):
        from sael.analysis.eco_change_review import build_review
        with self._eco_lock:
            if self._eco is None or self._eco_key is not baseline or self._eco_current is not current:
                self._eco = build_review(baseline, current, self)
                self._eco_key = baseline
                self._eco_current = current
            return self._eco

    def retest(self, current):
        with self._retest_lock:
            # Loaded models identify their project in config. Keep the model
            # alive with the cache entry so object identity cannot be reused.
            key = current
            if self._retest is None or self._retest_key is not key:
                self._retest = retest_preview(self, current)
                self._retest_key = key
            return self._retest


def explain_page(rows, start, size=100):
    result = []
    for row in rows[start:start+size]:
        steps, current = [], row
        while current["via"] is not None and len(steps) < 12:
            steps.append(dict(source=current["via"], target=current["id"], reason=current["reason"],
                              versions=current["edgeVersions"]))
            current = rows.by_id[current["via"]]
        result.append(dict(row, dependencyPath=dict(steps=list(reversed(steps)), truncated=current["via"] is not None)))
    return result


def dependency_path_page(rows, target, offset=0, limit=50):
    """Read a predecessor path from the target side, including removed edges."""
    if target not in rows.by_id or type(offset) is not int or offset < 0 or not 1 <= limit <= 100:
        raise ValueError("Invalid dependency path")
    current = rows.by_id[target]
    for _ in range(offset):
        if current["via"] is None:
            raise ValueError("Dependency path offset exceeds path")
        current = rows.by_id[current["via"]]
    steps = []
    while current["via"] is not None and len(steps) < limit:
        steps.append(dict(source=current["via"], target=current["id"], reason=current["reason"],
                          versions=current["edgeVersions"]))
        current = rows.by_id[current["via"]]
    return dict(steps=list(reversed(steps)), nextOffset=offset + len(steps) if current["via"] is not None else None)


def version_dependency_path_page(rows, target, version, offset=0, limit=50):
    """Find a continuous path in one snapshot, including alternative union paths."""
    if (target not in rows.by_id or version not in {"before", "after"}
            or type(offset) is not int or offset < 0 or not 1 <= limit <= 100):
        raise ValueError("Invalid version dependency path")
    # Search backwards from the target. Store successors to reconstruct the
    # shortest path without enumerating all paths through cyclic graphs.
    queue, seen, successors = deque([target]), {target}, {}
    root = None
    while queue:
        node = queue.popleft()
        present = rows.by_id[node].get("presentBefore" if version == "before" else "present", True)
        if not present:
            continue
        if rows.by_id[node]["change"] != "review_candidate":
            root = node
            break
        for dep in rows.incoming.get(node, ()):
            source = dep["source"]
            if version not in dep["versions"] or source in seen:
                continue
            seen.add(source)
            successors[source] = dict(source=source, target=node, reason=dep["reason"], versions=dep["versions"])
            queue.append(source)
    if root is None:
        return dict(found=False, steps=[], nextOffset=None)
    # Pages run from target towards root, as in dependency_path_page.
    reverse, node = [], root
    while node != target:
        step = successors[node]
        reverse.append(step)
        node = step["target"]
    if offset > len(reverse):
        raise ValueError("Dependency path offset exceeds path")
    end = max(0, len(reverse) - offset)
    start = max(0, end - limit)
    return dict(found=True, root=root, steps=reverse[start:end],
                nextOffset=offset + end - start if start else None)


def incoming_page(rows, target, offset=0, limit=50):
    if target not in rows.by_id or type(offset) is not int or offset < 0 or not 1 <= limit <= 100:
        raise ValueError("Invalid incoming dependency page")
    items = rows.incoming.get(target, ())
    return dict(items=items[offset:offset+limit], total=len(items),
                nextOffset=offset+limit if offset+limit < len(items) else None)


def review_action(kind, present, anchor_state, change="review_candidate"):
    """Suggest a review step without changing approval or execution evidence."""
    if not present:
        if kind in VERIFICATION_KINDS:
            return "retest"
        return "relink" if kind in {"Anchor", "Trace"} else "investigate"
    if kind == "Anchor":
        if anchor_state in {"unresolved", "unknown"}:
            return "reparse"
        if anchor_state == "changed":
            return "relink"
        # Matching text alone cannot prove unchanged dependencies or semantics.
        return "investigate"
    if kind == "Artifact":
        return "reparse" if change in {"source_changed", "added", "record_changed"} else "investigate"
    if kind == "Trace":
        return "review"
    if kind == "EvidenceRun" and change == "added":
        return "review"
    if kind in VERIFICATION_KINDS:
        return "retest"
    if kind == "Requirement":
        return "review"
    return "investigate"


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

    def anchor_text_state(key):
        old, new = before.get(key), after.get(key)
        if not old or not new:
            return "added" if new else "removed"
        if key not in baseline.resolved or key not in current.resolved:
            return "unresolved"
        # Range locators are resolved only after their text hash is verified.
        # Syntax fingerprints alone cannot establish textual equality.
        a, b = old.get("locator", {}), new.get("locator", {})
        if a.get("type") != "range" or b.get("type") != "range" or not a.get("textHash") or not b.get("textHash"):
            return "unknown"
        return "unchanged" if a["textHash"] == b["textHash"] else "changed"

    anchor_states = {key: anchor_text_state(key) for key, record in records.items()
                     if record.get("kind") == "Anchor"}

    # Both graphs matter: a removed link must still identify its former owners.
    adjacency = defaultdict(set)
    edge_sides = {}
    evidence_by_checkpoint = defaultdict(set)
    evidence_versions = defaultdict(lambda: defaultdict(dict))
    def edge(a, b, reason):
        if a in records and b in records and a != b:
            adjacency[a].add((b, reason))
            key = a, b, reason
            edge_sides[key] = edge_sides.get(key, 0) | (1 if side == "before" else 2)

    for side, model in (("before", baseline), ("after", current)):
        # Explicit requirement headings cover section context outside a
        # registered anchor, such as a changed heading above its body.
        old_sections = getattr(baseline, "spec_sections", {})
        new_sections = getattr(current, "spec_sections", {})
        for artifact in old_sections.keys() & new_sections.keys():
            old, new = old_sections[artifact], new_sections[artifact]
            section = old if side == "before" else new
            for rid in old.keys() | new.keys():
                if (rid in section and section[rid] is not None and old.get(rid) != new.get(rid)
                        and records.get(rid, {}).get("kind") == "Requirement"):
                    edge(artifact, rid, "spec_heading")
        for key, record in model.records.items():
            if not active(record):
                continue
            kind = record.get("kind")
            if kind == "Anchor":
                # Unchanged text may still depend on surrounding code. Preserve
                # the review path while distinguishing contextual uncertainty.
                reason = "source_context" if anchor_states.get(key) == "unchanged" else "source_anchor"
                edge(record.get("artifact"), key, reason)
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
                # A requirement can also be the destination of a trace.
                # Do not reverse arbitrary RTL/artifact edges.
                if records.get(dst, {}).get("kind") == "Requirement":
                    edge(dst, key, "incoming_trace")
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
                    if result.get("patternId") and result.get("checkpointId"):
                        point = result["patternId"], result["checkpointId"]
                        evidence_by_checkpoint[point].add(key)
                        evidence_versions[point][side][key] = dict(
                            runId=key, runState=getattr(model, "runs", {}).get(key, "unknown"),
                            recordedStatus=result.get("status"), provenance=record.get("provenance"))
                for artifact in record.get("artifacts", ()):
                    edge(artifact, key, "evidence_artifact")

    # Changed roots expand. A reached requirement only reaches its verification
    # records, so sibling links are not reported. Spec anchors whose text is
    # unchanged or unverifiable stay undetermined and do not fan out.
    verification_edges = {"verification_pattern", "verification_obligation",
                          "obligation_pattern", "execution_evidence"}
    def expands(key):
        kind = records[key].get("kind")
        if kind == "Artifact":
            return key in changed
        if kind == "Anchor":
            spec = records.get(records[key].get("artifact"), {}).get("artifactKind") == "spec"
            return not (spec and anchor_states.get(key) in {"unchanged", "unknown", "unresolved"})
        return True
    paths = {key: (key, None, None) for key in sorted(changed)}
    # A union-graph route can combine edges that never coexisted in either
    # snapshot. Track the versions supporting the entire displayed path.
    path_sides = {key: (1 if key in before else 0) | (2 if key in after else 0) for key in paths}
    queue = deque(paths)
    traversed = set()
    while queue:
        key = queue.popleft()
        if not expands(key):
            continue
        for target, reason in sorted(adjacency.get(key, ())):
            if (records[key].get("kind") == "Requirement" and paths[key][1] is not None
                    and paths[key][2] not in {"requirement_source", "child_requirement", "spec_heading"}
                    and reason not in verification_edges):
                continue
            traversed.add((key, target, reason))
            if target not in paths:
                paths[target] = (paths[key][0], key, reason)
                path_sides[target] = path_sides[key] & edge_sides[(key, target, reason)]
                queue.append(target)

    components = dependency_components(paths, ((a, b) for a, b, _ in traversed))
    incoming = defaultdict(list)
    for source, target, reason in sorted(traversed):
        mask = edge_sides.get((source, target, reason), 0)
        incoming[target].append(dict(source=source, reason=reason,
            versions=[name for bit, name in ((1, "before"), (2, "after")) if mask & bit]))

    def checkpoint_review(key, record):
        # A pattern can cover several requirements. Narrow only through explicit
        # obligation links; retain unmapped checkpoints for manual review.
        checkpoints = record.get("expected", ())
        affected = {oid for cp in checkpoints for oid in cp.get("obligationRefs", ())
                    if oid in paths or records.get(oid, {}).get("requirementId") in paths}
        whole_pattern = key in changed or not affected
        items = []
        evidence_summary = dict(checkpoints=0, withCurrentResult=0, withoutCurrentResult=0,
                                withChangedCurrentResult=0, withCurrentFailure=0,
                                withConflictingCurrentResults=0, unmapped=0)
        for cp in checkpoints:
            refs = cp.get("obligationRefs", ())
            matched = [oid for oid in refs if oid in affected]
            if not whole_pattern and refs and not matched:
                continue
            owners = sorted({records[oid]["requirementId"] for oid in (refs if whole_pattern else matched)
                             if oid in records and records[oid].get("requirementId") in after})
            if not owners and (whole_pattern or not refs):
                owners = [rid for rid in record.get("requirements", ()) if rid in after]
            point = key, cp["id"]
            versions = {}
            for side in ("before", "after"):
                runs = evidence_versions[point].get(side, {})
                versions[side] = dict(count=len(runs), items=[runs[rid] for rid in sorted(runs)[:10]])
            # Count all runs before applying the display limit. A retained PASS
            # is evidence history and never establishes revalidation approval.
            current_runs = [r for r in evidence_versions[point].get("after", {}).values()
                            if r["runState"] == "current"]
            statuses = sorted({r["recordedStatus"] for r in current_runs if r["recordedStatus"]})
            changed_runs = [r["runId"] for r in current_runs
                            if baseline.record_digests.get(r["runId"]) != current.record_digests.get(r["runId"])]
            assessment = dict(currentRunCount=len(current_runs), currentStatuses=statuses,
                              changedCurrentRunCount=len(changed_runs),
                              changedCurrentRunIds=sorted(changed_runs)[:10],
                              approval="not_established")
            evidence_summary["checkpoints"] += 1
            evidence_summary["withCurrentResult" if current_runs else "withoutCurrentResult"] += 1
            evidence_summary["withChangedCurrentResult"] += bool(changed_runs)
            evidence_summary["withCurrentFailure"] += "fail" in statuses
            evidence_summary["withConflictingCurrentResults"] += len(statuses) > 1
            evidence_summary["unmapped"] += not bool(refs)
            items.append(dict(id=cp["id"], scope="pattern" if whole_pattern else
                              "linked" if matched else "unmapped",
                              obligationIds=list(refs) if whole_pattern else matched,
                              requirementIds=owners[:20],
                              evidenceRunIds=sorted(evidence_by_checkpoint[key, cp["id"]])[:10],
                              evidenceCount=len(evidence_by_checkpoint[key, cp["id"]]),
                              evidenceVersions=versions, revalidationEvidence=assessment))
        return dict(total=len(items), items=items[:50], evidenceSummary=evidence_summary,
                    approval="not_established")
    def reason_path(key, limit=32):
        # Full paths remain available through dependency_path_page. Bound the
        # summary so a long chain does not allocate quadratic path lists.
        ids = []
        while key is not None and len(ids) < limit:
            ids.append(key)
            key = paths[key][1]
        return list(reversed(ids)), key is not None

    def version_binding(key):
        # Bind review scope to actual versions along the dependency path,
        # including unchanged targets reached from a changed source.
        return [(model.record_digests.get(key), getattr(model.sources.get(key), "hash", None))
                if key in side else None for model, side in ((baseline, before), (current, after))]

    # BFS inserts each predecessor before its children. Bind every node and
    # edge in the full path, including nodes omitted from the summary.
    path_digests = {}
    for key, (_, parent, reason) in paths.items():
        binding = [path_digests.get(parent), key, reason, version_binding(key)]
        path_digests[key] = hashlib.sha256(json.dumps(binding, sort_keys=True).encode("utf8")).hexdigest()

    rows = []
    for key in sorted(paths, key=lambda k: (k not in changed, records[k].get("kind", ""), k)):
        root, via, reason = paths[key]
        record = records[key]
        old_source, new_source = baseline.sources.get(key), current.sources.get(key)
        source_change = changed.get(key) == "source_changed"
        row = dict(id=key, kind=record.get("kind"), change=changed.get(key, "review_candidate"),
                         root=root, via=via, reason=reason,
                         present=key in after, presentBefore=key in before,
                         beforeDigest=(getattr(old_source, "hash", None) if source_change else
                                       baseline.record_digests.get(key)) if key in changed and key in before else None,
                         afterDigest=(getattr(new_source, "hash", None) if source_change else
                                      current.record_digests.get(key)) if key in changed and key in after else None,
                         resolved=(key in current.resolved) if record.get("kind") == "Anchor" else None,
                         anchorTextState=anchor_states.get(key))
        row["requiredAction"] = review_action(row["kind"], row["present"], row["anchorTextState"], row["change"])
        row["dependencyKind"] = DEPENDENCY_KINDS.get(reason)
        row["pathVersions"] = [name for bit, name in ((1, "before"), (2, "after"))
                               if path_sides[key] & bit] if via is not None else []
        row["reasonPath"], row["reasonPathTruncated"] = reason_path(key)
        component = components.get(key)
        row["dependencyCycle"] = dict(id=component[0], size=component[1]) if component else None
        row["incomingDependencies"] = dict(total=len(incoming[key]), items=incoming[key][:10])
        row["certainty"] = ("changed" if key in changed else
                            "undetermined" if not path_sides[key] or row["anchorTextState"] in {"unresolved", "unknown"} else "reached")
        row["scopeDigest"] = hashlib.sha256(json.dumps(
            dict(id=key, root=root, pathDigest=path_digests[key], profile=current.profile,
                 incoming=[(dep, path_digests[dep["source"]]) for dep in incoming[key]],
                 before=row["beforeDigest"], after=row["afterDigest"]), sort_keys=True).encode("utf8")).hexdigest()
        mask = edge_sides.get((via, key, reason), 0)
        row["edgeVersions"] = [name for bit, name in ((1, "before"), (2, "after")) if mask & bit]
        if record.get("kind") == "VerificationPattern":
            row["checkpointReview"] = checkpoint_review(key, record)
        rows.append(row)
    result = ImpactRows(rows, baseline, current)
    result.incoming = incoming
    return result


def eco_report(baseline, current):
    """Candidate ECO view: impacted rows, retest targets, and untouched evidence.

    Advisory only: it never approves, applies, or marks anything verified.
    """
    rows = compare(baseline, current)
    hit = {row["id"] for row in rows}
    post_eco_runs = sorted(r["id"] for r in rows
                           if r["kind"] == "EvidenceRun" and r["change"] == "added" and r["present"])
    retest = [dict(id=r["id"], kind=r["kind"], reason=r["reason"], root=r["root"])
              for r in rows if r["requiredAction"] == "retest" and r["id"] not in post_eco_runs]
    undetermined = [dict(id=r["id"], kind=r["kind"], reason="deleted_verification_target", root=r["root"])
                    for r in rows if r["kind"] in VERIFICATION_KINDS and not r["present"]]
    unexpanded = [r["id"] for r in rows if r["kind"] == "Artifact" and r["change"] == "review_candidate"]
    unrelated = sorted(k for k, r in current.records.items()
                       if r.get("kind") == "EvidenceRun" and k not in hit)
    return dict(baselineSnapshotId=baseline.snapshot_id, snapshotId=current.snapshot_id,
                changedIds=[r["id"] for r in rows if r["change"] != "review_candidate"],
                impacted=[dict(id=r["id"], kind=r["kind"], change=r["change"], root=r["root"],
                               via=r["via"], reason=r["reason"], requiredAction=r["requiredAction"],
                               dependencyKind=r["dependencyKind"], reasonPath=r["reasonPath"],
                               reasonPathTruncated=r["reasonPathTruncated"],
                               certainty=r["certainty"], scopeDigest=r["scopeDigest"])
                          for r in rows],
                unverified=retest, undetermined=undetermined, postEcoRunIds=post_eco_runs,
                retestPreview=rows.retest(current),
                unrelatedEvidenceIds=unrelated,
                limits=dict(unexpandedArtifactIds=unexpanded, notEvaluated=NOT_EVALUATED),
                unaffectedClaim="not_established", approval="not_applied")


class RetestRows(list):
    """Keep overflow links out of the serialized summary and ECO preview."""
    def __init__(self):
        super().__init__()
        self.overflow = {}
        self.extra_origins = {}


def retest_preview(rows, current):
    """Union explicit obligation links per profile; never infer executable tests or PASS."""
    obligations, unresolved = {}, set()
    affected = {r["id"] for r in rows}
    for row in rows:
        key, kind = row["id"], row["kind"]
        if kind not in {"VerificationPattern", "VerificationObligation"}:
            continue
        record = current.records.get(key)
        if not record:
            unresolved.add((key, "removed"))
            continue
        if kind == "VerificationObligation":
            refs = [(key, "")]
        else:
            checkpoints = record.get("expected", ())
            linked = {oid for cp in checkpoints for oid in cp.get("obligationRefs", ())
                      if oid in affected or current.records.get(oid, {}).get("requirementId") in affected}
            whole = row["change"] != "review_candidate" or not linked
            refs = [(oid, cp["id"]) for cp in checkpoints for oid in cp.get("obligationRefs", ())
                    if whole or oid in linked]
            if not refs:
                unresolved.add((key, "unmapped_pattern"))
            for cp in record.get("expected", ()):
                if not cp.get("obligationRefs"):
                    unresolved.add((key, "unmapped:" + cp["id"]))
        for oid, checkpoint in refs:
            if current.records.get(oid, {}).get("kind") != "VerificationObligation":
                unresolved.add((key, "missing:" + oid))
                continue
            entry = obligations.setdefault(oid, dict(obligationId=oid, profileId=current.profile,
                patternIds=set(), reasons=set(), checkpoints=set(), targets=set()))
            entry["reasons"].add(row["root"])
            if kind == "VerificationPattern":
                entry["patternIds"].add(key)
                entry["checkpoints"].add(key + ":" + checkpoint)
                entry["targets"].add((key, checkpoint))
    result = RetestRows()
    for key in sorted(obligations):
        entry = obligations[key]
        if not entry["patternIds"]:
            unresolved.add((key, "pattern_not_identified"))
        targets = sorted(entry["targets"])
        if len(entry["reasons"]) > 20:
            result.extra_origins[key] = sorted(entry["reasons"])[20:]
        if len(targets) > 20:
            result.overflow[key] = targets[20:]
        row = dict(obligationId=key, profileId=current.profile,
                           requirementId=current.records[key].get("requirementId"),
                           targets=[dict(patternId=p, checkpointId=c) for p, c in targets[:20]],
                           targetCount=len(targets),
                           **{k: sorted(entry[k])[:20] for k in ("patternIds", "reasons", "checkpoints")})
        if any(len(entry[k]) > 20 for k in ("patternIds", "reasons", "checkpoints")):
            row["detailsTruncated"] = True
            row["reasonCount"] = len(entry["reasons"])
        result.append(row)
    result.extend(dict(unresolvedId=k, reason=r, profileId=current.profile) for k, r in sorted(unresolved))
    return result


def page(baseline, current, start=0, size=100):
    if type(start) is not int or type(size) is not int or not 0 <= start <= 10**9 or not 1 <= size <= 100:
        raise ValueError("Invalid impact page")
    rows = compare(baseline, current)
    return dict(baselineSnapshotId=baseline.snapshot_id, snapshotId=current.snapshot_id,
                profileId=current.profile, total=len(rows), start=start, items=rows[start:start+size])
