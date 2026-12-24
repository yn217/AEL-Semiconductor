"""Freshness and side-by-side comparison of already-validated AI answer previews (EXT-159/160).

Pure functions: no Review is created, nothing is approved, no provider is run.
"""

_SCOPE = ('snapshotId', 'profileId', 'requirementId')


def freshness(record, current_digests):
    """Return fresh/stale/unknown for a saved answer against current dependency digests."""
    saved = record.get('dependencies')
    if not isinstance(saved, dict) or not saved:
        return dict(state='unknown', changed=[], missing=[], reason='dependencies not recorded')
    changed = sorted(k for k, v in saved.items() if k in current_digests and current_digests[k] != v)
    missing = sorted(k for k in saved if k not in current_digests)
    if changed:
        return dict(state='stale', changed=changed, missing=missing, reason='dependency changed')
    if missing:
        return dict(state='unknown', changed=[], missing=missing, reason='dependency not available')
    return dict(state='fresh', changed=[], missing=[], reason='')


def compare_answers(answers, merged=False):
    """Compare answers side by side; blind lanes may only be combined with merged=True."""
    if not merged:
        raise ValueError('Blind lanes must not be compared before merge')
    if len(answers) < 2:
        raise ValueError('At least two answers are required')
    differences = [f for f in _SCOPE if len({a[f] for a in answers}) > 1]
    if len({tuple(sorted(a['targetRefs'])) for a in answers}) > 1:
        differences.append('targetRefs')
    verdicts = {a['modelId']: a['verdict'] for a in answers}
    anchors = {}
    for a in answers:
        for f in a['findings']:
            anchors.setdefault(f['anchorId'], {})[a['modelId']] = dict(
                category=f['category'], severity=f['severity'], issue=f['issue'])
    comparable = not differences
    if not comparable:
        agreement = 'not_comparable'
    else:
        agreement = 'agree' if len(set(verdicts.values())) == 1 else 'disagree'
    return dict(
        comparable=comparable,
        conditionDifferences=differences,
        verdicts=verdicts,
        agreement=agreement,
        findingsByAnchor=anchors,
        limitations={a['modelId']: a['limitations'] for a in answers},
        modelIdentity='self-declared',
        approvalEligible=False)
