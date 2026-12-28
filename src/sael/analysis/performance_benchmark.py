"""Qualification of docs/96 P0 results against a pinned benchmark profile.

Measurement records remain inspectable even when the environment, fixture,
scope, or independent oracle cannot qualify them for a P0 verdict.
"""
from .performance_scale import METRICS, REQUIRED_TRIALS, build_measurement, compare_reference

P0 = {
    'initial_display': (None, 1500),
    'selection': ('warm', 150),
    'open': ('cold', 500),
}
BASE_FIXTURE = dict(requirements=10_000, links=50_000, rtlLines=1_000_000)
IDENTITY = ('snapshotId', 'profileId', 'fixtureDigest', 'buildDigest')
OPERATIONS = dict(initial_display='initial_display', selection='selection_highlight', open='open_10k_file')


def assess_p0(profile, records):
    """Assess only fully qualified, independently evidenced 30-trial conditions.

    Profile contains identity fields, fixtureCounts, environment, oracleRef,
    reproductionRef and evidenceRef. Records carry the same identity and
    environment. This function does not run benchmarks or verify external refs.
    """
    if not isinstance(profile, dict) or not isinstance(records, list):
        raise ValueError('profile and records are required')
    issues = []
    for key in (*IDENTITY, 'oracleRef', 'reproductionRef', 'evidenceRef'):
        if not isinstance(profile.get(key), str) or not profile[key].strip():
            issues.append(key + '_unknown')
    if profile.get('fixtureCounts') != BASE_FIXTURE:
        issues.append('reference_fixture_unconfirmed')
    environment = profile.get('environment')
    if not isinstance(environment, dict):
        environment = {}
    reference = compare_reference(environment)
    if not reference['matchesReference']:
        issues.extend(reference['differences'])
    if environment.get('buildDigest') != profile.get('buildDigest'):
        issues.append('environment_build_mismatch')
    conditions = {}
    for record in records:
        if not isinstance(record, dict):
            raise ValueError('record must be an object')
        key = (record.get('metric'), record.get('mode'))
        if key in conditions:
            raise ValueError('duplicate measurement condition')
        conditions[key] = record
    results = {}
    for metric, (mode, goal) in P0.items():
        matching = [r for (m, cache), r in conditions.items() if m == metric and (mode is None or cache == mode)]
        reasons = list(issues)
        if len(matching) != 1:
            reasons.append('condition_missing' if not matching else 'condition_ambiguous')
        summary = None
        if len(matching) == 1:
            record = matching[0]
            for key in IDENTITY:
                if not profile.get(key) or record.get(key) != profile[key]:
                    reasons.append(key + '_mismatch')
            if record.get('environment') != environment:
                reasons.append('environment_mismatch')
            if (record.get('startEvent'), record.get('endEvent')) != METRICS[metric]:
                reasons.append('measurement_boundary_mismatch')
            try:
                if any(not isinstance(t, dict) or t.get('operationId') != OPERATIONS[metric]
                       for t in record['rawTrials']):
                    reasons.append('operation_mismatch')
                rebuilt = build_measurement(metric, record['mode'], record['rawTrials'],
                                            warmup_count=record['warmupCount'],
                                            cache_clear_method=record['cacheClearMethod'],
                                            required_count=REQUIRED_TRIALS, goal_ms=goal)
                for key in IDENTITY:
                    if rebuilt.get(key) != profile.get(key):
                        reasons.append(key + '_trial_mismatch')
                summary = rebuilt['summary']
                if summary['verdict'] not in ('pass', 'fail'):
                    reasons.append('trials_incomplete')
            except (KeyError, TypeError, ValueError):
                reasons.append('invalid_measurement')
        verdict = 'unknown' if reasons or summary is None else summary['verdict']
        results[metric] = dict(verdict=verdict, goalMs=goal, reasons=sorted(set(reasons)), summary=summary)
    verdicts = [r['verdict'] for r in results.values()]
    verdict = 'fail' if 'fail' in verdicts else 'pass' if all(v == 'pass' for v in verdicts) else 'unknown'
    return dict(verdict=verdict, operations=results, referenceEnvironment=reference)
