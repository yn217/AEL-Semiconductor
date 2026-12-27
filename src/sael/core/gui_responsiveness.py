"""GUI-026 (#668) response-time candidates and pure decision rules.

All goals are candidates (unmeasured). Unknown or incomplete input never yields a pass.
"""
import hashlib
import json

from performance_summary import summarize_trials

GOALS_MS = {
    'initial_interactive': 1000,
    'selection_highlight': 200,
    'filter_response': 200,
    'evidence_fetch': 500,
    'remaining_first_100': 500,
    'frame_time': 16.7,
    'save_feedback': 200,
    'exact_obligation_count': 5000,
}
GOAL_STATUS = 'candidate_unmeasured'
MODES = ('cold', 'warm')
LOCALITIES = ('local', 'remote')
CACHE_KEY_FIELDS = ('project', 'snapshot', 'profile', 'instance', 'analysisVersion', 'range', 'permission')


def evaluate_operation(metric, mode, locality, trials, *, required_count=30):
    """Verdict for one metric; cold/warm and local/remote are never pooled."""
    if metric not in GOALS_MS:
        raise ValueError('Unknown metric')
    if mode not in MODES or locality not in LOCALITIES:
        raise ValueError('mode must be cold/warm and locality local/remote')
    for trial in trials:
        if trial.get('mode', mode) != mode or trial.get('locality', locality) != locality:
            raise ValueError('cold/warm and local/remote trials must not be mixed')
    summary = summarize_trials(trials, required_count=required_count, goal_ms=GOALS_MS[metric])
    return dict(metric=metric, mode=mode, locality=locality, goalMs=GOALS_MS[metric],
                goalStatus=GOAL_STATUS, **summary)


def accept_response(request, current):
    """A response is shown only if it still matches the current selection, snapshot and permission."""
    for key in ('targetId', 'snapshot', 'permissionEpoch'):
        if request.get(key) is None or request.get(key) != current.get(key):
            return dict(accepted=False, reason='stale_' + key)
    return dict(accepted=True, reason=None)


def cache_key(**parts):
    missing = [name for name in CACHE_KEY_FIELDS if parts.get(name) is None]
    extra = sorted(set(parts) - set(CACHE_KEY_FIELDS))
    if missing or extra:
        raise ValueError('cache key requires exactly %s (missing %s, extra %s)'
                         % (list(CACHE_KEY_FIELDS), missing, extra))
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def usable_for_gate(count):
    """Only exact counts may feed an acceptance gate; approximate counts are display-only."""
    return count.get('exact') is True and type(count.get('value')) is int and count['value'] >= 0


def degrade(result, *, limit_reached, unanalyzed_ranges=()):
    """Mark a limit-reached result as incomplete; never convert it to PASS or zero items."""
    result = dict(result)
    unanalyzed = list(unanalyzed_ranges)
    if limit_reached and not unanalyzed:
        raise ValueError('limit reached requires the unanalyzed range to be stated')
    if unanalyzed:
        result['status'] = 'incomplete'
        result['unanalyzedRanges'] = unanalyzed
        if result.get('count') == 0:
            result['count'] = None
    return result
