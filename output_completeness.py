"""Structural completeness check of AI output records (SEC-012).

Raw output is JSON Lines: one obligation record per line. Termination markers
and provider finish reasons are auxiliary and never prove completeness.
"""
import json
from collections import Counter

CHECKER_VERSION = 'sec012-structural-1'
KEY_FIELDS = ('sourceOccurrenceId', 'perspectiveId', 'version', 'passId')
TRUNCATING_REASONS = {'length', 'max_tokens', 'cancel', 'canceled', 'error'}
NEGATIVE_RESULTS = {'NO_REQUIREMENT', 'NOT_APPLICABLE'}


def obligation_key(record):
    return tuple(record.get(f) for f in KEY_FIELDS)


def _diag(kind, certainty, key, reason, action, **extra):
    return {'kind': kind, 'certainty': certainty, 'obligationKey': list(key) if key else None,
            'evidence': {'reason': reason, **extra}, 'action': action,
            'resolutionState': 'OPEN'}


def _valid_record(rec, scope):
    if not isinstance(rec, dict):
        return 'NOT_OBJECT'
    for f in KEY_FIELDS:
        if not isinstance(rec.get(f), str) or not rec[f]:
            return 'MISSING_' + f
    for f in ('taskId', 'attemptId'):
        if rec.get(f) != scope[f]:
            return 'SCOPE_MISMATCH_' + f
    result = rec.get('result')
    if result in NEGATIVE_RESULTS:
        if not rec.get('reason') or not rec.get('scope'):
            return 'NEGATIVE_WITHOUT_REASON'
    elif result == 'REQUIREMENTS':
        reqs = rec.get('requirements')
        if not isinstance(reqs, list) or not reqs:
            return 'EMPTY_REQUIREMENTS'
    elif result != 'UNCERTAIN':
        return 'UNKNOWN_RESULT'
    if result != 'UNCERTAIN' and not rec.get('evidence'):
        return 'MISSING_EVIDENCE'
    return None


def check_output(manifest, raw_output, finish=None):
    """finish: provider info dict, or None when it could not be obtained."""
    diagnostics, accepted, quarantined = [], {}, []
    scope = {'taskId': manifest['taskId'], 'attemptId': manifest['attemptId']}
    expected = {tuple(e.get(f) for f in KEY_FIELDS) for e in manifest['expected']}
    reason = (finish or {}).get('finishReason')
    if reason is None:
        termination = 'UNKNOWN'
        diagnostics.append(_diag('TRN-001', 'UNKNOWN', None, 'FINISH_REASON_UNAVAILABLE', 'NONE'))
    elif reason in TRUNCATING_REASONS:
        termination = 'TRUNCATED'
        diagnostics.append(_diag('TRN-001', 'CONFIRMED_STRUCTURAL', None, 'FINISH_' + reason.upper(),
                                 'REQUEUE', finishReason=reason))
    else:
        termination = 'NORMAL'

    text = raw_output if isinstance(raw_output, str) else ''
    records = []
    for no, line in enumerate(text.split('\n'), 1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            quarantined.append({'line': no, 'reason': 'SYNTAX'})
            diagnostics.append(_diag('TRN-002', 'CONFIRMED_STRUCTURAL', None, 'BROKEN_RECORD',
                                     'REQUEUE', line=no))
            continue
        problem = _valid_record(rec, scope)
        if problem:
            quarantined.append({'line': no, 'reason': problem})
            kind = {'NEGATIVE_WITHOUT_REASON': 'TRN-010', 'MISSING_EVIDENCE': 'TRN-009'}.get(problem, 'TRN-002')
            key = obligation_key(rec) if isinstance(rec, dict) else None
            diagnostics.append(_diag(kind, 'CONFIRMED_STRUCTURAL', key, problem, 'REQUEUE', line=no))
            continue
        records.append(rec)

    counts = Counter(obligation_key(r) for r in records)
    conflicted = set()
    for key, n in counts.items():
        if n > 1:
            conflicted.add(key)
            diagnostics.append(_diag('TRN-003', 'CONFIRMED_STRUCTURAL', key, 'DUPLICATE_RECORD',
                                     'REVIEW', multiplicity=n))
    unexpected = set()
    for rec in records:
        key = obligation_key(rec)
        if key not in expected:
            if key not in unexpected:
                diagnostics.append(_diag('TRN-003', 'CONFIRMED_STRUCTURAL', key, 'UNEXPECTED_KEY', 'DISCARD'))
            unexpected.add(key)
        elif key not in conflicted:
            accepted[key] = rec

    missing = expected - set(counts)
    for key in sorted(missing):
        diagnostics.append(_diag('TRN-004', 'CONFIRMED_STRUCTURAL', key, 'MISSING_RECORD', 'REQUEUE'))
    remaining = expected - set(accepted)
    if (finish or {}).get('completionMarker') and remaining:
        diagnostics.append(_diag('TRN-011', 'CONFIRMED_STRUCTURAL', None, 'MARKER_WITH_REMAINING',
                                 'REVIEW', remaining=len(remaining)))
    for i, d in enumerate(diagnostics, 1):
        d.update(diagnosticId='DIAG-%03d' % i, **scope)
    return {
        'checkerVersion': CHECKER_VERSION, 'termination': termination,
        'expectedCount': len(expected), 'returnedRecordCount': len(records),
        'acceptedKeys': sorted(accepted), 'missingKeys': sorted(missing),
        'unexpectedKeys': sorted(unexpected), 'conflictedKeys': sorted(conflicted),
        'remainingKeys': sorted(remaining), 'quarantined': quarantined,
        'complete': not remaining and not quarantined and not unexpected
                    and termination == 'NORMAL',
        'diagnostics': diagnostics,
    }


def safe_check_output(manifest, raw_output, finish=None):
    try:
        return check_output(manifest, raw_output, finish)
    except Exception as exc:
        return {'checkerVersion': CHECKER_VERSION, 'termination': 'UNKNOWN', 'complete': False,
                'status': 'BLOCKED', 'error': type(exc).__name__, 'diagnostics': []}
