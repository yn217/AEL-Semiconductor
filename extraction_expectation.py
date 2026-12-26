"""Requirement-extraction coverage over an expected obligation set (GUI-009 section 2, 4, EX05, EX12).

E = expected obligations, V = validly processed, A = approved, X = approved exclusion. Processing rate is |E&V|/|E|,
approval rate |E&A|/|E|, unprocessed E-V, completion remainder E-(A|X). X never shrinks E. AI output counts are never
a denominator. A processed or approved rate is not proof of specification completeness. No I/O, no AI call.
"""
DENOMINATOR_STATES = ('FIXED', 'PROVISIONAL', 'UNKNOWN', 'SUPERSEDED')
SOURCE_STATES = ('UNPARSED', 'PERSPECTIVE_UNPROCESSED', 'NO_REQUIREMENT_CANDIDATE', 'NOT_APPLICABLE_CANDIDATE',
                 'HAS_REQUIREMENT', 'EVIDENCE_INSUFFICIENT', 'CONFLICT', 'FAILED', 'STALE')
PROCESSED_STATES = ('NO_REQUIREMENT_CANDIDATE', 'NOT_APPLICABLE_CANDIDATE', 'HAS_REQUIREMENT', 'EVIDENCE_INSUFFICIENT',
                    'CONFLICT')


def _rate(numerator, denominator, state):
    usable = state != 'UNKNOWN' and denominator > 0
    return dict(numerator=numerator, denominator=denominator, state=state,
                percent=round(100 * numerator / denominator, 2) if usable else None,
                provisional=state != 'FIXED',
                complete=usable and state == 'FIXED' and numerator == denominator)


def validate(obligations, state):
    if state not in DENOMINATOR_STATES:
        raise ValueError('invalid denominator state')
    if not isinstance(obligations, list):
        raise ValueError('obligations must be a list')
    seen = set()
    for o in obligations:
        if not isinstance(o, dict) or not isinstance(o.get('id'), str) or not o['id'] or o['id'] in seen:
            raise ValueError('each obligation needs a unique id')
        seen.add(o['id'])
        if o.get('sourceState') not in SOURCE_STATES:
            raise ValueError('invalid sourceState: ' + o['id'])
        if not o.get('chapter') or not o.get('perspective'):
            raise ValueError('chapter and perspective required: ' + o['id'])
    return obligations


def _flags(o):
    valid = o['sourceState'] in PROCESSED_STATES
    return valid, valid and o.get('approved') is True, valid and o.get('excludedApproved') is True


def summarize(obligations, state='PROVISIONAL'):
    validate(obligations, state)
    total = len(obligations)
    processed, approved, resolved, unprocessed, remaining = [], [], [], [], []
    by_state = dict.fromkeys(SOURCE_STATES, 0)
    for o in obligations:
        v, a, x = _flags(o)
        by_state[o['sourceState']] += 1
        (processed if v else unprocessed).append(o['id'])
        if a:
            approved.append(o['id'])
        if a or x:
            resolved.append(o['id'])
        else:
            remaining.append(o['id'])
    return dict(denominatorState=state,
                processing=_rate(len(processed), total, state),
                approval=_rate(len(approved), total, state),
                excluded=sum(_flags(o)[2] for o in obligations),
                bySourceState=by_state, unprocessedIds=sorted(unprocessed), remainingIds=sorted(remaining),
                resolved=_rate(len(resolved), total, state), semanticCoverageProven=False)


def matrix(obligations, state='PROVISIONAL', chapter=None, perspective=None, only_unprocessed=False, cursor=0, limit=50):
    """Chapter x perspective cells aggregated here, paged by cursor; the full obligation list is never returned."""
    validate(obligations, state)
    if type(cursor) is not int or cursor < 0 or type(limit) is not int or not 0 < limit <= 500:
        raise ValueError('invalid cursor or limit')
    cells = {}
    for o in obligations:
        if chapter is not None and o['chapter'] != chapter or perspective is not None and o['perspective'] != perspective:
            continue
        cell = cells.setdefault((o['chapter'], o['perspective']), dict(chapter=o['chapter'], perspective=o['perspective'],
                                                                       expected=0, processed=0, unprocessed=0))
        cell['expected'] += 1
        cell['processed' if o['sourceState'] in PROCESSED_STATES else 'unprocessed'] += 1
    rows = [c for _, c in sorted(cells.items()) if not only_unprocessed or c['unprocessed']]
    page = rows[cursor:cursor + limit]
    return dict(cells=page, total=len(rows), nextCursor=cursor + limit if cursor + limit < len(rows) else None,
                denominatorState=state)


def reinjection_check(parent_ids, children):
    """Child task sets must exactly partition the parent remainder; overlap or gaps block re-submission."""
    parent = set(parent_ids)
    seen, duplicated = set(), set()
    for child in children:
        for i in child:
            (duplicated if i in seen else seen).add(i)
    return dict(ok=seen == parent and not duplicated, missing=sorted(parent - seen), extra=sorted(seen - parent),
                duplicated=sorted(duplicated))


def apply_result(obligations, validated_ids, state_by_id):
    """Only ids accepted by validation move to a processed state; everything else is left unchanged."""
    allowed, out = set(validated_ids), []
    for o in obligations:
        if o['id'] in allowed:
            new = state_by_id.get(o['id'])
            if new not in PROCESSED_STATES:
                raise ValueError('not a processed state: ' + o['id'])
            o = dict(o, sourceState=new, approved=False, excludedApproved=False)
        out.append(o)
    return out
