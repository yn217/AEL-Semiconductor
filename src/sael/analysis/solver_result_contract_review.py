"""Candidate §8.2 result projection over the existing solver task contract."""
from copy import deepcopy

from .solver_reachability import validate_task, STATUSES, SCOPES, ASSUMPTION_STATUSES


def review_solver_result(task, result):
    """Validate a solver report before display. This never verifies a proof."""
    problems = list(validate_task(task))
    if not isinstance(result, dict):
        return dict(valid=False, problems=problems + ['Result must be an object'])
    for key in ('taskId', 'status', 'scope', 'assumptionStatus', 'diagnostics', 'elapsedMs',
                'inputDigest', 'solverVersion'):
        if key not in result:
            problems.append(f'Missing {key}')
    if not isinstance(task, dict) or result.get('taskId') != task.get('id'):
        problems.append('Task identity differs')
    if isinstance(task, dict):
        for key in ('snapshotId', 'profileId'):
            if key in result and result[key] != task.get(key):
                problems.append(f'{key} differs')
    if result.get('status') not in STATUSES or result.get('scope') not in SCOPES:
        problems.append('Unknown status or scope')
    if result.get('scope') == 'unbounded':
        problems.append('Unbounded proof is unavailable in initial M3')
    if result.get('assumptionStatus') not in ASSUMPTION_STATUSES:
        problems.append('Unknown assumption status')
    if result.get('status') == 'sat' and result.get('assumptionStatus') != 'consistent':
        problems.append('SAT requires consistent assumptions')
    if not isinstance(result.get('diagnostics'), list):
        problems.append('Diagnostics must be a list')
    if type(result.get('elapsedMs')) is not int or result['elapsedMs'] < 0:
        problems.append('Elapsed time must be a non-negative integer')
    for key in ('inputDigest', 'solverVersion'):
        if not isinstance(result.get(key), str) or not result[key]:
            problems.append(f'{key} must be present')
    witness = result.get('witness')
    if result.get('status') == 'sat':
        if not isinstance(witness, list) or not witness:
            problems.append('SAT witness required')
        else:
            seen = set()
            for row in witness:
                if (not isinstance(row, dict) or not isinstance(row.get('variableId'), str) or
                    not row['variableId'] or not row.get('type') or 'value' not in row or
                    type(row.get('time')) is not int or row['time'] < 0):
                    problems.append('Invalid witness row')
                    continue
                key = (row['variableId'], row['time'])
                if key in seen:
                    problems.append('Duplicate witness variable and time')
                seen.add(key)
                if isinstance(task, dict) and type(task.get('bound')) is int and row['time'] > task['bound']:
                    problems.append('Witness exceeds task bound')
    elif witness:
        problems.append('Non-SAT result cannot carry a SAT witness')
    return dict(valid=not problems, problems=problems,
                report=deepcopy(result) if not problems else None,
                proofVerification='not_performed', executionEvidence=False)
