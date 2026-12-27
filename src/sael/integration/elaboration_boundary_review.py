"""Candidate §8.1 checks for results from the existing elaboration adapter."""
from . import elaboration_adapter as adapter


def review_adapter_result(profile, snapshot, capabilities, result):
    """Check a supplied result against the fixed profile and parser identity.

    No parser is invoked and no L1 result is promoted to L3.
    """
    problems = []
    try:
        if not isinstance(capabilities, dict) or not isinstance(result, dict):
            raise ValueError('Capabilities and result must be objects')
        if not isinstance(capabilities.get('stages'), list) or not isinstance(capabilities.get('levels'), list):
            raise ValueError('Capability stages and levels must be lists')
        normalized = adapter.normalize_profile(dict(profile, toolExecutable=capabilities.get('toolExecutable'),
                                                     toolVersion=capabilities.get('toolVersion')))
        digest = adapter.input_digest(normalized, snapshot)
    except (ValueError, KeyError, TypeError) as exc:
        return dict(valid=False, problems=[str(exc)], quality='unknown')
    for field in adapter.RESULT_FIELDS:
        if field not in result:
            problems.append('Missing result field ' + field)
    if result.get('stage') not in adapter.STAGES or result.get('stage') not in capabilities.get('stages', []):
        problems.append('Stage not supported by adapter')
    quality = result.get('quality')
    if quality != 'unknown' and quality not in capabilities.get('levels', []):
        problems.append('Quality not supported by adapter')
    if result.get('stage') == 'parse' and quality not in ('L1', 'unknown'):
        problems.append('Parse cannot establish elaboration quality')
    for field, expected in (('profileId', normalized['id']), ('toolVersion', normalized['toolVersion']),
                            ('inputDigest', digest)):
        if result.get(field) != expected:
            problems.append(field + ' differs from fixed input')
    scopes = {u['id'] for u in normalized['compilationUnits']} if quality == 'L1' else None
    for field, allowed in (('coveredFiles', set(snapshot)), ('coveredScopes', scopes)):
        values = result.get(field)
        if not isinstance(values, list) or any(not isinstance(v, str) or not v or
                                                (allowed is not None and v not in allowed) for v in values):
            problems.append(field + ' contains unrecognized references')
    if not isinstance(result.get('diagnostics'), list):
        problems.append('Diagnostics must be a list')
    return dict(valid=not problems, problems=problems, quality=quality if not problems else 'unknown')
