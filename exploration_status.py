"""Re-evaluation diff and the three separate completion stages of an exploration (D17, EXP-AT-05/10, docs/35).

Pure functions over plain dicts; nothing is executed or persisted here.
 - reevaluation_diff: a new plan revision marks results of removed or changed targets stale and lists only the
   delta to evaluate; unchanged targets keep their result, but a blocked/failed/unknown result stays unresolved.
 - completion: enumeration, evaluation and review are separate; a budget stop is `partial`, never complete, and
   blocked/failed/unknown work never counts as evaluated or reviewed.
"""
UNRESOLVED = ('blocked', 'failed', 'unknown', 'canceled')
EVALUATED = ('proposed', 'needs_review', 'reviewed')


def _targets(items, name):
    if not isinstance(items, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in items.items()):
        raise ValueError(name + ' must map target id to a digest string')
    return items


def reevaluation_diff(old_targets, new_targets, results):
    """old/new_targets: {targetId: digest}; results: {targetId: {'status': str, 'digest': str}}."""
    old, new = _targets(old_targets, 'old targets'), _targets(new_targets, 'new targets')
    if not isinstance(results, dict):
        raise ValueError('results must be a mapping')
    for key, row in results.items():
        if key not in old:
            raise ValueError('Result for a target that was not in the old plan: ' + str(key))
        if not isinstance(row, dict) or not isinstance(row.get('status'), str) or row.get('digest') != old[key]:
            raise ValueError('Result does not belong to the old target digest: ' + str(key))
    stale, keep, unresolved = [], [], []
    for key in sorted(results):
        status = results[key]['status']
        if key not in new or new[key] != old[key]:
            stale.append(key)                       # input changed or target removed: the old result no longer applies
        elif status in UNRESOLVED:
            unresolved.append(key)                  # unchanged but still not done: never counted as complete
        else:
            keep.append(key)
    evaluate = sorted(k for k in new if k not in results or k in stale)
    return dict(stale=stale, keep=keep, unresolved=unresolved, evaluate=evaluate,
                added=sorted(k for k in new if k not in old), removed=sorted(k for k in old if k not in new),
                changed=sorted(k for k in new if k in old and new[k] != old[k]))


def completion(total, registered, exhausted, statuses, reviewed_required=None, budget_stopped=False):
    """statuses: {targetId: status}. total is None when unknown. Returns the three stages and counts."""
    if total is not None and (type(total) is not int or total < 0):
        raise ValueError('total must be a non-negative integer or None')
    if type(registered) is not int or registered < 0 or (total is not None and registered > total):
        raise ValueError('registered must be an integer within the total')
    if not isinstance(statuses, dict) or len(statuses) > registered:
        raise ValueError('More statuses than registered targets')
    counts = {}
    for status in statuses.values():
        counts[status] = counts.get(status, 0) + 1
    evaluated = sum(counts.get(s, 0) for s in EVALUATED)
    unresolved = sum(counts.get(s, 0) for s in UNRESOLVED)
    enumerated = bool(exhausted) and total is not None and registered == total and not budget_stopped
    evaluation = enumerated and evaluated == total and not unresolved
    required = evaluated if reviewed_required is None else reviewed_required
    review = evaluation and counts.get('reviewed', 0) >= required
    if budget_stopped or not exhausted:
        state = 'partial'
    else:
        state = 'reviewed' if review else 'evaluated' if evaluation else 'enumerated' if enumerated else 'partial'
    return dict(state=state, enumerationComplete=enumerated, evaluationComplete=evaluation, reviewComplete=review,
                totalKnown=total is not None, total=total, enumerated=registered, evaluated=evaluated,
                reviewed=counts.get('reviewed', 0), blocked=counts.get('blocked', 0), failed=counts.get('failed', 0),
                unknown=counts.get('unknown', 0), stale=counts.get('stale', 0),
                remaining=None if total is None else total - registered, budgetStopped=bool(budget_stopped))
