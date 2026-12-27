"""Read-only hardware obligation → pattern → execution evidence projection."""
import re


def verification_trace(obligations, patterns, runs, snapshot, profile):
    """Keep missing links and stale runs visible; never infer a passing test.

    Patterns name obligationRefs. Runs name patternId, snapshot, profile,
    result and evidenceDigest. Only explicit current evidence can be current.
    """
    def index(rows):
        out = {}
        for row in rows:
            key = row.get('id')
            if not isinstance(key, str) or not key or key in out:
                raise ValueError('invalid or duplicate verification ID')
            out[key] = row
        return out
    obs, pats = index(obligations), index(patterns)
    links = {key: [] for key in obs}
    for key, pattern in pats.items():
        for ref in set(pattern.get('obligationRefs', [])):
            if ref not in obs:
                raise ValueError('unknown obligation: ' + str(ref))
            links[ref].append(key)
    executions = {key: [] for key in pats}
    for run in runs:
        key = run.get('patternId')
        if key not in pats:
            raise ValueError('unknown pattern: ' + str(key))
        digest = run.get('evidenceDigest')
        current = bool(snapshot and profile and run.get('snapshot') == snapshot and run.get('profile') == profile)
        state = ('stale' if not current else run.get('result', 'unknown')
                 if isinstance(digest, str) and re.fullmatch(r'[a-f0-9]{64}', digest) else 'unknown')
        if state not in ('pass', 'fail', 'stale', 'unknown', 'blocked', 'not_run'):
            state = 'unknown'
        executions[key].append(dict(runId=run.get('id'), state=state, evidenceDigest=digest))
    return [dict(obligationId=key, patterns=[dict(id=p, runs=executions[p]) for p in sorted(links[key])],
                 status='linked' if links[key] else 'unlinked') for key in sorted(obs)]


def trace_payload(verification, snapshot, profile):
    if verification is None:
        return None
    return verification_trace(verification['obligations'], verification['patterns'], verification['runs'], snapshot, profile)
