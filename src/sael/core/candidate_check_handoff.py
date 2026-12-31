"""EXT-138 handoff from an untrusted edit proposal to the existing isolated gate.

The caller supplies the pinned, independently controlled contract and policy.
The proposal cannot choose its scope, required checks, runner or review state.
"""
from hashlib import sha256
import json
from pathlib import Path

from sael.analysis import change_scope
from sael.core import ai_change_gate


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                             ensure_ascii=True).encode()).hexdigest()


class TrustedHandoff(dict):
    """Host-side handoff. Serialized candidate data cannot be used as a handoff.

    The host must construct this from its independently controlled policy and
    scope. This type is an in-process boundary, not an authentication token.
    """


def prepare_handoff(project, scope_manifest, policy, *, current_base):
    """Pin a trusted pre-edit scope and required checks. Store this outside AI output."""
    if not isinstance(policy, dict) or not isinstance(policy.get('checks'), list):
        raise ValueError('Trusted check policy required')
    checks = policy['checks']
    if (not checks or any(not isinstance(c, dict) or not isinstance(c.get('id'), str) or not c['id'] or
            type(c.get('required')) is not bool for c in checks) or
            len({c['id'] for c in checks}) != len(checks) or not any(c['required'] for c in checks)):
        raise ValueError('Distinct typed checks required')
    protected = policy.get('protectedPaths')
    if not isinstance(protected, list):
        raise ValueError('Protected paths must be explicit')
    protected = [change_scope.normalize_path(p) for p in protected]
    verified = change_scope.verify_inputs(scope_manifest, project, current_base)
    if verified['status'] != 'verified':
        return dict(status='blocked', reason='scope_' + verified['status'], details=verified)
    body = dict(scope=scope_manifest, policy=policy, baseCommit=current_base,
                projectIdentity=_digest(str(Path(project).resolve())),
                baseTreeDigest=ai_change_gate.tree_digest(ai_change_gate.tree_digests(project)),
                protectedPaths=protected)
    return TrustedHandoff(status='ready', binding=body, bindingDigest=_digest(body))


def check_handoff(project, proposal, handoff, *, current_base, timeout=120):
    """Check only the proposed diff in a temporary copy. Never apply or approve it."""
    out = dict(status='blocked', checks=[], eligible=False, applied=False)
    if (not isinstance(handoff, TrustedHandoff) or handoff.get('status') != 'ready' or
            not isinstance(handoff.get('binding'), dict) or _digest(handoff['binding']) != handoff.get('bindingDigest')):
        return dict(out, reason='invalid_handoff')
    bound = handoff['binding']
    if bound.get('projectIdentity') != _digest(str(Path(project).resolve())):
        return dict(out, status='stale', reason='project_changed')
    if current_base != bound['baseCommit']:
        return dict(out, status='stale', reason='base_changed')
    verified = change_scope.verify_inputs(bound['scope'], project, current_base)
    if verified['status'] != 'verified':
        return dict(out, status='stale', reason='scope_inputs_changed', details=verified)
    if ai_change_gate.tree_digest(ai_change_gate.tree_digests(project)) != bound['baseTreeDigest']:
        return dict(out, status='stale', reason='base_tree_changed')
    if not isinstance(proposal, dict) or set(proposal) != {'changes'} or not isinstance(proposal['changes'], list):
        return dict(out, reason='invalid_proposal')
    targets = {t['path'] for t in bound['scope']['targets']}
    paths = set()
    for change in proposal['changes']:
        if (not isinstance(change, dict) or change.get('op') not in ('write', 'delete') or
                set(change) - {'path', 'op', 'content'}):
            return dict(out, reason='unsupported_change')
        try:
            path = change_scope.normalize_path(change.get('path'))
        except ValueError:
            return dict(out, reason='invalid_path')
        if path != change.get('path') or path in paths:
            return dict(out, reason='duplicate_or_noncanonical_path')
        if path not in targets or any(path.casefold() == p.casefold() or path.casefold().startswith(p.casefold() + '/')
                                      for p in bound['protectedPaths']):
            return dict(out, reason='outside_scope_or_protected', path=path)
        paths.add(path)
    checks = bound['policy']['checks']
    out['checks'] = [dict(id=c['id'], required=c['required'], status='not_run') for c in checks]
    try:
        result = ai_change_gate.gate_candidate(project, dict(changes=proposal['changes'],
            allowedPaths=sorted(targets), baseTreeDigest=bound['baseTreeDigest']), timeout=timeout)
    except (ValueError, OSError) as exc:
        return dict(out, reason='candidate_unavailable', detail=str(exc))
    out.update(gate=result, candidateTreeDigest=result.get('candidateTreeDigest'),
               bindingDigest=handoff['bindingDigest'])
    if result.get('sourceModified') or result.get('status') == 'stale':
        return dict(out, status='stale', reason='source_changed')
    if result.get('status') == 'no_change':
        return dict(out, status='no_change')
    check = result.get('check') or {}
    for item in out['checks']:
        if item['id'] == 'sael-check' and check.get('checkId') == 'sael-check':
            item.update(status=check.get('status', 'unknown'), runnerVersion=check.get('checkerVersion'),
                        candidateTreeDigest=result.get('candidateTreeDigest'))
        else:
            item['reason'] = 'runner_not_registered_or_not_run'
    if result.get('status') == 'blocked' or any(c['status'] == 'fail' for c in out['checks']):
        return dict(out, status='blocked')
    if (result.get('status') != 'needs_review' or not any(c['required'] for c in out['checks']) or
            any(c['required'] and c['status'] != 'pass' for c in out['checks'])):
        return dict(out, status='incomplete')
    return dict(out, status='needs_review')
