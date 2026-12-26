"""SEC-021 candidate: deterministic condition-combination generation and definition-state evaluation.

Generates expected combination sets from typed condition domains. No AI, no network.
Candidate contract only; schemas/OpenAPI are not changed.
"""
import hashlib
import json

LOGIC4 = ('0', '1', 'X', 'Z')
TRUE, FALSE, UNKNOWN = 'TRUE', 'FALSE', 'UNKNOWN'


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def int_range(width, signed):
    return (-(1 << (width - 1)), (1 << (width - 1)) - 1) if signed else (0, (1 << width) - 1)


def numeric_boundary_values(width, signed, thresholds=()):
    """Boundary candidates; values are representatives, not proof of the whole interval."""
    lo, hi = int_range(width, signed)
    found = {lo, hi}
    for t in thresholds:
        found.update((t - 1, t, t + 1))
    return sorted(v for v in found if lo <= v <= hi)


def occupancy_candidates(depth):
    return sorted({v for v in (0, 1, depth - 1, depth) if 0 <= v <= depth})


def domain_values(var):
    kind = var['type']
    if kind == 'bool':
        return [0, 1]
    if kind == 'logic4':
        return list(LOGIC4)
    if kind in ('enum', 'values'):
        return list(var['values'])
    if kind == 'int':
        return numeric_boundary_values(var['width'], var.get('signed', False), var.get('thresholds', ()))
    raise ValueError('unknown domain type %r for %s: not coerced to binary' % (kind, var.get('id')))


def total_count(domains):
    n = 1
    for d in domains:
        n *= len(domain_values(d))
    return n


def row_at(domains, index):
    """Mixed-radix decode; the first variable is the most significant digit."""
    out, rest = {}, index
    for d in reversed(domains):
        vals = domain_values(d)
        rest, r = divmod(rest, len(vals))
        out[d['id']] = vals[r]
    if rest:
        raise IndexError('index out of range')
    return {d['id']: out[d['id']] for d in domains}


def exhaustive_chunk(domains, cursor=0, size=1000, limit=None):
    """Lazy chunk with exact (Python int) counts; reports the ungenerated remainder."""
    total = total_count(domains)
    cap = total if limit is None else min(total, limit)
    end = min(cap, cursor + size)
    rows = [dict(index=i, assignments=row_at(domains, i)) for i in range(cursor, end)]
    return dict(rows=rows, cursor=end, done=end >= total, total=total, ungenerated=total - end,
                limitReached=end >= cap and cap < total)


def pairwise(domains):
    """Greedy all-pairs cover. An approximation of the full product; never report as exhaustive."""
    vals = [domain_values(d) for d in domains]
    ids = [d['id'] for d in domains]
    n = len(ids)
    if n == 1:
        return [{ids[0]: v} for v in vals[0]]
    todo = {(i, a, j, b) for i in range(n) for j in range(i + 1, n)
            for a in range(len(vals[i])) for b in range(len(vals[j]))}
    rows = []
    while todo:
        i, a, j, b = min(todo)
        row = [None] * n
        row[i], row[j] = a, b
        for k in range(n):
            if row[k] is not None:
                continue

            def gain(v):
                g = 0
                for m in range(n):
                    if row[m] is None:
                        continue
                    key = (m, row[m], k, v) if m < k else (k, v, m, row[m])
                    g += key in todo
                return g
            row[k] = max(range(len(vals[k])), key=lambda v: (gain(v), -v))
        for x in range(n):
            for y in range(x + 1, n):
                todo.discard((x, row[x], y, row[y]))
        rows.append(row)
    return [{ids[k]: vals[k][r[k]] for k in range(n)} for r in rows]


# Guard AST: {'var': id} | {'not': g} | {'and': [g]} | {'or': [g]} | {'eq': [id, value]} | {'const': bool}
def evaluate(guard, row):
    if 'const' in guard:
        return TRUE if guard['const'] else FALSE
    if 'var' in guard:
        v = row[guard['var']]
        if v in ('X', 'Z'):
            return UNKNOWN
        return TRUE if v in (1, '1', True) else FALSE
    if 'eq' in guard:
        name, want = guard['eq']
        v = row[name]
        if v in ('X', 'Z') and want not in ('X', 'Z'):
            return UNKNOWN
        return TRUE if v == want else FALSE
    if 'not' in guard:
        r = evaluate(guard['not'], row)
        return {TRUE: FALSE, FALSE: TRUE}.get(r, UNKNOWN)
    if 'and' in guard:
        rs = [evaluate(g, row) for g in guard['and']]
        return FALSE if FALSE in rs else UNKNOWN if UNKNOWN in rs else TRUE
    if 'or' in guard:
        rs = [evaluate(g, row) for g in guard['or']]
        return TRUE if TRUE in rs else UNKNOWN if UNKNOWN in rs else FALSE
    raise ValueError('bad guard')


def classify_output(requirements, row, target):
    """Requirements: id, guard, effects{target:value}, optional resource, time, priority."""
    matched, unknown = [], []
    for req in requirements:
        if target not in req['effects']:
            continue
        r = evaluate(req['guard'], row)
        if r == TRUE:
            matched.append(req)
        elif r == UNKNOWN:
            unknown.append(req)
    base = dict(target=target, matchedRequirementRefs=[r['id'] for r in matched],
                unresolvedReferences=[r['id'] for r in unknown])
    if unknown:
        return dict(base, definitionState='UNKNOWN', value=None)
    if not matched:
        return dict(base, definitionState='UNDEFINED_CANDIDATE', value=None)
    if len(matched) == 1:
        return dict(base, definitionState='DEFINED', value=matched[0]['effects'][target])
    same_context = matched[0].get('resource') and matched[0].get('time') and len({
        (r.get('resource'), r.get('time')) for r in matched}) == 1
    if same_context and all(type(r.get('priority')) is int for r in matched):
        prios = [r['priority'] for r in matched]
        winners = [r for r in matched if r['priority'] == max(prios)]
        if len(winners) == 1 and max(prios) != min(prios):
            return dict(base, definitionState='DEFINED', value=winners[0]['effects'][target])
    values = {json.dumps(r['effects'][target]) for r in matched}
    if len(values) == 1:
        return dict(base, definitionState='OVERLAP_CANDIDATE', value=matched[0]['effects'][target])
    # Differing outputs conflict only for the same resource and observation time.
    same = same_context
    return dict(base, definitionState='CONFLICT_CANDIDATE' if same else 'OVERLAP_CANDIDATE', value=None)


def row_state(outputs):
    states = {o['definitionState'] for o in outputs}
    if states == {'DEFINED'}:
        return 'DEFINED'
    for s in ('CONFLICT_CANDIDATE', 'UNKNOWN'):
        if s in states:
            return s
    if 'DEFINED' in states or 'OVERLAP_CANDIDATE' in states:
        return 'PARTIALLY_DEFINED' if 'UNDEFINED_CANDIDATE' in states else 'OVERLAP_CANDIDATE'
    return 'UNDEFINED_CANDIDATE'


def evaluate_rows(rows, requirements, targets, constraints=()):
    """constraints: [{'guard','evidenceRef'}]; excluded rows are kept with evidence, never deleted."""
    result = []
    for r in rows:
        a = r['assignments']
        excl = [c['evidenceRef'] for c in constraints if evaluate(c['guard'], a) == FALSE]
        outs = [classify_output(requirements, a, t) for t in targets]
        result.append(dict(index=r.get('index'), assignments=a, outputs=outs, rowState=row_state(outs),
                           reachability='UNTESTED', reviewState='PENDING', excludedBy=excl))
    return result


def constraints_eliminate_all(rows, constraints):
    return bool(rows) and all(any(evaluate(c['guard'], r['assignments']) == FALSE for c in constraints)
                              for r in rows)


def coverage(total, generated, evaluated_rows, expected_obligations=None):
    """Separate denominators; total None means an unknown symbolic count."""
    outs = [o for r in evaluated_rows for o in r['outputs']]

    def n(s):
        return sum(1 for o in outs if o['definitionState'] == s)
    rows_defined = sum(1 for r in evaluated_rows if r['rowState'] == 'DEFINED')
    full = total is not None and generated == total and len(evaluated_rows) == total
    return dict(fullProductRows=None if total is None else str(total), generatedRows=generated,
                evaluatedRows=len(evaluated_rows), expectedObligations=expected_obligations,
                outputObligations=len(outs), outputsDefined=n('DEFINED'),
                undefinedCandidates=n('UNDEFINED_CANDIDATE'), overlapCandidates=n('OVERLAP_CANDIDATE'),
                conflictCandidates=n('CONFLICT_CANDIDATE'), rowsDefined=rows_defined,
                rowDefinitionRate=rows_defined / total if full and total else None,
                reachabilityUnresolved=sum(1 for r in evaluated_rows
                                           if r['reachability'] in ('UNTESTED', 'UNKNOWN', 'TIMEOUT')),
                approved=sum(1 for r in evaluated_rows if r['reviewState'] == 'APPROVED'))


def domain_digest(domains):
    return digest(domains)


def mark_stale(old_results, old_domain_digest, new_domains):
    if domain_digest(new_domains) == old_domain_digest:
        return old_results
    return [dict(r, reviewState='STALE', previousReviewState=r['reviewState']) for r in old_results]


def expected_set_digest(domains, mode='EXHAUSTIVE'):
    return digest(dict(mode=mode, domains=domains, total=str(total_count(domains))))


def resume_check(domains, checkpoint):
    return checkpoint.get('expectedDigest') == expected_set_digest(domains, checkpoint.get('mode', 'EXHAUSTIVE'))
