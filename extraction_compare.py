"""SEC-017 candidate: semantic comparison of two AI extraction passes.

Local and deterministic: no AI, network, solver binary or embedding. Guard checks
are exhaustive two-valued enumeration over a bounded number of signals, so their
results are valid only in that model; X/Z, signed/unsigned and bit-vector
operators are reported UNSUPPORTED instead of being collapsed. Differences are
relative until the source text is reviewed. Nothing here approves or publishes.
"""
import hashlib
import itertools
import json

from spec_expression import parse_condition

MAX_VARS = 16
DIF = dict(structural='DIF-001', equivalent='DIF-002', left_only='DIF-003', right_only='DIF-004',
           granularity='DIF-005', missing_condition='DIF-006', extra_condition='DIF-007',
           action='DIF-008', timing='DIF-009', exception='DIF-010', numeric='DIF-011',
           evidence='DIF-012', origin='DIF-013', negation='DIF-014', incomparable='DIF-015',
           common_gap='DIF-016')
RETURNED = 'RETURNED'


class Unsupported(Exception):
    pass


def _guard_tree(text):
    tree = parse_condition(text)
    if tree['kind'] == 'unknown':
        raise Unsupported(tree['reason'])
    return tree


def _eval(node, env):
    kind = node['kind']
    if kind == 'group':
        return _eval(node['operand'], env)
    if kind == 'not':
        return not _eval(node['operand'], env)
    if kind in ('and', 'or'):
        left, right = _eval(node['left'], env), _eval(node['right'], env)
        return (left and right) if kind == 'and' else (left or right)
    if kind == 'ref':
        return env[node['text']]
    if kind == 'literal' and node['text'] in ('0', '1'):
        return node['text'] == '1'
    raise Unsupported('operator or literal outside the two-valued boolean model: ' + kind)


def _vars(node, out):
    for key in ('operand', 'left', 'right'):
        if key in node:
            _vars(node[key], out)
    if node['kind'] == 'ref':
        out.add(node['text'])
    return out


def _canonical(node):
    """Order-insensitive form for AND/OR only; every other construct stays verbatim."""
    kind = node['kind']
    if kind == 'group':
        return _canonical(node['operand'])
    if kind in ('and', 'or'):
        parts = []

        def flat(n):
            n = n['operand'] if n['kind'] == 'group' else n
            if n['kind'] == kind:
                flat(n['left']), flat(n['right'])
            else:
                parts.append(_canonical(n))
        flat(node)
        return [kind, sorted(parts, key=json.dumps)]
    if kind == 'not':
        return ['not', _canonical(node['operand'])]
    if kind in ('ref', 'literal'):
        return [kind, node['text']]
    return [kind, _canonical(node['left']), _canonical(node['right'])]


def _models(trees, assumptions):
    names = set()
    for tree in trees + assumptions:
        _vars(tree, names)
    names = sorted(names)
    if len(names) > MAX_VARS:
        raise Unsupported('more than %d signals' % MAX_VARS)
    for bits in itertools.product((False, True), repeat=len(names)):
        env = dict(zip(names, bits))
        if all(_eval(c, env) for c in assumptions):
            yield {k: int(v) for k, v in env.items()}, env


def check_guards(left, right, assumptions=()):
    try:
        return _check_guards(left, right, assumptions)
    except Unsupported as exc:
        return dict(status='UNSUPPORTED', reason=str(exc), assumptions=list(assumptions))


def _check_guards(left, right, assumptions):
    """Guard relation under assumptions C. Statuses: EQUIVALENT, DIFFERENT, VACUOUS, UNSUPPORTED."""
    a, b = _guard_tree(left), _guard_tree(right)
    cs = [_guard_tree(c) for c in assumptions]
    models = list(_models([a, b], cs))
    if not models:
        return dict(status='VACUOUS', reason='assumptions are unsatisfiable', assumptions=list(assumptions))
    if not any(_eval(a, env) or _eval(b, env) for _, env in models):
        return dict(status='VACUOUS', reason='neither guard is reachable under assumptions',
                    assumptions=list(assumptions))
    a_not_b = next((m for m, env in models if _eval(a, env) and not _eval(b, env)), None)
    b_not_a = next((m for m, env in models if _eval(b, env) and not _eval(a, env)), None)
    result = dict(kind='GUARD_XOR', assumptions=list(assumptions), models=len(models),
                  structural=_canonical(a) == _canonical(b))
    if a_not_b is None and b_not_a is None:
        return dict(result, status='EQUIVALENT', direction='SAME', counterexample=None)
    direction = ('RIGHT_GUARD_BROADER' if a_not_b is None else
                 'LEFT_GUARD_BROADER' if b_not_a is None else 'GUARDS_INCOMPARABLE')
    return dict(result, status='DIFFERENT', direction=direction,
                counterexample=b_not_a if b_not_a is not None else a_not_b)


def common_guard_conflict(left, right, assumptions=()):
    """Shared-guard assignments where both sides specify the same signal differently."""
    try:
        a, b = _guard_tree(left['guard']), _guard_tree(right['guard'])
        cs = [_guard_tree(c) for c in assumptions]
        shared = set(left.get('action', {})) & set(right.get('action', {}))
        for model, env in _models([a, b], cs):
            if _eval(a, env) and _eval(b, env):
                for sig in sorted(shared):
                    if left['action'][sig] != right['action'][sig]:
                        return dict(status='SAT', signal=sig, counterexample=model)
        return dict(status='UNSAT')
    except Unsupported as exc:
        return dict(status='UNSUPPORTED', reason=str(exc))


def compare_pair(left, right, assumptions=()):
    """Classify one A/B pair. Multiple classes are allowed; none asserts which side is wrong."""
    diffs, notes = [], []
    guard = check_guards(left['guard'], right['guard'], assumptions)
    if guard['status'] in ('UNSUPPORTED', 'VACUOUS'):
        diffs.append(DIF['incomparable'])
    elif guard['status'] == 'DIFFERENT':
        direction = guard['direction']
        if direction == 'RIGHT_GUARD_BROADER':
            diffs.append(DIF['missing_condition'])
        elif direction == 'LEFT_GUARD_BROADER':
            diffs.append(DIF['extra_condition'])
        else:
            diffs += [DIF['missing_condition'], DIF['extra_condition']]
        notes.append('relative guard difference; correctness needs source review')
    conflict = common_guard_conflict(left, right, assumptions)
    if conflict['status'] == 'SAT':
        diffs.append(DIF['action'])
    la, ra = left.get('action', {}), right.get('action', {})
    if set(la) != set(ra):
        diffs.append(DIF['incomparable'])
        notes.append('action signals differ; unspecified is not treated as zero or hold')
    for key, dif in (('timing', 'timing'), ('exceptions', 'exception'), ('numeric', 'numeric'),
                     ('evidence', 'evidence'), ('origin', 'origin')):
        if left.get(key) != right.get(key):
            diffs.append(DIF[dif])
    if bool(left.get('negated')) != bool(right.get('negated')):
        diffs.append(DIF['negation'])
    diffs = sorted(set(diffs))
    if not diffs:
        if guard['structural'] and left.get('action') == right.get('action'):
            diffs = [DIF['structural']]
        else:
            diffs = [DIF['equivalent']]
    return dict(leftRef=left['id'], rightRef=right['id'], differences=diffs,
                direction=guard.get('direction'),
                formalCheck=dict(guard, actionConflict=conflict),
                notes=notes, reviewState='PENDING')


def compare_one_to_many(left, rights, assumptions=()):
    """1:N decomposition candidate: parts must agree with A's action and jointly cover A's guard."""
    try:
        a = _guard_tree(left['guard'])
        parts = [_guard_tree(r['guard']) for r in rights]
        cs = [_guard_tree(c) for c in assumptions]
        models = list(_models([a] + parts, cs))
    except Unsupported as exc:
        return dict(status='UNSUPPORTED', reason=str(exc), differences=[DIF['incomparable']])
    outside = covered_gap = None
    for model, env in models:
        inside = [_eval(p, env) for p in parts]
        if any(inside) and not _eval(a, env) and outside is None:
            outside = model
        if _eval(a, env) and not any(inside) and covered_gap is None:
            covered_gap = model
    mismatched = [r['id'] for r in rights if r.get('action') != left.get('action')]
    ok = outside is None and covered_gap is None and not mismatched
    return dict(status='DECOMPOSITION_CANDIDATE' if ok else 'DIFFERENT', relation='ONE_TO_N',
                differences=[DIF['granularity']] + ([] if ok else
                             [DIF['action']] * bool(mismatched) + [DIF['missing_condition']] * (covered_gap is not None)),
                uncoveredCounterexample=covered_gap, outsideLeftGuard=outside,
                actionMismatch=mismatched, reviewState='PENDING')


def build_scope(meta, obligations, pass_a, pass_b):
    """Fix the comparable set: obligations RETURNED by both passes. Others keep their reason."""
    states = dict(A=pass_a, B=pass_b)
    comparable, excluded = [], {}
    for ob in obligations:
        sa, sb = pass_a.get(ob, 'NOT_RETURNED'), pass_b.get(ob, 'NOT_RETURNED')
        if sa == RETURNED and sb == RETURNED:
            comparable.append(ob)
        else:
            excluded[ob] = dict(A=sa, B=sb)
    body = dict(meta=meta, comparable=sorted(comparable), excluded=excluded, passStates=states)
    digest = 'sha256-' + hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return dict(body, scopeDigest=digest)


def find_candidates(lefts, rights, comparable, limit=10000):
    """Index by obligation, then source range; no cross product. Truncation is SEARCH_INCOMPLETE."""
    def key(item):
        return (item.get('sourceRange'), tuple(sorted(item.get('action', {}))))
    index = {}
    for r in rights:
        index.setdefault(key(r), []).append(r)
    pairs, count, incomplete = [], 0, False
    seen_right = set()
    for l in lefts:
        for r in index.get(key(l), []):
            if count >= limit:
                incomplete = True
                break
            pairs.append((l['id'], r['id']))
            seen_right.add(r['id'])
            count += 1
    comparable = set(comparable)
    matched_left = {p[0] for p in pairs}
    def only(items, matched, side):
        out = []
        for i in items:
            if i['id'] in matched or not (set(i.get('obligations', [])) & comparable):
                continue
            out.append(dict(ref=i['id'], difference=DIF[side],
                            state='UNRESOLVED' if incomplete else 'PROPOSED'))
        return out
    return dict(status='SEARCH_INCOMPLETE' if incomplete else 'COMPLETE', pairs=pairs,
                leftOnly=only(lefts, matched_left, 'left_only'),
                rightOnly=only(rights, seen_right, 'right_only'))


def comparison_state(comparison, current_digest):
    return 'STALE' if comparison.get('scopeDigest') != current_digest else comparison.get('state', 'PROPOSED')


def metrics(counts):
    """Independent counters; ratios with a zero denominator are null, not extraction recall."""
    comparable = counts.get('comparable', 0)
    return dict(counts, comparableCoverage=(counts.get('compared', 0) / comparable) if comparable else None)
