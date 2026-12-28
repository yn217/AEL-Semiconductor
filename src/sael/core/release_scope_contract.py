"""docs/100 §8.1 release-scope assessment using the existing M2 policy.

Shape validity, policy coverage, currentness and human approval are separate.
Other stages remain unknown until their own policies are reviewed.
"""
from sael.source.model_loader import check_release_scope, M2_SPEC_TO_DEV_TASK, is_mvp_must
import argparse
import json
import re
from pathlib import Path
from .release_gate import (M2_REQUIREMENTS, M2_ACCEPTANCE, M2_DEV_TASKS, m2_policy_digest,
                           scope_digest, identified_human_approval)


def assess_scope(scope, *, current_commit=None, approvals=None):
    """Assess a candidate without treating a defined scope as release approval."""
    status, diagnostics = check_release_scope(scope)
    result = dict(status=status, diagnostics=list(diagnostics), approvalStatus='unknown',
                  baselineStatus='unknown', scopeDigest=None, specToDevTask={})
    if status == 'invalid':
        return result
    result['scopeDigest'] = scope_digest(scope)
    if isinstance(current_commit, str) and re.fullmatch(r'[a-f0-9]{40}', current_commit):
        result['baselineStatus'] = 'current' if current_commit == scope['baselineCommit'] else 'stale'
    if status == 'unknown':
        return result
    result['specToDevTask'] = dict(M2_SPEC_TO_DEV_TASK)
    if scope['policyDigest'] != m2_policy_digest():
        result['diagnostics'].append(dict(code='M2_POLICY_MISMATCH', path='policyDigest'))
    for field, required in (('requirementIds', M2_REQUIREMENTS), ('acceptanceIds', M2_ACCEPTANCE),
                            ('devTaskIds', M2_DEV_TASKS)):
        for missing in sorted(required - set(scope[field])):
            result['diagnostics'].append(dict(code='M2_SCOPE_ITEM_OMITTED', path=field, id=missing))
    if result['diagnostics']:
        result['status'] = 'invalid'
        return result
    if result['baselineStatus'] == 'stale':
        result['status'] = 'stale'
    ref = scope['approvalRef']
    if ref is None:
        result['approvalStatus'] = 'unapproved'
    else:
        approval = approvals.get(ref) if isinstance(approvals, dict) else None
        if (identified_human_approval(approval) and approval.get('id') == ref
                and approval.get('scopeDigest') == result['scopeDigest']
                and approval.get('baselineCommit') == scope['baselineCommit']):
            result['approvalStatus'] = ('approved' if result['baselineStatus'] == 'current'
                                        else 'stale' if result['baselineStatus'] == 'stale' else 'unknown')
        elif approval is not None:
            result['approvalStatus'] = 'unverified'
    return result


def mvp_requirement(item):
    """Only the explicit MVP MUST designation counts; P0 is a different axis."""
    return is_mvp_must(item)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Assess a release scope candidate (no release approval).')
    parser.add_argument('scope', type=Path)
    parser.add_argument('--current-commit')
    parser.add_argument('--approvals', type=Path)
    args = parser.parse_args(argv)
    try:
        scope = json.loads(args.scope.read_text(encoding='utf8'))
        approvals = json.loads(args.approvals.read_text(encoding='utf8')) if args.approvals else None
        result = assess_scope(scope, current_commit=args.current_commit, approvals=approvals)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['status'] == 'defined' else 1 if result['status'] == 'invalid' else 2


if __name__ == '__main__':
    raise SystemExit(main())
