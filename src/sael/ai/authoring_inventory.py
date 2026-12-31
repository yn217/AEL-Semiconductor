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


def project_inventory(model, artifact_ids=None):
    """Inventory every registered spec in the profile, including unavailable ones.

    Explicit selections outside the profile are reported unavailable. Source
    versions are part of the manifest digest and no source files are changed.
    """
    from sael.source.model_loader import profiles
    from sael.source.source_inventory import IndexedLines
    eligible = {aid for aid, record in model.records.items()
                if record.get('artifactKind') == 'spec' and model.profile in profiles(record)}
    if artifact_ids is not None and (not isinstance(artifact_ids, (list, tuple))
            or not all(isinstance(aid, str) and aid for aid in artifact_ids)):
        raise ValueError('artifact IDs must be nonempty strings')
    requested = sorted(eligible if artifact_ids is None else set(artifact_ids))
    artifacts, versions, unavailable = [], {}, {}
    for aid in requested:
        source = model.sources.get(aid) if aid in eligible and aid not in model.stale else None
        if source is None:
            unavailable[aid] = 'outside_profile_or_unavailable'
            artifacts.append(dict(id=aid, lines=None))
        else:
            versions[aid] = source.hash
            artifacts.append(dict(id=aid, lines=IndexedLines(source)))
    result = inventory(artifacts, snapshot_id=model.snapshot_id, profile_id=model.profile)
    body = {k: v for k, v in result.items() if k not in ('inventoryDigest', 'complete')}
    omitted = sorted(eligible - set(requested))
    body.update(sourceVersions=versions, unavailableReasons=unavailable, omittedProfileArtifacts=omitted)
    return dict(body, inventoryDigest=review.digest(body), complete=result['complete'] and not omitted)


def inventory_page(manifest, offset=0, limit=100):
    """Return a bounded view without changing the full inventory denominator."""
    check_inventory(manifest)
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError('invalid inventory page')
    units = manifest['units']
    if offset > len(units):
        raise ValueError('inventory offset outside scope')
    end = min(offset + limit, len(units))
    return dict(snapshotId=manifest['snapshotId'], profileId=manifest['profileId'],
                inventoryDigest=manifest['inventoryDigest'], complete=manifest['complete'],
                sourceVersions=manifest.get('sourceVersions', {}),
                unavailableArtifacts=manifest['unavailableArtifacts'],
                unavailableReasons=manifest.get('unavailableReasons', {}), total=len(units),
                unfetched=sum(u.get('fetched') is not True for u in units),
                next=end if end < len(units) else None, units=units[offset:end])


CATEGORIES = ("要求", "条件", "期待", "例外", "保持", "時間", "構成")


def check_inventory(manifest):
    """Check the pinned inventory before assigning or reviewing source units."""
    body = {k: v for k, v in manifest.items() if k not in ("inventoryDigest", "complete")}
    if manifest.get("inventoryDigest") != review.digest(body):
        raise ValueError("inventory digest mismatch")
    units = manifest["units"]
    ids = [u["id"] for u in units]
    if len(ids) != len(set(ids)) or any(
            (u.get("snapshotId"), u.get("profileId")) != (manifest["snapshotId"], manifest["profileId"])
            for u in units):
        raise ValueError("inventory source identity mismatch")
    complete = (bool(units) and not manifest["unavailableArtifacts"] and not manifest.get('omittedProfileArtifacts')
                and all(u.get("fetched") is True for u in units))
    if manifest.get("complete") is not complete:
        raise ValueError("inventory completeness mismatch")


def classify(manifest, classifications):
    """Apply supplied unit categories and re-pin the digest; unlisted units stay unclassified."""
    check_inventory(manifest)
    known = {u["id"] for u in manifest["units"]}
    if set(classifications) - known or any(c not in CATEGORIES for c in classifications.values()):
        raise ValueError("unknown unit or category")
    units = [dict(u, classification=classifications.get(u["id"], "unclassified")) for u in manifest["units"]]
    body = {k: v for k, v in manifest.items() if k not in ("inventoryDigest", "complete")}
    body["units"] = units
    return dict(body, inventoryDigest=review.digest(body), complete=manifest["complete"])


def chapter_work(manifest, assignments, *, terminology, shared_interface):
    """Issue chapter tasks from explicit unit assignments, retaining unassigned units."""
    check_inventory(manifest)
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
    check_inventory(manifest)
    if (task["inventoryDigest"] != manifest["inventoryDigest"] or
        task["snapshotId"] != manifest["snapshotId"] or task["profileId"] != manifest["profileId"]):
        raise ValueError("stale chapter task")
    if task["state"] == "blocked" or not manifest["complete"]:
        raise ValueError("incomplete source inventory")
    refs = task.get("sourceUnitRefs")
    index = {u["id"]: u for u in manifest["units"]}
    if (not isinstance(refs, list) or len(set(refs)) != len(refs)
            or any(ref not in index or index[ref].get("fetched") is not True for ref in refs)):
        raise ValueError("invalid chapter source units")
    if draft.get("chapterKey") != task["chapterKey"]:
        raise ValueError("chapter mismatch")
    errors = authoring.validate_chapter_draft(draft)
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
    findings, reviewers = {}, {}
    for role, submission in submissions.items():
        issued = handoff[role]
        actor = submission.get('reviewerId') if isinstance(submission, dict) else None
        if not isinstance(actor, str) or not actor.strip():
            raise ValueError('reviewer identity required')
        if actor.strip().casefold() in {v.casefold() for v in reviewers.values()}:
            raise ValueError('independent reviewers must have distinct identities')
        reviewers[role] = actor.strip()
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
    return dict(merged, reviewers=reviewers, missingReviewers=missing, state="partial" if missing else "awaiting_human_review",
                autoApproved=False)


def run_chapters(work, runner, *, budget_runs, previous=None):
    """Run or resume pinned chapter tasks. Failed and blocked work remains visible.

    The budget counts attempts in this invocation. Results are candidates only.
    A resume must use exactly the same task definitions and inventory bindings.
    """
    if type(budget_runs) is not int or budget_runs < 0:
        raise ValueError("non-negative integer run budget required")
    queue = list(work["tasks"])
    ids = [task["id"] for task in queue]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate chapter task")
    work_digest = review.digest(work)
    if previous is not None:
        if previous.get("workDigest") != work_digest:
            raise ValueError("stale chapter work")
        results = dict(previous.get("results") or {})
        if set(results) - set(ids) or any(t["id"] in results and t["state"] == "blocked" for t in queue):
            raise ValueError("invalid completed chapter tasks")
        attempts = dict(previous.get("attempts") or {})
        if set(attempts) - set(ids) or any(type(n) is not int or n < 0 for n in attempts.values()):
            raise ValueError("invalid chapter attempts")
    else:
        results, attempts = {}, {}
    pending, blocked, failed = [], [], {}
    used = 0
    retry_ids = set(previous.get("failed") or {}) if previous is not None else set()
    if retry_ids - set(ids):
        raise ValueError("invalid failed chapter tasks")
    queue.sort(key=lambda task: task["id"] in retry_ids)
    for task in queue:
        ident = task["id"]
        if ident in results:
            continue
        if task["state"] == "blocked":
            blocked.append(ident)
        elif used >= budget_runs:
            pending.append(ident)
        else:
            used += 1
            attempts[ident] = attempts.get(ident, 0) + 1
            try:
                results[ident] = runner(task)
            except Exception as error:
                failed[ident] = type(error).__name__
    inventory_pending = (work.get("inventoryComplete") is False or bool(work.get("unassigned"))
                         or bool(work.get("unavailableArtifacts")))
    state = "partial" if pending or blocked or failed or inventory_pending else "complete"
    return dict(state=state, results=results, pending=pending, blocked=blocked, failed=failed,
                attempts=attempts, workDigest=work_digest, inventoryPending=inventory_pending, published=False)


def progress(manifest, work, reviewed):
    """Report chapter and source coverage separately from reviewer completion."""
    check_inventory(manifest)
    tasks = work["tasks"]
    known = {u["id"] for u in manifest["units"]}
    ids = [t["id"] for t in tasks]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate chapter task")
    assigned = set()
    for task in tasks:
        if (task.get("inventoryDigest"), task.get("snapshotId"), task.get("profileId")) != (
                manifest["inventoryDigest"], manifest["snapshotId"], manifest["profileId"]):
            raise ValueError("stale chapter task")
        refs = task.get("sourceUnitRefs")
        if (not isinstance(refs, list) or not all(isinstance(r, str) for r in refs)
                or len(refs) != len(set(refs)) or set(refs) - known):
            raise ValueError("invalid chapter source units")
        assigned.update(refs)
    unassigned = sorted(known - assigned)
    if set(reviewed) - {t["id"] for t in tasks}:
        raise ValueError("unknown chapter task")
    pending = [t["id"] for t in tasks if reviewed.get(t["id"], {}).get("state") != "awaiting_human_review"]
    blocked = [t["id"] for t in tasks if t["state"] == "blocked"]
    return dict(unassigned=unassigned, unavailableArtifacts=manifest["unavailableArtifacts"],
                pendingReview=pending, blocked=blocked, published=False,
                readyForHumanReview=manifest["complete"] and not unassigned and not pending and not blocked)
