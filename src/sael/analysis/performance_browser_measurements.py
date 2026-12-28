"""Convert opt-in browser paint trials into docs/96 measurement records.

Cache preparation is supplied by the operator. Unknown modes and mixed revisions
are rejected, so a browser session cannot silently become a P0 verdict.
"""
from sael.analysis.performance_scale import build_measurement

OPERATIONS = {'initial_display': 'initial_display', 'selection_highlight': 'selection',
              'open_10k_file': 'open'}


def browser_measurements(report, conditions, *, environment=None):
    """Group actual browser trials by metric and cache mode, keeping all outcomes.

    conditions maps cold/warm to warmupCount and cacheClearMethod. Other browser
    operations are reported separately and do not count as P0 samples.
    """
    snapshot, profile = report.get('snapshotId'), report.get('profileId')
    if not snapshot or not profile:
        raise ValueError('snapshotId and profileId are required')
    groups, other = {}, set()
    for trial in report.get('rawTrials', []):
        if (trial.get('snapshotId'), trial.get('profileId')) != (snapshot, profile):
            raise ValueError('snapshot or profile mismatch')
        operation = trial.get('operationId')
        metric = OPERATIONS.get(operation)
        if metric is None:
            other.add(str(operation))
            continue
        mode = trial.get('cacheMode')
        if mode not in ('cold', 'warm'):
            raise ValueError('cache mode is unknown')
        if mode not in conditions:
            raise ValueError('cache preparation is not recorded for ' + mode)
        groups.setdefault((metric, mode), []).append(dict(trial, correctness=trial.get('correct') is True))
    records = []
    for (metric, mode), trials in sorted(groups.items()):
        condition = conditions[mode]
        records.append(build_measurement(metric, mode, trials, warmup_count=condition.get('warmupCount'),
                                         cache_clear_method=condition.get('cacheClearMethod'), environment=environment))
    return dict(snapshotId=snapshot, profileId=profile, records=records, otherOperations=sorted(other))
