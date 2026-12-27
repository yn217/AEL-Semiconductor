"""STR-07 ranked span metrics. Inputs are supplied by a separate search runner.

Each alternative is a complete list of required role/span records. Candidates
carry profileId, role, artifact, scope, kind, byteStart and byteEnd. Digests and
source validity must be checked by the fixture loader before scoring.
"""

from collections import Counter

KS = (1, 5, 10, 20)
IDENTITY = ('profileId', 'role', 'artifact', 'scope', 'kind')


def _validate(span):
    if (not isinstance(span, dict)
            or any(not isinstance(span.get(k), str) or not span[k] for k in IDENTITY)
            or type(span.get('byteStart')) is not int or type(span.get('byteEnd')) is not int
            or not 0 <= span['byteStart'] < span['byteEnd']):
        raise ValueError('Invalid span')


def matches(candidate, gold, *, approximate=False):
    _validate(candidate)
    _validate(gold)
    if any(candidate[k] != gold[k] for k in IDENTITY):
        return False
    a, b = candidate['byteStart'], candidate['byteEnd']
    c, d = gold['byteStart'], gold['byteEnd']
    if not approximate:
        return (a, b) == (c, d)
    intersection = max(0, min(b, d) - max(a, c))
    return intersection * 5 >= ((b-a) + (d-c) - intersection) * 4


def _matched_count(candidates, alternative, approximate):
    # Maximum bipartite matching prevents overlapping spans from filling two roles.
    edges = [[j for j, gold in enumerate(alternative)
              if matches(candidate, gold, approximate=approximate)]
             for candidate in candidates]
    assigned = {}

    def augment(i, seen):
        for j in edges[i]:
            if j in seen:
                continue
            seen.add(j)
            if j not in assigned or augment(assigned[j], seen):
                assigned[j] = i
                return True
        return False

    return sum(augment(i, set()) for i in range(len(edges)))


def score_case(alternatives, candidates, *, approximate=False):
    """Score one resolved gold case without combining different alternatives."""
    if not alternatives or any(not alt for alt in alternatives):
        raise ValueError('Nonempty gold alternatives required')
    for span in [*candidates, *(s for alt in alternatives for s in alt)]:
        _validate(span)
    for alt in alternatives:
        keys = [tuple(s[k] for k in (*IDENTITY, 'byteStart', 'byteEnd')) for s in alt]
        if len(set(keys)) != len(keys):
            raise ValueError('Duplicate gold span')
    unique, duplicates, seen = [], 0, set()
    for candidate in candidates:
        key = tuple(candidate[k] for k in (*IDENTITY, 'byteStart', 'byteEnd'))
        if key in seen:
            duplicates += 1
            unique.append(None)
            continue
        seen.add(key)
        unique.append(candidate)
    first = next((i for i, s in enumerate(unique, 1) if s is not None and
                  any(matches(s, g, approximate=approximate) for alt in alternatives for g in alt)), None)
    metrics = {}
    for k in KS:
        prefix = [s for s in unique[:k] if s is not None]
        counts = [_matched_count(prefix, alt, approximate) for alt in alternatives]
        metrics[k] = dict(recall=max(n/len(alt) for n, alt in zip(counts, alternatives)),
                          precision=max(counts)/min(k, len(candidates)) if candidates else None,
                          complete=any(n == len(alt) for n, alt in zip(counts, alternatives)))
    scopes = {(g['profileId'], g['scope']) for alt in alternatives for g in alt}
    wrong_scope = sum((s['profileId'], s['scope']) not in scopes for s in candidates)
    return dict(atK=metrics, reciprocalRank=1/first if first else 0, duplicates=duplicates,
                wrongScope=wrong_scope, returned=len(candidates))


def summarize(cases, *, approximate=False):
    """Keep unknown, error and truncated runs visible in the report."""
    counts = Counter()
    scores = []
    for case in cases:
        status = case['status']
        counts[status] += 1
        if status == 'resolved':
            scores.append(score_case(case['alternatives'], case['candidates'], approximate=approximate))
        elif status not in ('unknown', 'error', 'truncated', 'ambiguous'):
            raise ValueError('Unknown case status')
    result = {}
    for k in KS:
        precision = [s['atK'][k]['precision'] for s in scores if s['atK'][k]['precision'] is not None]
        result[k] = dict(recall=sum(s['atK'][k]['recall'] for s in scores)/len(scores) if scores else None,
                         precision=sum(precision)/len(precision) if precision else None,
                         complete=sum(s['atK'][k]['complete'] for s in scores)/len(scores) if scores else None)
    returned = sum(s['returned'] for s in scores)
    return dict(statusCounts=dict(counts), atK=result,
                wrongScopeRate=sum(s['wrongScope'] for s in scores)/returned if returned else None,
                returned=returned, duplicates=sum(s['duplicates'] for s in scores),
                mrr=sum(s['reciprocalRank'] for s in scores)/len(scores) if scores else None)
