"""Candidate downstream work for a specification draft. No execution is inferred."""


def obligation_work(model, standing):
    """Resolve explicit checkpoint/obligation references and scoped trace approvals."""
    records = getattr(model, 'records', {}) or {}
    profile = getattr(model, 'profile', None)
    reviews = getattr(model, 'reviews', {}) or {}
    valid = getattr(model, 'valid_traces', None)
    obligations = {key: records[key] for key in standing['obligations'] if key in records}
    if not obligations:
        return {}
    owners = {ob['requirementId'] for ob in obligations.values()}
    checkpoints = {key: [] for key in obligations}

    def active(record):
        return (record.get('lifecycle') != 'deprecated'
                and (not profile or profile in record.get('profiles', [profile]))
                and (not profile or profile in record.get('scope', [profile])))

    for pid, pattern in records.items():
        if pattern.get('kind') != 'VerificationPattern' or not active(pattern):
            continue
        for checkpoint in pattern.get('expected', ()):
            for oid in set(checkpoint.get('obligationRefs', ())) & obligations.keys():
                checkpoints[oid].append((pid, checkpoint['id']))

    links = {rid: [] for rid in owners}
    for tid, trace in records.items():
        if (trace.get('kind') != 'Trace' or not active(trace)
                or valid is not None and tid not in valid):
            continue
        source = trace.get('from', {})
        if source.get('id') in owners:
            decision = (reviews.get(tid) or {}).get('decision')
            if decision != 'rejected':
                links[source['id']].append((trace, decision))

    result = {}
    for oid, ob in sorted(obligations.items()):
        rid = ob['requirementId']
        acceptance = ob.get('acceptanceId')
        # A whole-requirement link does not establish coverage of each acceptance.
        scoped = [(trace, decision) for trace, decision in links[rid]
                  if acceptance and trace.get('from', {}).get('fieldId') == acceptance]
        rtl = [decision for trace, decision in scoped if trace.get('relation') == 'implemented_by'
               and records.get(trace.get('to', {}).get('id'), {}).get('artifactKind') == 'rtl']
        expected = sorted(set(checkpoints[oid]))
        approved = set()
        candidates = set()
        for trace, decision in scoped:
            if trace.get('relation') != 'verified_by':
                continue
            target = trace.get('to', {})
            matches = {(pid, cp) for pid, cp in expected
                       if target.get('id') == pid and target.get('fieldId') == cp}
            (approved if decision == 'approved' else candidates).update(matches)
        verification_links = ('approved' if expected and len(approved) == len(expected) else
                              'partial' if approved else 'candidate_only' if candidates else 'no_link')
        applicability = ob.get('applicability', 'undecided')
        review = reviews.get(oid) or {}
        approved_na = (applicability == 'NA' and review.get('decision') == 'approved'
                       and bool(ob.get('reviewId')) and ob['reviewId'] == review.get('id'))
        verification = ('not_applicable' if approved_na else 'undetermined'
                        if applicability != 'applicable' else verification_links)
        result[oid] = dict(requirementId=rid, patternIds=sorted({pid for pid, _ in expected}),
                           rtl='approved' if 'approved' in rtl else 'candidate_only' if rtl else 'no_link',
                           applicability=applicability, verification=verification,
                           verificationLinks=verification_links, execution='not_assessed')
    return result


def requirement_work(requirements, obligations, states, axis):
    """Summarize every applicable obligation, without treating a broad link as completion."""
    result = {}
    for rid in requirements:
        rows = [states[oid] for oid in obligations if oid in states and states[oid]['requirementId'] == rid]
        values = [r[axis] for r in rows if r['applicability'] != 'NA' or r['verification'] != 'not_applicable']
        result[rid] = ('approved' if values and all(v == 'approved' for v in values)
                       else 'partial' if 'approved' in values or 'partial' in values
                       else 'candidate_only' if 'candidate_only' in values
                       else 'undetermined' if 'undetermined' in values else 'no_link')
    return result
