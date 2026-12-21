"""Summarize measured trials without treating missing or failed trials as success."""
import math


def summarize_trials(trials, *, required_count, goal_ms=None):
    """Nearest-rank latency statistics for explicitly verified successful trials.

    A goal verdict requires all requested trials to be valid. Environment and
    fixture comparability must be established by the caller before using a goal.
    """
    if type(required_count) is not int or required_count < 1:
        raise ValueError('required_count must be positive')
    if goal_ms is not None and (type(goal_ms) not in (int, float) or not math.isfinite(goal_ms) or goal_ms < 0):
        raise ValueError('Invalid latency goal')
    counts = dict(success=0, failed=0, timeout=0, interrupted=0, unverified=0)
    values = []
    for trial in trials:
        state = trial['state']
        if state not in counts:
            raise ValueError('Invalid trial state')
        if state == 'success':
            elapsed = trial.get('elapsedMs')
            if type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed < 0:
                raise ValueError('Invalid elapsed time')
            if trial.get('correctness') is not True:
                state = 'unverified'
            else:
                values.append(elapsed)
        counts[state] += 1
    count = sum(counts.values())
    if count > required_count:
        raise ValueError('Too many trials')
    values.sort()

    def rank(percent):
        return values[(len(values) * percent + 99) // 100 - 1] if values else None

    p95 = rank(95)
    complete = count == required_count and counts['success'] == required_count
    verdict = ('not_measured' if not count else 'incomplete' if not complete else
               'no_goal' if goal_ms is None else 'pass' if p95 <= goal_ms else 'fail')
    return dict(samples=count, requiredSamples=required_count, counts=counts,
                p50Ms=rank(50), p95Ms=p95, p99Ms=rank(99),
                maxMs=values[-1] if values else None, verdict=verdict)
