"""FSM analysis rules (docs/41 section 9.2). Pure Core checks; the UI only displays these results.

Input is a neutral dict taken from the specification. Nothing is inferred from RTL and nothing is filled in:
when the basis is missing the result is `unknown`, never a confident pass. Per-pre-state guards are handed to
33/91 as enumerable payloads so that overlaps (duplicates) and holes are reported separately.

Layout-independent FSM view synchronisation (docs/41 sec 9.4, 41-AT-04/05) lives in the second half of this module.


Judgement lives here (Core); a viewer only renders the result. The table cell (state x event),
diagram edge, RTL case/if and SVA are all keyed by the same transition id. Where a view has no
sourced link the answer is `unknown` (never a guess). Layout hints (order, x/y) never reach the
semantic digest. Formal types/API are still pending contract review; this is a candidate shape.
"""
from hashlib import sha256
import json
from collections import Counter, deque
from itertools import product
from math import prod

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
        elif enc.bit_length() > width:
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
    for dup in sorted(i for i, count in Counter(ids).items() if count > 1):
        diags.append(_d('state_id_duplicate', 'error', dict(state=dup), 'state id is not unique'))
    for dup, count in sorted(Counter(t['id'] for t in fsm.get('transitions', [])).items()):
        if count > 1:
            diags.append(_d('transition_id_duplicate', 'error', dict(transition=dup), 'transition id is not unique'))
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


def _priority_winner(fsm, ids):
    """Use only an explicitly ordered, anchored rule covering all simultaneous transitions."""
    rule = fsm.get('priorityRule')
    anchors = rule.get('sourceAnchorRefs') if isinstance(rule, dict) else None
    if not isinstance(anchors, list) or not anchors or not all(isinstance(a, str) and a for a in anchors):
        return None
    order = rule.get('order')
    if (not isinstance(order, list) or not all(isinstance(i, str) for i in order)
            or len(set(order)) != len(order) or not set(ids) <= set(order)):
        return None
    declared = {t['id'] for t in fsm.get('transitions', [])}
    if not set(order) <= declared:
        return None
    return next(i for i in order if i in ids)


def evaluate_transition(fsm, state, inputs):
    return _evaluate_transition(fsm, state, inputs, check_structure=True)


def _evaluate_transition(fsm, state, inputs, *, check_structure):
    """Evaluate one concrete pre-state and signal assignment from the spec.

    Unknown guards or missing inputs can conceal another enabled transition.
    A self-loop says nothing about output/resource effects unless stated.
    """
    def unknown(reason, **extra):
        return dict(status='unknown', reason=reason, state=None, output=None, resource=None, **extra)

    if not isinstance(fsm, dict) or not isinstance(inputs, dict):
        return unknown('invalid_input')
    states = [s.get('id') for s in fsm.get('states', []) if isinstance(s, dict)]
    if not all(isinstance(s, str) for s in states) or state not in states or len(states) != len(set(states)):
        return unknown('state_unresolved')
    structural_errors = ([d['code'] for d in check_encoding(fsm) + check_references(fsm) if d['severity'] == 'error']
                         if check_structure else [])
    if structural_errors:
        return unknown('invalid_fsm_structure', diagnostics=structural_errors)
    domains = fsm.get('signals')
    if not isinstance(domains, dict):
        return unknown('signal_domains_undefined')
    hits, possible = [], []
    for move in fsm.get('transitions', []):
        if not isinstance(move, dict) or move.get('from') != state:
            continue
        guard = move.get('guard')
        if not isinstance(guard, dict):
            possible.append(move)
            continue
        mismatch, missing = False, False
        for name, expected in guard.items():
            domain = domains.get(name)
            if (not isinstance(domain, list) or not any(type(expected) is type(v) and expected == v for v in domain)):
                missing = True
            elif name not in inputs or not any(type(inputs[name]) is type(v) and inputs[name] == v for v in domain):
                missing = True
            elif type(inputs[name]) is not type(expected) or inputs[name] != expected:
                mismatch = True
        if not mismatch:
            (possible if missing else hits).append(move)
    if possible:
        return unknown('guard_or_input_unknown', possibleTransitions=[m.get('id') for m in possible],
                       enabledTransitions=[m.get('id') for m in hits])
    if not hits:
        anchors = fsm.get('holdPolicyAnchors')
        if (fsm.get('holdPolicy') != 'implicit_hold' or not isinstance(anchors, list) or not anchors
                or not all(isinstance(a, str) and a for a in anchors)):
            return unknown('hold_undefined')
        return dict(status='held', state=state, output=None, resource=None, transition=None,
                    sourceAnchorRefs=list(anchors))
    ids = [m.get('id') for m in hits]
    if not all(isinstance(i, str) and i for i in ids) or len(set(ids)) != len(ids):
        return unknown('transition_id_invalid')
    winner = ids[0] if len(ids) == 1 else _priority_winner(fsm, ids)
    if winner is None:
        return unknown('priority_undefined', enabledTransitions=ids)
    move = next(m for m in hits if m['id'] == winner)
    anchors = move.get('sourceAnchors')
    if (move.get('to') not in states or not isinstance(anchors, list) or not anchors
            or not all(isinstance(a, str) and a for a in anchors)):
        return unknown('transition_target_or_anchor_unknown', enabledTransitions=ids)
    refs = list(anchors)
    if len(ids) > 1:
        refs += [a for a in fsm['priorityRule']['sourceAnchorRefs'] if a not in refs]
    return dict(status='transition', state=move['to'], output=move.get('outputs'), resource=move.get('resources'),
                transition=winner, enabledTransitions=ids, sourceAnchorRefs=refs)


def check_guards(fsm):
    """Separate overlap (several guards true) from hole (none true) for each pre-state."""
    signals = fsm.get('signals')
    if (not isinstance(signals, dict) or not signals or not all(isinstance(k, str) and k for k in signals)
            or not all(isinstance(v, list) and v and all(type(x) in (bool, int, str) for x in v)
                       and len({(type(x), x) for x in v}) == len(v) for v in signals.values())):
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
        if any(not isinstance(e['guard'], dict) or any(k not in signals or not any(type(v) is type(x) and v == x
               for x in signals[k]) for k, v in e['guard'].items())
               for e in entries):
            diags.append(_d('guard_unknown', 'unknown', dict(state=state), 'a guard is missing or uses an undeclared signal/value'))
            continue
        overlaps, holes = {}, 0
        for a in space:
            hit = [e for e in entries if all(type(a[k]) is type(v) and a[k] == v for k, v in e['guard'].items())]
            if len(hit) > 1:
                overlaps.setdefault(tuple(sorted(e['transition'] for e in hit)), []).append(a)
            elif not hit:
                holes += 1
        for ids, examples in sorted(overlaps.items()):
            moves = [t for t in fsm['transitions'] if t['id'] in ids]
            scope = dict(state=state, transitions=list(ids), example=examples[0], count=len(examples))
            winner = _priority_winner(fsm, ids)
            if winner is not None:
                scope['selectedTransition'] = winner
                diags.append(_d('guard_overlap_resolved', 'info', scope,
                                'simultaneous guards resolved by the stated priority order',
                                fsm['priorityRule']['sourceAnchorRefs']))
            else:
                diags.append(_d('guard_overlap_unresolved', 'error', scope,
                                'guards hold together; the spec states no priority direction, so no winner is chosen',
                                [a for m in moves for a in m.get('sourceAnchors') or []]))
        if holes:
            hold_anchors = fsm.get('holdPolicyAnchors') or []
            if hold == 'implicit_hold' and hold_anchors:
                diags.append(_d('guard_hole_held_by_rule', 'info', dict(state=state, count=holes),
                                'uncovered conditions keep the state by stated rule', hold_anchors))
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
    if (not _is_int(width) or not 1 <= width <= 4096 or
            not all(_is_int(e) and e >= 0 and e.bit_length() <= width for e in enc)):
        return [_d('illegal_unknown', 'unknown', {}, 'encodings are not decidable; unused codes unknown')]
    # Represent large sparse spaces as ranges; never materialize 2**width codes.
    limit, start, ranges = 1 << width, 0, []
    for value in sorted(set(enc)):
        if start < value:
            ranges.append([start, value - 1])
        start = value + 1
    if start < limit:
        ranges.append([start, limit - 1])
    if not ranges:
        return []
    unused = ([v for low, high in ranges for v in range(low, high + 1)] if width <= 12 else None)
    scope = dict(unused=unused) if unused is not None else dict(unusedRanges=ranges, unusedCount=limit - len(set(enc)))
    policy = fsm.get('illegalStatePolicy')
    if isinstance(policy, dict) and policy.get('recoverTo') in [s['id'] for s in fsm.get('states', [])]:
        if policy.get('anchors'):
            return [_d('illegal_recovery_stated', 'info', dict(scope, recoverTo=policy['recoverTo']),
                       'recovery from unused encodings is an expectation of its own', policy['anchors'])]
        return [_d('illegal_recovery_unanchored', 'unknown', scope,
                   'recovery is named but has no source anchor; it is not taken as a stated rule')]
    return [_d('illegal_recovery_undefined', 'unknown', scope, 'unused encodings exist and recovery is not stated')]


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


def semantic_reachability(fsm, *, budget=MAX_GUARD_ASSIGNMENTS):
    """Explore finite, memoryless guards from an explicitly anchored reset state.

    A missing guard, priority, or hold rule prevents an unreachability claim.
    Witnesses describe specification transitions, never RTL execution.
    """
    if type(budget) is not int or not 1 <= budget <= MAX_GUARD_ASSIGNMENTS:
        raise ValueError('Invalid reachability budget')
    states = [s.get('id') for s in fsm.get('states', []) if isinstance(s, dict)]
    reset = fsm.get('resetRule')
    anchors = reset.get('anchors') if isinstance(reset, dict) else None
    initial = _initial(fsm)
    domains = fsm.get('signals')
    if (not states or not all(isinstance(s, str) and s for s in states) or len(set(states)) != len(states)
            or initial not in states or not isinstance(anchors, list) or not anchors
            or not all(isinstance(a, str) and a for a in anchors) or not isinstance(domains, dict)
            or any(not isinstance(k, str) or not k or not isinstance(v, list) or not v
                   or any(type(x) not in (bool, int, str) for x in v) for k, v in domains.items())):
        return dict(status='unknown', reason='reset_or_domains_undefined', states=[], checked=0)
    if any(d['severity'] == 'error' for d in check_encoding(fsm) + check_references(fsm)):
        return dict(status='unknown', reason='invalid_fsm_structure', states=[], checked=0)
    names = sorted(domains)
    width = prod(len(domains[n]) for n in names)
    parents = {initial: None}
    pending, checked, unresolved = deque([initial]), 0, False
    while pending:
        state = pending.popleft()
        for values in product(*(domains[n] for n in names)):
            if checked >= budget:
                unresolved = True
                break
            checked += 1
            inputs = dict(zip(names, values))
            result = _evaluate_transition(fsm, state, inputs, check_structure=False)
            target = result.get('state')
            if result['status'] not in ('transition', 'held') or target not in states:
                unresolved = True
            elif target not in parents:
                parents[target] = dict(previous=state, inputs=inputs, transition=result.get('transition'))
                pending.append(target)
        if checked >= budget and (pending or width > 0 and checked % width != 0):
            unresolved = True
            break

    def witness(state):
        path = []
        while parents[state] is not None:
            edge = parents[state]
            path.append(dict(**edge, target=state))
            state = edge['previous']
        return list(reversed(path))

    return dict(status='partial' if unresolved else 'complete', checked=checked, budget=budget,
                assignmentsPerState=width, origin='spec-model', executionEvidence=False,
                states=[dict(id=s, status='reachable' if s in parents else 'unknown' if unresolved else 'unreachable',
                             witness=witness(s) if s in parents else None) for s in states])


def analyze_fsm(fsm, snapshot=None, profile=None, verification=None):
    """Result is bound to snapshot/profile (argument, else the input's snapshotId/profileId); unbound stays None."""
    if not isinstance(fsm, dict) or not isinstance(fsm.get('states'), list) or not fsm['states'] \
            or not all(isinstance(s, dict) and isinstance(s.get('id'), str) for s in fsm['states']):
        raise ValueError('FSM needs a non-empty list of states with string ids')
    if not isinstance(fsm.get('transitions', []), list) or not all(isinstance(t, dict) and isinstance(t.get('id'), str) for t in fsm.get('transitions', [])):
        raise ValueError('Each transition needs a string id')
    for field, requested in (('snapshotId', snapshot), ('profileId', profile)):
        if requested is not None and fsm.get(field) is not None and requested != fsm[field]:
            raise ValueError(field + ' mismatch')
    from sael.core.hardware_verification_trace import trace_payload
    snapshot, profile = snapshot or fsm.get('snapshotId'), profile or fsm.get('profileId')
    return dict(snapshotId=snapshot, profileId=profile, verificationTrace=trace_payload(verification, snapshot, profile),
                encoding=check_encoding(fsm), references=check_references(fsm), guards=check_guards(fsm),
                illegalEncoding=check_illegal_encodings(fsm), reachability=check_reachability(fsm),
                semanticReachability=semantic_reachability(fsm),
                expectations=expectations(fsm), guardPayloads=guard_payloads(fsm))


def analysis_status(result, snapshot, profile):
    """`stale` when the analysis was made for another snapshot/profile; `unknown` when it carries no binding."""
    if not result.get('snapshotId') or not result.get('profileId') or not snapshot or not profile:
        return 'unknown'
    return 'current' if (result['snapshotId'], result['profileId']) == (snapshot, profile) else 'stale'



VIEWS = ('table', 'diagram', 'rtl_case', 'rtl_if', 'sva')
LAYOUT_KEYS = ('order', 'x', 'y', 'position', 'layout')


def _need(ok, message):
    if not ok:
        raise ValueError(message)


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def build_sync_model(fsm, links, snapshot, profile):
    _need(isinstance(fsm, dict) and isinstance(fsm.get('transitions'), list), 'FSM needs a transitions list')
    _need(isinstance(snapshot, str) and snapshot and isinstance(profile, str) and profile, 'snapshot and profile are required')
    moves = {}
    for move in fsm['transitions']:
        _need(isinstance(move, dict) and all(isinstance(move.get(k), str) for k in ('id', 'from', 'event', 'to')),
              'Each transition needs string id, from, event and to')
        _need(move['id'] not in moves, 'Duplicate transition id: ' + move['id'])
        moves[move['id']] = move
    seen, by_move = set(), {t: {v: [] for v in VIEWS} for t in moves}
    for link in links:
        _need(isinstance(link, dict) and link.get('view') in VIEWS, 'Unknown view in link')
        _need(link.get('transitionId') in moves, 'Link refers to an unknown transition: %s' % link.get('transitionId'))
        _need(isinstance(link.get('id'), str) and link['id'] not in seen, 'Link ids must be unique strings')
        seen.add(link['id'])
        by_move[link['transitionId']][link['view']].append(
            dict(id=link['id'], anchors=sorted(link.get('anchors') or [])))
    items = {}
    for tid, move in moves.items():
        views = {v: (sorted(by_move[tid][v], key=lambda l: l['id']) or None) for v in VIEWS}
        items[tid] = dict(id=tid, state=move['from'], event=move['event'], to=move['to'],
                          cell=[move['from'], move['event']], views=views,
                          missing=[v for v in VIEWS if views[v] is None])
    semantic = dict(snapshot=snapshot, profile=profile, transitions=items)
    return dict(snapshot=snapshot, profile=profile, transitions=items, semanticDigest=_digest(semantic),
                layout={k: fsm.get(k) for k in LAYOUT_KEYS if k in fsm})


def select(model, transition_id=None, view=None, link_id=None):
    """Resolve one selection to the targets in every view. Missing evidence is reported as unknown."""
    if link_id is not None:
        for tid, item in model['transitions'].items():
            if any(l['id'] == link_id for ls in item['views'].values() for l in ls or []):
                transition_id = tid
                break
        else:
            raise ValueError('Unknown link id: %s' % link_id)
    _need(transition_id in model['transitions'], 'Unknown transition id: %s' % transition_id)
    item = model['transitions'][transition_id]
    targets = {v: (item['views'][v] if item['views'][v] is not None else dict(status='unknown', reason='no sourced link'))
               for v in VIEWS}
    return dict(transitionId=transition_id, cell=item['cell'], origin=view, targets=targets,
                snapshot=model['snapshot'], profile=model['profile'])


def evidence_status(model, evidence):
    """Old evidence is never reported as current: snapshot or profile mismatch gives `stale`."""
    if not isinstance(evidence, dict) or not evidence.get('snapshot') or not evidence.get('profile'):
        return 'unknown'
    if evidence['snapshot'] != model['snapshot'] or evidence['profile'] != model['profile']:
        return 'stale'
    return 'current'
