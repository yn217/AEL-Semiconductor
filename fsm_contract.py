"""FSM analysis rules (docs/41 section 9.2). Pure Core checks; the UI only displays these results.

Input is a neutral dict taken from the specification. Nothing is inferred from RTL and nothing is filled in:
when the basis is missing the result is `unknown`, never a confident pass. Per-pre-state guards are handed to
33/91 as enumerable payloads so that overlaps (duplicates) and holes are reported separately.
"""
from itertools import product

MAX_GUARD_ASSIGNMENTS = 4096


def _d(code, severity, scope, message, anchors=None):
    return dict(code=code, severity=severity, scope=scope, message=message, sourceAnchorRefs=sorted(anchors or []))


def _is_int(v):
    return type(v) is int


def check_encoding(fsm):
    diags = []
    width = fsm.get('stateWidth')
    if not _is_int(width) or width < 1:
        return [_d('width_unknown', 'unknown', {}, 'stateWidth is missing or not a positive integer; encodings cannot be checked')]
    seen = {}
    for s in fsm.get('states', []):
        enc = s.get('encoding')
        if not _is_int(enc) or enc < 0:
            diags.append(_d('encoding_unknown', 'unknown', dict(state=s['id']), 'state has no usable integer encoding'))
        elif enc >= 1 << width:
            diags.append(_d('encoding_out_of_width', 'error', dict(state=s['id'], encoding=enc), 'encoding does not fit stateWidth'))
        elif enc in seen:
            diags.append(_d('encoding_duplicate', 'error', dict(states=[seen[enc], s['id']], encoding=enc), 'two states share one encoding'))
        else:
            seen[enc] = s['id']
    return diags


def _initial(fsm):
    reset = fsm.get('resetRule')
    return reset.get('initial') if isinstance(reset, dict) else None


def check_references(fsm):
    ids = [s['id'] for s in fsm.get('states', [])]
    diags = []
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        diags.append(_d('state_id_duplicate', 'error', dict(state=dup), 'state id is not unique'))
    initial = _initial(fsm)
    if initial is None:
        diags.append(_d('initial_unknown', 'unknown', {}, 'no initial state is stated'))
    elif initial not in ids:
        diags.append(_d('initial_unknown_state', 'error', dict(state=initial), 'initial state is not a declared state'))
    for t in fsm.get('transitions', []):
        for end in ('from', 'to'):
            if t.get(end) not in ids:
                diags.append(_d('transition_ref_missing', 'error', dict(transition=t['id'], end=end, state=t.get(end)),
                                'transition refers to an undeclared state', t.get('sourceAnchors')))
    return diags


def guard_payloads(fsm):
    """Per pre-state guard lists, as handed to 33/91. Guard = {signal: value} conjunction; None = not stated."""
    return {s['id']: [dict(transition=t['id'], to=t.get('to'), guard=t.get('guard'))
                      for t in fsm.get('transitions', []) if t.get('from') == s['id']]
            for s in fsm.get('states', [])}


def check_guards(fsm):
    """Separate overlap (several guards true) from hole (none true) for each pre-state."""
    signals = fsm.get('signals')
    if not isinstance(signals, dict) or not signals or not all(isinstance(v, list) and v for v in signals.values()):
        return [_d('guard_domain_unknown', 'unknown', {}, 'signal domains are not stated; overlaps and holes cannot be decided')]
    names = sorted(signals)
    total = 1
    for n in names:
        total *= len(signals[n])
    if total > MAX_GUARD_ASSIGNMENTS:
        return [_d('guard_domain_too_large', 'unknown', dict(assignments=total), 'guard space exceeds the bound; not decided')]
    space = [dict(zip(names, vals)) for vals in product(*(signals[n] for n in names))]
    hold = fsm.get('holdPolicy')
    diags = []
    for state, entries in guard_payloads(fsm).items():
        if any(not isinstance(e['guard'], dict) or any(k not in signals or v not in signals[k] for k, v in e['guard'].items())
               for e in entries):
            diags.append(_d('guard_unknown', 'unknown', dict(state=state), 'a guard is missing or uses an undeclared signal/value'))
            continue
        overlaps, holes = {}, 0
        for a in space:
            hit = [e for e in entries if all(a[k] == v for k, v in e['guard'].items())]
            if len(hit) > 1:
                overlaps.setdefault(tuple(sorted(e['transition'] for e in hit)), []).append(a)
            elif not hit:
                holes += 1
        for ids, examples in sorted(overlaps.items()):
            moves = [t for t in fsm['transitions'] if t['id'] in ids]
            prios = [m.get('priority') for m in moves]
            ranked = all(_is_int(p) for p in prios) and len(set(prios)) == len(prios) and all(m.get('priorityAnchors') for m in moves)
            scope = dict(state=state, transitions=list(ids), example=examples[0], count=len(examples))
            if ranked:
                diags.append(_d('guard_overlap_ordered', 'info', dict(scope, winner=min(moves, key=lambda m: m['priority'])['id']),
                                'simultaneous guards ordered by a sourced priority', [a for m in moves for a in m['priorityAnchors']]))
            else:
                diags.append(_d('guard_overlap_unresolved', 'error', scope,
                                'guards hold together and no sourced priority orders them; no winner is chosen',
                                [a for m in moves for a in m.get('sourceAnchors') or []]))
        if holes:
            if hold == 'implicit_hold':
                diags.append(_d('guard_hole_held_by_rule', 'info', dict(state=state, count=holes), 'uncovered conditions keep the state by stated rule'))
            else:
                diags.append(_d('guard_hole', 'unknown', dict(state=state, count=holes),
                                'conditions with no guard and no hold rule; hold is not assumed'))
    return diags


def expectations(fsm):
    """State update and output/resource effects are separate expectations; absent effects stay unknown."""
    out = []
    for t in fsm.get('transitions', []):
        anchors = sorted(t.get('sourceAnchors') or [])
        kind = 'state_hold' if t.get('to') == t.get('from') else 'state_transition'
        out.append(dict(kind=kind, transition=t['id'], expected=t.get('to'), sourceAnchorRefs=anchors))
        actions = t.get('actions')
        if isinstance(actions, list):
            out.append(dict(kind='effect', transition=t['id'], expected=list(actions), sourceAnchorRefs=anchors))
        else:
            out.append(dict(kind='effect_unknown', transition=t['id'], expected=None, sourceAnchorRefs=anchors))
    return out


def check_illegal_encodings(fsm):
    width, enc = fsm.get('stateWidth'), [s.get('encoding') for s in fsm.get('states', [])]
    if not _is_int(width) or width < 1 or not all(_is_int(e) and 0 <= e < 1 << width for e in enc):
        return [_d('illegal_unknown', 'unknown', {}, 'encodings are not decidable; unused codes unknown')]
    unused = sorted(set(range(1 << width)) - set(enc))
    if not unused:
        return []
    policy = fsm.get('illegalStatePolicy')
    if isinstance(policy, dict) and policy.get('recoverTo') in [s['id'] for s in fsm.get('states', [])]:
        return [_d('illegal_recovery_stated', 'info', dict(unused=unused, recoverTo=policy['recoverTo']),
                   'recovery from unused encodings is an expectation of its own', policy.get('anchors'))]
    return [_d('illegal_recovery_undefined', 'unknown', dict(unused=unused), 'unused encodings exist and recovery is not stated')]


def check_reachability(fsm):
    """Structural reachability only (guard satisfiability is not judged); independent of illegal-encoding recovery."""
    ids = [s['id'] for s in fsm.get('states', [])]
    initial = _initial(fsm)
    moves = fsm.get('transitions', [])
    if initial not in ids or any(t.get('from') not in ids or t.get('to') not in ids for t in moves):
        return [_d('reachability_unknown', 'unknown', {}, 'initial state or references are invalid; reachability not decided')]
    seen, todo = {initial}, [initial]
    while todo:
        cur = todo.pop()
        for t in moves:
            if t['from'] == cur and t['to'] not in seen:
                seen.add(t['to'])
                todo.append(t['to'])
    return [_d('unreachable_state', 'warning', dict(state=s), 'no listed transition path from the initial state') for s in ids if s not in seen]


def analyze_fsm(fsm):
    if not isinstance(fsm, dict) or not isinstance(fsm.get('states'), list) or not fsm['states'] \
            or not all(isinstance(s, dict) and isinstance(s.get('id'), str) for s in fsm['states']):
        raise ValueError('FSM needs a non-empty list of states with string ids')
    if not isinstance(fsm.get('transitions', []), list) or not all(isinstance(t, dict) and isinstance(t.get('id'), str) for t in fsm.get('transitions', [])):
        raise ValueError('Each transition needs a string id')
    return dict(encoding=check_encoding(fsm), references=check_references(fsm), guards=check_guards(fsm),
                illegalEncoding=check_illegal_encodings(fsm), reachability=check_reachability(fsm),
                expectations=expectations(fsm), guardPayloads=guard_payloads(fsm))
