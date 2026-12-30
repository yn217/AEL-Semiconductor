"""EXT-124 read-only ECO review projection over the existing impact graph.

This view compares pinned snapshots, and never applies an ECO or approves a run.
Newly registered evidence is only a revalidation candidate after the existing
run validator marks it current. Registration alone does not establish run time.
"""
from sael.analysis.change_impact import compare, retest_preview, NOT_EVALUATED, ImpactRows


def build_review(baseline, current, rows=None):
    """Return changed IDs, impact paths and scoped pending revalidation separately.

    The existing graph supplies the before/after union and path explanations.
    A checkpoint is in scope only through its explicit obligation link.
    """
    old_project = getattr(baseline, 'config', {}).get('projectId', getattr(baseline, 'project_id', None))
    new_project = getattr(current, 'config', {}).get('projectId', getattr(current, 'project_id', None))
    if not isinstance(old_project, str) or not old_project or old_project != new_project:
        raise ValueError('Snapshots must belong to the same project')
    if baseline.root != current.root or baseline.profile != current.profile:
        raise ValueError('Snapshots must belong to the same project and profile')
    if baseline.snapshot_id == current.snapshot_id:
        raise ValueError('Choose distinct snapshots')
    if rows is None:
        rows = compare(baseline, current)
    elif not isinstance(rows, ImpactRows) or rows.baseline is not baseline or rows.current is not current:
        raise ValueError('Impact rows must be bound to both selected snapshots')
    affected = {r['id'] for r in rows}
    preview = rows.retest(current) if hasattr(rows, "retest") else retest_preview(rows, current)
    obligations = {p['obligationId']: dict(p) for p in preview if 'obligationId' in p}
    targets = {oid: set() for oid in obligations}

    # Rebuild the full target set from the same explicit links as retest_preview.
    # Its display lists are bounded, so they cannot establish complete scope.
    for row in rows:
        if row['kind'] != 'VerificationPattern' or not row['present']:
            continue
        pattern = current.records[row['id']]
        checkpoints = pattern.get('expected', ())
        linked = {oid for cp in checkpoints for oid in cp.get('obligationRefs', ())
                  if oid in affected or current.records.get(oid, {}).get('requirementId') in affected}
        whole = row['change'] != 'review_candidate' or not linked
        for cp in checkpoints:
            for oid in cp.get('obligationRefs', ()):
                if oid in targets and (whole or oid in linked):
                    targets[oid].add((row['id'], cp['id']))

    points = set().union(*targets.values()) if targets else set()
    observations = {point: [] for point in points}
    historical, unrelated, unscoped_changed = set(), set(), set()
    for rid, run in sorted(current.records.items()):
        if run.get('kind') != 'EvidenceRun':
            continue
        matches = [result for result in run.get('results', ())
                   if (result.get('patternId'), result.get('checkpointId')) in points]
        if not matches:
            (unscoped_changed if rid in affected else unrelated).add(rid)
            continue
        if rid in baseline.records:
            historical.add(rid)
            continue
        run_state = getattr(current, 'runs', {}).get(rid, 'unknown')
        for result in matches:
            point = result['patternId'], result['checkpointId']
            observations[point].append(dict(runId=rid, runState=run_state,
                recordedStatus=result.get('status'),
                eligibleForReview=run_state == 'current'))

    pending = []
    for oid, item in sorted(obligations.items()):
        checks = []
        for pid, cid in sorted(targets[oid]):
            evidence = observations[(pid, cid)]
            valid = [e for e in evidence if e['eligibleForReview']]
            checks.append(dict(patternId=pid, checkpointId=cid, evidence=evidence,
                state='results_available' if valid else 'pending_revalidation'))
        state = ('mapping_required' if not checks else 'pending_revalidation'
                 if any(c['state'] == 'pending_revalidation' for c in checks) else 'results_available')
        pending.append(dict(obligationId=oid, requirementId=item.get('requirementId'),
                            state=state, checkpoints=checks, review='candidate'))

    return dict(baselineSnapshotId=baseline.snapshot_id, snapshotId=current.snapshot_id,
        profileId=current.profile, changedIds=[r['id'] for r in rows if r['change'] != 'review_candidate'],
        impactCandidates=[{k: r.get(k) for k in ('id', 'kind', 'change', 'beforeDigest', 'afterDigest',
            'root', 'reasonPath', 'reasonPathTruncated', 'edgeVersions', 'certainty', 'requiredAction', 'scopeDigest')} for r in rows],
        revalidation=pending, unresolvedMappings=[p for p in preview if 'unresolvedId' in p],
        historicalEvidenceIds=sorted(historical), unrelatedEvidenceIds=sorted(unrelated),
        changedUnscopedEvidenceIds=sorted(unscoped_changed),
        limits=list(NOT_EVALUATED), approval='not_applied', verification='not_established')
