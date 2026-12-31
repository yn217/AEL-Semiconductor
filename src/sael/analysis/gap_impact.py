"""Candidate downstream work for a specification draft. No execution is inferred."""
from collections import defaultdict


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

    by_kind = getattr(model, 'by_kind', None)
    patterns = ((p['id'], p) for p in by_kind.get('VerificationPattern', ())) if by_kind is not None else records.items()
    for pid, pattern in patterns:
        if pattern.get('kind') != 'VerificationPattern' or not active(pattern):
            continue
        for checkpoint in pattern.get('expected', ()):
            for oid in set(checkpoint.get('obligationRefs', ())) & obligations.keys():
                checkpoints[oid].append((pid, checkpoint['id']))

    links = defaultdict(list)
    traces = ((t['id'], t) for t in by_kind.get('Trace', ())) if by_kind is not None else records.items()
    for tid, trace in traces:
        if (trace.get('kind') != 'Trace' or not active(trace)
                or valid is not None and tid not in valid):
            continue
        source = trace.get('from', {})
        if source.get('id') in owners:
            decision = (reviews.get(tid) or {}).get('decision')
            if decision != 'rejected':
                links[source['id'], source.get('fieldId')].append((trace, decision))

    result = {}
    for oid, ob in sorted(obligations.items()):
        rid = ob['requirementId']
        acceptance = ob.get('acceptanceId')
        # A whole-requirement link does not establish coverage of each acceptance.
        scoped = links.get((rid, acceptance), ()) if acceptance else ()
        rtl = [decision for trace, decision in scoped if trace.get('relation') == 'implemented_by'
               and records.get(trace.get('to', {}).get('id'), {}).get('artifactKind') == 'rtl']
        expected = set(checkpoints[oid])
        approved = set()
        candidates = set()
        for trace, decision in scoped:
            if trace.get('relation') != 'verified_by':
                continue
            target = trace.get('to', {})
            pair = (target.get('id'), target.get('fieldId'))
            matches = {pair} if pair in expected else set()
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
    values_by_requirement = defaultdict(list)
    for oid in obligations:
        state = states.get(oid)
        if state and (state['applicability'] != 'NA' or state['verification'] != 'not_applicable'):
            values_by_requirement[state['requirementId']].append(state[axis])
    result = {}
    for rid in requirements:
        values = values_by_requirement[rid]
        result[rid] = ('approved' if values and all(v == 'approved' for v in values)
                       else 'partial' if 'approved' in values or 'partial' in values
                       else 'candidate_only' if 'candidate_only' in values
                       else 'undetermined' if 'undetermined' in values else 'no_link')
    return result
