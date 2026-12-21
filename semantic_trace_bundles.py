"""Evaluate structural role coverage of one STR candidate bundle.

Requirements and alternative role sets are supplied by the caller. Coverage
describes available candidates only; it never grants review or functional PASS.
"""

CONTEXT = ('snapshotId', 'profileId', 'indexDigest')


def role_coverage(alternatives, present):
    """Evaluate explicit (atom ID, role) alternatives against candidate IDs."""
    results = []
    for group in alternatives:
        missing = [dict(atomId=a, role=r) for a, r in group if (a, r) not in present]
        results.append(dict(missing=missing, complete=bool(group) and not missing,
                            candidateIds=[cid for key in group for cid in present.get(key, [])]))
    return dict(complete=any(group['complete'] for group in results), alternatives=results)


def evaluate_bundle(context, alternatives, candidate_ids, candidates, fragments, atoms):
    if any(not isinstance(context.get(k), str) or not context[k] for k in CONTEXT):
        raise ValueError('Incomplete context')
    if not alternatives or any(not group for group in alternatives):
        raise ValueError('Nonempty role alternatives required')
    required = []
    for group in alternatives:
        roles = []
        for target in group:
            if (not isinstance(target, dict) or not isinstance(target.get('atomId'), str)
                    or not target['atomId'] or not isinstance(target.get('role'), str) or not target['role']):
                raise ValueError('Invalid required role')
            roles.append((target['atomId'], target['role']))
        if len(set(roles)) != len(roles):
            raise ValueError('Duplicate required role')
        required.append(roles)
    if any(not isinstance(cid, str) or not cid for cid in candidate_ids) or len(set(candidate_ids)) != len(candidate_ids):
        raise ValueError('Duplicate candidate ID')

    def current(record):
        return isinstance(record, dict) and all(record.get(k) == context[k] for k in CONTEXT)

    def current_fragment(fragment, fid):
        if not current(fragment) or fragment.get('fragmentId') != fid:
            return False
        spans = fragment.get('originalSpans')
        return (isinstance(spans, list) and bool(spans) and all(
            isinstance(span, dict) and span.get('snapshotId') == context['snapshotId']
            and span.get('artifactId') == fragment.get('artifactId')
            and isinstance(span.get('artifactId'), str) and bool(span['artifactId'])
            and type(span.get('byteStart')) is int and type(span.get('byteEnd')) is int
            and 0 <= span['byteStart'] < span['byteEnd'] for span in spans))

    present, rejected = {}, []
    for cid in candidate_ids:
        candidate = candidates.get(cid)
        reason = None
        if not current(candidate) or candidate.get('candidateId') != cid:
            reason = 'missing_or_stale_candidate'
        else:
            atom = atoms.get(candidate.get('atomId'))
            ids = candidate.get('fragmentIds')
            if (not current(atom) or atom.get('atomId') != candidate.get('atomId')
                    or atom.get('role') != candidate.get('role')):
                reason = 'missing_or_mismatched_atom'
            elif (not isinstance(ids, list) or not ids or any(not isinstance(fid, str) or not fid for fid in ids)
                  or len(set(ids)) != len(ids)):
                reason = 'invalid_fragment_refs'
            elif any(not current_fragment(fragments.get(fid), fid) for fid in ids):
                reason = 'missing_or_stale_fragment'
            elif candidate.get('contradictions'):
                reason = 'contradiction'
        if reason:
            rejected.append(dict(candidateId=cid, reason=reason))
        else:
            key = (candidate['atomId'], candidate['role'])
            present.setdefault(key, []).append(cid)

    return dict(**role_coverage(required, present), rejected=rejected,
                reviewState='candidate', functionalStatus='not_evaluated')
