"""Lazy condition matrix for gap exploration (GUI-010 §5, GAP-T29..T32).

Rows are generated from an ordinal by mixed radix, never materialised. Counts are exact integers.
Fixing a condition narrows the explored set but always reports the full denominator as well.
Only explicitly recorded states exist; every other row is NOT_RUN, never PASS-like or green.
"""
from exploration_plan import mixed_radix, product_count

STATES = ('NOT_RUN', 'PARTIAL', 'COMPLETE', 'ERROR', 'STALE')
PAGE_MAX = 100


def _axes(axes):
    names = [a.get('name') for a in axes]
    if not axes or len(set(names)) != len(names) or not all(isinstance(n, str) and n for n in names):
        raise ValueError('Invalid axes')
    for a in axes:
        if not a.get('values') or len(set(a['values'])) != len(a['values']):
            raise ValueError('Invalid axis domain')
    return {a['name']: list(a['values']) for a in axes}


def _free(domains, fixed, order):
    for name, value in fixed.items():
        if name not in domains or value not in domains[name]:
            raise ValueError('Invalid fixed condition')
    order = list(domains) if order is None else list(order)
    if sorted(order) != sorted(domains):
        raise ValueError('Order must be a permutation of the axes')
    return [n for n in order if n not in fixed]


def _row(domains, fixed, free, ordinal):
    sizes = [len(domains[n]) for n in free]
    cond = dict(fixed)
    cond.update({n: domains[n][i] for n, i in zip(free, mixed_radix(ordinal, sizes))})
    return {n: cond[n] for n in domains}


def totals(axes, fixed=None):
    domains = _axes(axes)
    fixed = fixed or {}
    free = _free(domains, fixed, None)
    return dict(all=str(product_count([len(v) for v in domains.values()])),
                filtered=str(product_count([len(domains[n]) for n in free])))


def key(conditions):
    return tuple(sorted(conditions.items()))


def page(axes, start, limit, fixed=None, order=None, states=None):
    """states: {key(conditions): state}; absent rows are NOT_RUN."""
    domains = _axes(axes)
    fixed, states = fixed or {}, states or {}
    free = _free(domains, fixed, order)
    if type(start) is not int or start < 0 or type(limit) is not int or not 1 <= limit <= PAGE_MAX:
        raise ValueError('Invalid page')
    filtered = product_count([len(domains[n]) for n in free])
    if start > filtered:
        raise ValueError('Page outside scope')
    end = min(filtered, start + limit)
    rows = []
    for ordinal in range(start, end):
        cond = _row(domains, fixed, free, ordinal)
        state = states.get(key(cond), 'NOT_RUN')
        if state not in STATES:
            raise ValueError('Unknown state')
        rows.append(dict(ordinal=str(ordinal), conditions=cond, state=state))
    return dict(totalAll=str(product_count([len(v) for v in domains.values()])), totalFiltered=str(filtered),
                fixed=dict(fixed), next=end if end < filtered else None, rows=rows)


def aggregate(axes, group_axis, states=None, fixed=None):
    """Per-value state breakdown of one axis without enumerating rows; unrecorded rows count as NOT_RUN."""
    domains = _axes(axes)
    fixed, states = dict(fixed or {}), states or {}
    if group_axis not in domains:
        raise ValueError('Unknown group axis')
    groups = []
    for value in domains[group_axis]:
        if group_axis in fixed and fixed[group_axis] != value:
            continue
        sub = dict(fixed, **{group_axis: value})
        free = _free(domains, sub, None)
        total = product_count([len(domains[n]) for n in free])
        counts = dict.fromkeys(STATES, 0)
        for k, state in states.items():
            cond = dict(k)
            if all(cond.get(n) == v for n, v in sub.items()):
                counts[state] += 1
        counts['NOT_RUN'] += total - sum(counts.values())
        groups.append(dict(value=value, total=str(total), breakdown={s: str(c) for s, c in counts.items()}))
    return groups
