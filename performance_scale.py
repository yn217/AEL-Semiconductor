"""docs/96 8.2 measurement record: per-condition 30 trials, cold/warm separation, raw data kept."""
from performance_summary import summarize_trials

REQUIRED_TRIALS = 30
# docs/96 8.2: measurement endpoints per metric
METRICS = {
    'initial_display': ('navigation_start', 'interactive_body_nav_selection_ready'),
    'selection': ('user_event', 'opposite_highlight_for_correct_token'),
    'open': ('request_start', 'target_row_rendered'),
}
MODES = ('cold', 'warm')


def build_measurement(metric, mode, trials, *, warmup_count, cache_clear_method,
                      environment=None, goal_ms=None, required_count=REQUIRED_TRIALS):
    """Return a storable record. Trials keep raw data; failures count against the verdict."""
    if metric not in METRICS:
        raise ValueError('Unknown metric')
    if mode not in MODES:
        raise ValueError('mode must be cold or warm')
    if type(warmup_count) is not int or warmup_count < 0:
        raise ValueError('warmup_count must be a non-negative integer')
    if not isinstance(cache_clear_method, str) or not cache_clear_method.strip():
        raise ValueError('cache_clear_method must be recorded')
    trials = list(trials)
    for trial in trials:
        if trial.get('mode', mode) != mode:
            raise ValueError('cold and warm trials must not be mixed')
        if trial.get('metric', metric) != metric:
            raise ValueError('trials of different metrics must not be mixed')
    summary = summarize_trials(trials, required_count=required_count, goal_ms=goal_ms)
    start, end = METRICS[metric]
    return dict(metric=metric, mode=mode, startEvent=start, endEvent=end,
                warmupCount=warmup_count, cacheClearMethod=cache_clear_method.strip(),
                environment=environment if environment else None,
                environmentRecorded=bool(environment),
                failedCount=sum(summary['counts'][k] for k in ('failed', 'timeout', 'interrupted', 'unverified')),
                summary=summary, rawTrials=[dict(t) for t in trials])


def group_by_condition(records):
    """Aggregate by (metric, mode) only; refuse duplicates so cold/warm never merge."""
    out = {}
    for record in records:
        key = (record['metric'], record['mode'])
        if key in out:
            raise ValueError('Duplicate condition')
        out[key] = record
    return out
