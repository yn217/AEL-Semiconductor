"""Summarize measured trials without treating missing or failed trials as success."""
import math


P0_OPERATION_GOALS_MS = (('initial_display', 1500), ('select_counterpart', 150), ('open_10k_file', 500))
INITIAL_INDEX_OPERATION = 'initial_indexing'
P0_REPEAT_COUNT = 30


def p0_measurement_plan(*, fixture_digest):
    """Bind the three docs/96 P0 goals to one fixtureDigest; initial indexing is separate with no goal."""
    if not isinstance(fixture_digest, str) or not fixture_digest.strip():
        raise ValueError('fixture_digest is required')
    return dict(
        fixtureDigest=fixture_digest,
        operations=[dict(operationId=name, goalMs=goal, repeatCount=P0_REPEAT_COUNT)
                    for name, goal in P0_OPERATION_GOALS_MS],
        separateOperations=[dict(operationId=INITIAL_INDEX_OPERATION, goalMs=None, goalState='unknown',
                                 repeatCount=P0_REPEAT_COUNT)])


def summarize_by_cache_mode(trials, *, required_count, goal_ms=None):
    """Summarize cold and warm trials separately; each trial must carry cacheMode cold or warm."""
    groups = {'cold': [], 'warm': []}
    for trial in trials:
        mode = trial.get('cacheMode')
        if mode not in groups:
            raise ValueError('cacheMode must be cold or warm')
        groups[mode].append(trial)
    return {mode: summarize_trials(items, required_count=required_count, goal_ms=goal_ms)
            for mode, items in groups.items()}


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
    observed = dict(p50Ms=rank(50), p95Ms=p95, p99Ms=rank(99), maxMs=values[-1] if values else None)
    # Successful trials can be inspected separately. An incomplete population
    # cannot supply the headline percentiles used for a goal comparison.
    result = dict(samples=count, requiredSamples=required_count, counts=counts,
                  **(observed if complete else dict.fromkeys(observed)), verdict=verdict)
    if not complete:
        result['verifiedSuccessStatistics'] = observed
    return result
