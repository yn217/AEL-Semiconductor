"""Pinned source inventory and independent review handoff for the authoring harness.

Source text remains in the source artifact. Chapter assignment and review
findings are supplied by their respective workers, never inferred here.
"""
from . import ai_spec_authoring as authoring, ai_spec_review as review
from sael.source.source_inventory import units as source_units


def inventory(artifacts, *, snapshot_id, profile_id):
    """Inventory every supplied artifact, including explicitly unavailable ones.

    Each artifact has id and lines. None means unavailable, [] means empty.
    """
    if not snapshot_id or not profile_id:
        raise ValueError("snapshot and profile required")
    rows, unavailable, seen = [], [], set()
    for artifact in artifacts:
        aid = artifact["id"]
        if not isinstance(aid, str) or not aid or aid in seen:
            raise ValueError("unique artifact IDs required")
        seen.add(aid)
        lines = artifact.get("lines")
        if lines is None:
            unavailable.append(aid)
            continue
        for unit in source_units(aid, lines):
            fetched = not unit.get("opaque") and not unit.get("diagnostics")
            rows.append(dict(unit, digest=unit["contentDigest"], fetched=bool(fetched),
                             snapshotId=snapshot_id, profileId=profile_id, classification="unclassified"))
    payload = dict(snapshotId=snapshot_id, profileId=profile_id, artifactRefs=sorted(seen),
                   parserVersion="source-inventory-v1", units=rows, unavailableArtifacts=sorted(unavailable))
    return dict(payload, inventoryDigest=review.digest(payload),
                complete=bool(rows) and not unavailable and all(u["fetched"] for u in rows))


CATEGORIES = ("要求", "条件", "期待", "例外", "保持", "時間", "構成")


def classify(manifest, classifications):
    """Apply supplied unit categories and re-pin the digest; unlisted units stay unclassified."""
    known = {u["id"] for u in manifest["units"]}
    if set(classifications) - known or any(c not in CATEGORIES for c in classifications.values()):
        raise ValueError("unknown unit or category")
    units = [dict(u, classification=classifications.get(u["id"], "unclassified")) for u in manifest["units"]]
    body = {k: v for k, v in manifest.items() if k not in ("inventoryDigest", "complete")}
    body["units"] = units
    return dict(body, inventoryDigest=review.digest(body), complete=manifest["complete"])


def chapter_work(manifest, assignments, *, terminology, shared_interface):
    """Issue chapter tasks from explicit unit assignments, retaining unassigned units."""
    known = {u["id"]: u for u in manifest["units"]}
    if set(assignments) - set(authoring.CHAPTER_TEMPLATE):
        raise ValueError("unknown chapter")
    assigned = set()
    tasks = authoring.build_chapter_tasks(manifest["inventoryDigest"], terminology, shared_interface)
    for task in tasks:
        refs = list(assignments.get(task["chapterKey"], []))
        if len(set(refs)) != len(refs) or any(ref not in known for ref in refs):
            raise ValueError("duplicate or unknown source unit")
        assigned.update(refs)
        task.update(sourceUnitRefs=refs, snapshotId=manifest["snapshotId"],
                    profileId=manifest["profileId"], inventoryDigest=manifest["inventoryDigest"],
                    state="blocked" if any(not known[r]["fetched"] for r in refs) else "pending")
    return dict(tasks=tasks, unassigned=sorted(set(known)-assigned),
                unavailableArtifacts=manifest["unavailableArtifacts"],
                inventoryComplete=manifest["complete"])


def review_handoff(manifest, task, draft):
    """Issue identical peer-blind inputs to two independent reviewers."""
    if (task["inventoryDigest"] != manifest["inventoryDigest"] or
        task["snapshotId"] != manifest["snapshotId"] or task["profileId"] != manifest["profileId"]):
        raise ValueError("stale chapter task")
    if task["state"] == "blocked" or not manifest["complete"]:
        raise ValueError("incomplete source inventory")
    if draft.get("chapterKey") != task["chapterKey"]:
        raise ValueError("chapter mismatch")
    errors = authoring.validate_chapter_draft(draft)
    index = {u["id"]: u for u in manifest["units"]}
    for candidate in draft.get("requirementCandidates", []):
        errors.extend(authoring.check_evidence(candidate, index, snapshot_id=manifest["snapshotId"],
                                               profile_id=manifest["profileId"]))
        if set(candidate.get("sourceRefs", [])) - set(task["sourceUnitRefs"]):
            errors.append("candidate cites a unit outside the chapter task")
    if set(draft.get("sourceUnitRefs", [])) - set(task["sourceUnitRefs"]):
        errors.append("draft cites a unit outside the chapter task")
    if errors:
        raise ValueError("; ".join(errors))
    shared = ["draft:" + review.digest(draft), "inventory:" + manifest["inventoryDigest"]]
    refs = task["sourceUnitRefs"]
    return {role: review.reviewer_input(role, task["id"], "authoring-chapter-review", refs, shared)[1]
            for role in ("A", "B")}


def integrate_reviews(handoff, submissions):
    """Keep independent findings and missing reviewers visible; never approve a draft."""
    if set(submissions) - {"A", "B"}:
        raise ValueError("unknown reviewer")
    findings = {}
    for role, submission in submissions.items():
        issued = handoff[role]
        if submission.get("inputDigest") != issued["inputDigest"]:
            raise ValueError("stale reviewer input")
        items = submission.get("findings")
        if not isinstance(items, list):
            raise ValueError("review findings required")
        for finding in items:
            if (finding.get("targetKey") != issued["targetKey"] or finding.get("ruleId") != issued["ruleId"]
                or set(finding.get("sourceAnchorRefs", [])) - set(issued["sourceUnits"])):
                raise ValueError("review finding outside issued scope")
        findings[role] = items
    merged = review.integrate(findings.get("A", []), findings.get("B", []))
    missing = sorted({"A", "B"} - set(findings))
    return dict(merged, missingReviewers=missing, state="partial" if missing else "awaiting_human_review",
                autoApproved=False)


def run_chapters(work, runner, *, budget_runs):
    """Run chapter tasks until the run budget is spent; unrun tasks stay pending and the result is partial."""
    results, pending, blocked = {}, [], []
    queue = list(work["tasks"])
    for task in queue:
        if task["state"] == "blocked":
            blocked.append(task["id"])
        elif len(results) >= budget_runs:
            pending.append(task["id"])
        else:
            results[task["id"]] = runner(task)
    state = "partial" if pending else "complete"
    return dict(state=state, results=results, pending=pending, blocked=blocked, published=False)


def progress(manifest, work, reviewed):
    """Report chapter and source coverage separately from reviewer completion."""
    tasks = work["tasks"]
    if set(reviewed) - {t["id"] for t in tasks}:
        raise ValueError("unknown chapter task")
    pending = [t["id"] for t in tasks if reviewed.get(t["id"], {}).get("state") != "awaiting_human_review"]
    blocked = [t["id"] for t in tasks if t["state"] == "blocked"]
    return dict(unassigned=work["unassigned"], unavailableArtifacts=manifest["unavailableArtifacts"],
                pendingReview=pending, blocked=blocked, published=False,
                readyForHumanReview=manifest["complete"] and not work["unassigned"] and not pending and not blocked)
