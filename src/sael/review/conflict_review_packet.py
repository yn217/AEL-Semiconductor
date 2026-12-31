"""EXT-141 human review packet over the existing append-only ConflictHold.

Relations, when provided, come from a separately trusted deterministic check.
They are bound to the exact input and result digests. This module never approves
or modifies the ledger, and a digest difference is only a conflict candidate.
"""
from copy import deepcopy
from itertools import combinations


def conflict_packet(ledger, target, *, relations=(), max_pairs=10000):
    """Compare all current candidates, retaining stale results and prior approval.

    A relation names left/right, target, inputVersion, resultDigests, status and
    evidenceRefs. Callers must obtain relations from their trusted checker.
    """
    report = deepcopy(ledger.report(target))
    candidates = report['candidates']
    current = sorted(k for k, c in candidates.items() if c['inputVersion'] == report['inputVersion'])
    stale = sorted(set(candidates) - set(current))
    if type(max_pairs) is not int or max_pairs < 0:
        raise ValueError('Invalid comparison budget')
    if len(current) * (len(current) - 1) // 2 > max_pairs:
        return dict(target=target, inputVersion=report['inputVersion'], first=report['first'],
            approved=report['approved'], candidates=candidates, comparisons=[], staleCandidates=stale,
            heldForHuman=sorted(candidates), needsHuman=True, status='incomplete',
            reason='comparison_budget', decision='not_made', authoritative=False)
    checked = {}
    for relation in relations:
        if not isinstance(relation, dict):
            raise ValueError('Invalid comparison evidence')
        a, b = relation.get('left'), relation.get('right')
        if (a not in current or b not in current or a == b or relation.get('target') != target or
                relation.get('inputVersion') != report['inputVersion'] or
                relation.get('status') not in ('compatible', 'incompatible') or
                relation.get('resultDigests') != {a: candidates[a]['resultDigest'], b: candidates[b]['resultDigest']} or
                not isinstance(relation.get('evidenceRefs'), list) or not relation['evidenceRefs'] or
                any(not isinstance(r, str) or not r for r in relation['evidenceRefs'])):
            raise ValueError('Comparison evidence is stale or unbound')
        key = tuple(sorted((a, b)))
        if key in checked:
            raise ValueError('Duplicate comparison evidence')
        if candidates[a]['resultDigest'] == candidates[b]['resultDigest'] and relation['status'] != 'compatible':
            raise ValueError('Contradictory comparison evidence')
        checked[key] = deepcopy(relation)

    pairs, held = [], set(stale)
    for a, b in combinations(current, 2):
        relation = checked.get((a, b))
        same = candidates[a]['resultDigest'] == candidates[b]['resultDigest']
        status = relation['status'] if relation else 'compatible' if same else 'conflict_candidate'
        basis = 'checked_relation' if relation else 'identical_result' if same else 'different_result_digest'
        pairs.append(dict(left=a, right=b, classification=status, basis=basis,
                          evidenceRefs=relation['evidenceRefs'] if relation else []))
        if status in ('incompatible', 'conflict_candidate'):
            # Preserve every competing candidate for adjudication, including
            # the first or previously approved one. Approval remains unchanged.
            held.update((a, b))
    return dict(target=target, inputVersion=report['inputVersion'], first=report['first'],
        approved=report['approved'], candidates=candidates, comparisons=pairs,
        staleCandidates=stale, heldForHuman=sorted(held), needsHuman=bool(held), status='review_ready',
        decision='not_made', authoritative=False)
