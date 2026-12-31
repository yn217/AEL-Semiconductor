"""EXT-160 candidate: AI judgment freshness against input digests.

Pure and read-only. Never sends, approves or deletes anything; re-ask output is
a local draft that needs an explicit user action to export.
"""


def judgment_freshness(judgment, current):
    """judgment: {'id', 'snapshot', 'dependencies': {kind: digest}}; current: {kind: digest}.

    Returns {'state': fresh|stale|unknown, 'changed', 'missing'}. A changed
    digest is stale; an undeclared/unobservable digest is unknown unless a
    change was already proven. Layout-only state is not an input.
    """
    deps = judgment.get('dependencies') or {}
    required = set(judgment.get('requiredInputs', ()))
    keys = set(deps) | required
    known = lambda value: isinstance(value, str) and bool(value.strip())
    changed = sorted(k for k, d in deps.items() if known(d) and known(current.get(k)) and current[k] != d)
    missing = sorted(k for k in keys if not known(deps.get(k)) or not known(current.get(k)))
    if judgment.get('previousVersion') or changed:
        state = 'stale'
    elif not keys or missing:
        state = 'unknown'
    else:
        state = 'fresh'
    return {'id': judgment.get('id'), 'state': state, 'changed': changed, 'missing': missing}


def reask_candidate(judgment, current):
    """Local re-question draft for a non-fresh judgment; the old one is kept."""
    result = judgment_freshness(judgment, current)
    if result['state'] == 'fresh':
        return None
    return {'previousJudgmentRef': judgment['id'], 'originalSnapshot': judgment.get('snapshot'),
            'originalProfile': judgment.get('profile'), 'currentSnapshot': judgment.get('currentSnapshot'),
            'currentProfile': judgment.get('currentProfile'),
            'reason': result['state'], 'changedInputs': result['changed'],
            'unverifiedInputs': result['missing'], 'sent': False, 'approved': False}


def classify_late_answer(answer_snapshot, current_snapshot):
    """Late answers stay with their own snapshot and never join current ones."""
    if not all(isinstance(s, str) and s.strip() for s in (answer_snapshot, current_snapshot)):
        return 'unknown'
    return 'current' if answer_snapshot == current_snapshot else 'stale'
