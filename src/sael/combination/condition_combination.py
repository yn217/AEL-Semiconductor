"""SEC-021 candidate: deterministic condition-combination generation and definition-state evaluation.

Generates expected combination sets from typed condition domains. No AI, no network.
Candidate contract only; schemas/OpenAPI are not changed.
"""
import hashlib
import itertools
import json
import random

LOGIC4 = ('0', '1', 'X', 'Z')
TRUE, FALSE, UNKNOWN = 'TRUE', 'FALSE', 'UNKNOWN'


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def int_range(width, signed):
    if type(width) is not int or not 1 <= width <= 4096 or type(signed) is not bool:
        raise ValueError('invalid or unsupported integer domain width/sign')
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
    _, values = _domain_table(domains)
    n = 1
    for vals in values:
        n *= len(vals)
    return n


def _domain_table(domains):
    ids, values, seen = [], [], set()
    for domain in domains:
        ident = domain.get('id')
        if not isinstance(ident, str) or not ident or ident in seen:
            raise ValueError('missing or duplicate domain id')
        seen.add(ident)
        vals = domain_values(domain)
        if not vals or len({json.dumps(v, sort_keys=True) for v in vals}) != len(vals):
            raise ValueError('empty or duplicate domain values: ' + ident)
        ids.append(ident)
        values.append(vals)
    return ids, values


def _decode(ids, values, index):
    if type(index) is not int or index < 0:
        raise IndexError('index out of range')
    out, rest = {}, index
    for ident, vals in reversed(list(zip(ids, values))):
        rest, digit = divmod(rest, len(vals))
        out[ident] = vals[digit]
    if rest:
        raise IndexError('index out of range')
    return {ident: out[ident] for ident in ids}


def row_at(domains, index):
    """Mixed-radix decode; the first variable is the most significant digit."""
    return _decode(*_domain_table(domains), index)


def exhaustive_chunk(domains, cursor=0, size=1000, limit=None):
    """Lazy chunk with exact (Python int) counts; reports the ungenerated remainder."""
    if type(cursor) is not int or cursor < 0 or type(size) is not int or size < 1 \
            or limit is not None and (type(limit) is not int or limit < 0):
        raise ValueError('invalid cursor, size or limit')
    ids, values = _domain_table(domains)
    total = 1
    for vals in values:
        total *= len(vals)
    cap = total if limit is None else min(total, limit)
    if cursor > cap:
        raise ValueError('cursor exceeds generated range')
    end = min(cap, cursor + size)
    rows = [dict(index=i, assignments=_decode(ids, values, i)) for i in range(cursor, end)]
    return dict(rows=rows, cursor=end, done=end >= total, total=total, ungenerated=total - end,
                limitReached=end >= cap and cap < total)


def pairwise(domains, max_obligations=50000):
    """Greedy all-pairs cover. An approximation of the full product; never report as exhaustive."""
    ids, vals = _domain_table(domains)
    n = len(ids)
    if type(max_obligations) is not int or max_obligations < 1:
        raise ValueError('invalid pairwise budget')
    if sum(len(vals[i]) * len(vals[j]) for i in range(n) for j in range(i + 1, n)) > max_obligations:
        raise ValueError('pairwise obligation budget exceeded')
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


def covering_array(domains, strength, seed, max_obligations=50000, max_rows=5000):
    """Deterministic t-wise coverage of raw finite domains, with explicit resource limits."""
    n = len(domains)
    if not 1 <= strength <= min(n, 5) or n > 64:
        raise ValueError('unsupported covering strength or domain count')
    values = [domain_values(d) for d in domains]
    # Elementary symmetric polynomial counts obligations without enumerating them.
    counts = [1] + [0] * strength
    for vals in values:
        for t in range(strength, 0, -1):
            counts[t] += counts[t - 1] * len(vals)
    if counts[strength] > max_obligations:
        raise ValueError('covering obligation budget exceeded')
    todo = {tuple(zip(indices, vals)) for indices in itertools.combinations(range(n), strength)
            for vals in itertools.product(*(range(len(values[i])) for i in indices))}
    anchors = sorted(todo)
    rng = random.Random(seed)
    rng.shuffle(anchors)
    rows, cursor = [], 0
    while todo:
        while anchors[cursor] not in todo:
            cursor += 1
        assigned = dict(anchors[cursor])
        for i in range(n):
            if i in assigned:
                continue
            prior = sorted(assigned)
            def gain(v):
                return sum(tuple(sorted([*( (j, assigned[j]) for j in group), (i, v)])) in todo
                           for group in itertools.combinations(prior, strength - 1))
            assigned[i] = max(range(len(values[i])), key=lambda v: (gain(v), -v))
        for indices in itertools.combinations(range(n), strength):
            todo.discard(tuple((i, assigned[i]) for i in indices))
        rows.append({d['id']: values[i][assigned[i]] for i, d in enumerate(domains)})
        if len(rows) >= max_rows and todo:
            raise ValueError('covering row budget exceeded')
    return dict(rows=rows, obligations=counts[strength], strength=strength,
                coverage='RAW_DOMAIN_T_WISE', seed=seed)


def symbolic_regions(domains, guards, max_states=20000, max_regions=5000):
    """Reduced ordered decision diagram for Boolean guard vectors, retaining bounded frontiers."""
    if len(domains) > 128 or any(d['type'] != 'bool' for d in domains):
        raise ValueError('symbolic mode requires at most 128 Boolean domains')
    names = [d['id'] for d in domains]

    def restrict(g, name, value):
        if 'const' in g:
            return g
        if 'var' in g or 'eq' in g:
            variable = g.get('var', (g.get('eq') or [None])[0])
            return {'const': evaluate(g, {name: value}) == TRUE} if variable == name else g
        if 'not' in g:
            child = restrict(g['not'], name, value)
            return {'const': not child['const']} if 'const' in child else {'not': child}
        op = 'and' if 'and' in g else 'or'
        children = [restrict(c, name, value) for c in g[op]]
        decisive = op == 'or'
        if any(c.get('const') is decisive for c in children if 'const' in c):
            return {'const': decisive}
        children = [c for c in children if 'const' not in c]
        return {'const': not decisive} if not children else children[0] if len(children) == 1 else {op: children}

    nodes, memo, unique, states = {}, {}, {}, 0
    def intern(key, value):
        if key not in unique:
            nid = str(len(nodes))
            unique[key] = nid
            nodes[nid] = value
        return unique[key]

    def visit(pos, current):
        nonlocal states
        key = (pos, json.dumps(current, sort_keys=True))
        if key in memo:
            return memo[key]
        if all('const' in g for g in current):
            vector = tuple(g['const'] for g in current)
            return intern(('terminal', vector), dict(kind='terminal', values=list(vector)))
        if states >= max_states or pos == len(names):
            return intern(('frontier', key), dict(kind='frontier', remainingGuards=current, nextIndex=pos))
        name = names[pos]
        low_guards = [restrict(g, name, 0) for g in current]
        high_guards = [restrict(g, name, 1) for g in current]
        if low_guards == current and high_guards == current:
            return visit(pos + 1, current)
        states += 1
        low = visit(pos + 1, low_guards)
        high = visit(pos + 1, high_guards)
        result = low if low == high else intern(('node', name, low, high), dict(kind='node', variable=name, low=low, high=high))
        memo[key] = result
        return result

    root = visit(0, guards)
    rows, contexts, frontier, stack = [], [], [], [(root, {})]
    while stack and len(rows) < max_regions:
        nid, fixed = stack.pop()
        node = nodes[nid]
        if node['kind'] == 'node':
            stack.append((node['high'], {**fixed, node['variable']: 1}))
            stack.append((node['low'], {**fixed, node['variable']: 0}))
        elif node['kind'] == 'frontier':
            frontier.append(dict(nodeId=nid, fixed=fixed, reason='STATE_LIMIT'))
        else:
            rows.append({name: fixed.get(name, 0) for name in names})
            contexts.append(dict(fixed=fixed, representedRows=str(1 << (len(names) - len(fixed))), guardValues=node['values']))
    frontier.extend(dict(nodeId=nid, fixed=fixed, reason='REGION_LIMIT') for nid, fixed in stack)
    return dict(rows=rows, rowContexts=contexts, frontier=frontier, nodes=nodes, root=root,
                states=states, coverage='BOOLEAN_GUARD_REGIONS')


def resume_symbolic_region(domains, frontier, nodes, *, max_states=20000, max_regions=5000):
    """Resume one recorded region without treating unexplored assignments as covered.

    The caller must retain the plan and its revision with the frontier. Returned
    node IDs belong to the returned node map, including on subsequent resumes.
    """
    if not 1 <= max_states <= 50000 or not 1 <= max_regions <= 5000:
        raise ValueError('invalid symbolic resume budget')
    names = [d['id'] for d in domains]
    fixed = dict(frontier['fixed'])
    if set(fixed) - set(names) or any(v not in (0, 1) for v in fixed.values()):
        raise ValueError('invalid symbolic frontier')
    node = nodes[frontier['nodeId']]
    if frontier['reason'] == 'STATE_LIMIT':
        if node['kind'] != 'frontier':
            raise ValueError('invalid symbolic state frontier')
        offset = node['nextIndex']
        result = symbolic_regions(domains[offset:], node['remainingGuards'], max_states, max_regions)
        for child in result['nodes'].values():
            if child['kind'] == 'frontier':
                child['nextIndex'] += offset
        for row, context in zip(result['rows'], result['rowContexts']):
            row.update(fixed)
            context['fixed'].update(fixed)
            context['representedRows'] = str(1 << (len(names) - len(context['fixed'])))
        for pending in result['frontier']:
            pending['fixed'].update(fixed)
        return result
    if frontier['reason'] != 'REGION_LIMIT':
        raise ValueError('invalid symbolic frontier reason')
    rows, contexts, pending, stack = [], [], [], [(frontier['nodeId'], fixed)]
    while stack and len(rows) < max_regions:
        nid, assignment = stack.pop()
        current = nodes[nid]
        if current['kind'] == 'node':
            stack.append((current['high'], {**assignment, current['variable']: 1}))
            stack.append((current['low'], {**assignment, current['variable']: 0}))
        elif current['kind'] == 'frontier':
            pending.append(dict(nodeId=nid, fixed=assignment, reason='STATE_LIMIT'))
        else:
            rows.append({name: assignment.get(name, 0) for name in names})
            contexts.append(dict(fixed=assignment, representedRows=str(1 << (len(names) - len(assignment))),
                                 guardValues=current['values']))
    pending.extend(dict(nodeId=nid, fixed=assignment, reason='REGION_LIMIT') for nid, assignment in stack)
    return dict(rows=rows, rowContexts=contexts, frontier=pending, nodes=nodes,
                coverage='BOOLEAN_GUARD_REGIONS')


# Guard AST: {'var': id} | {'not': g} | {'and': [g]} | {'or': [g]} | {'eq': [id, value]} | {'const': bool}
def evaluate(guard, row):
    if 'const' in guard:
        if type(guard['const']) is not bool:
            raise ValueError('boolean constant required')
        return TRUE if guard['const'] else FALSE
    if 'var' in guard:
        if guard['var'] not in row:
            return UNKNOWN
        v = row[guard['var']]
        if type(v) is bool or type(v) is int and v in (0, 1) or type(v) is str and v in ('0', '1'):
            return TRUE if v in (1, '1', True) else FALSE
        return UNKNOWN
    if 'eq' in guard:
        name, want = guard['eq']
        if name not in row:
            return UNKNOWN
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


def classify_output(requirements, row, target, _evaluated=None):
    """Requirements: id, guard, effects{target:value}, optional resource, time, priority."""
    matched, unknown = [], []
    for req in requirements:
        if target not in req['effects']:
            continue
        key = id(req)
        if _evaluated is not None and key in _evaluated:
            r = _evaluated[key]
        else:
            r = evaluate(req['guard'], row)
            if _evaluated is not None:
                _evaluated[key] = r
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
    targets, constraints = tuple(targets), tuple(constraints)
    by_target = {target: [] for target in targets}
    for req in requirements:
        for target in req['effects']:
            if target in by_target:
                by_target[target].append(req)
    for r in rows:
        a = r['assignments']
        constraint_results = [(c['evidenceRef'], evaluate(c['guard'], a)) for c in constraints]
        excl = [ref for ref, state in constraint_results if state == FALSE]
        unresolved = [ref for ref, state in constraint_results if state == UNKNOWN]
        constraint_state = 'EXCLUDED' if excl else 'UNKNOWN' if unresolved else 'SATISFIED'
        evaluated = {}
        outs = [classify_output(by_target[t], a, t, evaluated) for t in targets]
        result.append(dict(index=r.get('index'), assignments=a, outputs=outs, rowState=row_state(outs),
                           reachability='UNTESTED', reviewState='PENDING', excludedBy=excl,
                           constraintState=constraint_state, unresolvedConstraints=unresolved))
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
    indices = {r.get('index') for r in evaluated_rows if type(r.get('index')) is int}
    full = (total is not None and generated == total and len(evaluated_rows) == total
            and len(indices) == total and (not indices or min(indices) == 0 and max(indices) == total - 1))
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
