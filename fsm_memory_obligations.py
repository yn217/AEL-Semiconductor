"""Expand a spec-side FSM / memory description into SEPARATE obligation candidates (L09 / REM-039).

Input is a neutral dict taken from the specification (never from RTL). Every output is a candidate
(reviewState=candidate, generated=True): it is neither approved nor verified. FSM illegal transitions,
holds and priority conflicts are different kinds, and anything the spec leaves open is emitted as an
`undefined` gap candidate instead of being filled in. Nothing here reads or changes RTL.
"""
from hashlib import sha256
import json

OBLIGATION = 'obligation'
GAP = 'gap'


def _item(group, kind, scope, detail, anchors, expected=None):
    seed = json.dumps([group, kind, scope, detail], sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return dict(id=('OBL-' if group == OBLIGATION else 'GAP-') + sha256(seed.encode()).hexdigest()[:16].upper(),
                group=group, kind=kind, scope=scope, detail=detail, expected=expected,
                sourceAnchorRefs=sorted(anchors or []), reviewState='candidate', generated=True,
                snapshotId=None, profileId=None)


def _anchors(*sources):
    return {a for source in sources for a in (source or [])}


def _need(condition, message):
    if not condition:
        raise ValueError(message)


def _validate_fsm(fsm):
    _need(isinstance(fsm, dict), 'FSM must be an object')
    for key in ('states', 'transitions', 'events'):
        _need(isinstance(fsm.get(key, []), list), key + ' must be a list')
    _need(all(isinstance(s, dict) and isinstance(s.get('id'), str) for s in fsm.get('states', [])), 'Each state needs a string id')
    _need(all(isinstance(e, str) for e in fsm.get('events', [])), 'Events must be strings')
    ids = []
    for move in fsm.get('transitions', []):
        _need(isinstance(move, dict) and all(isinstance(move.get(k), str) for k in ('id', 'from', 'event', 'to')),
              'Each transition needs string id, from, event and to')
        ids.append(move['id'])
    _need(len(set(ids)) == len(ids), 'Transition ids must be unique')
    for pair in fsm.get('concurrentEvents', []):
        _need(isinstance(pair, list) and len(pair) == 2 and all(isinstance(e, str) for e in pair),
              'Concurrent events must be a list of two event names')
    for rule in fsm.get('eventPriority', []):
        _need(isinstance(rule, dict) and isinstance(rule.get('events'), list) and rule.get('events'), 'Malformed eventPriority rule')


def _bind(items, snapshot_id, profile_id):
    for item in items:
        item['snapshotId'], item['profileId'] = snapshot_id, profile_id
    return items


def fsm_obligations(fsm, snapshot_id=None, profile_id=None):
    """Snapshot/profile come from the arguments or the input; when absent they stay None (unbound, never guessed)."""
    return _bind(_fsm_obligations(fsm), snapshot_id or fsm.get('snapshotId'), profile_id or fsm.get('profileId'))


def _unreachable(fsm, states):
    reset = fsm.get('resetRule')
    initial = reset.get('initial') if isinstance(reset, dict) else None
    moves = fsm.get('transitions', [])
    if initial in states:
        seen, todo = {initial}, [initial]
        while todo:
            cur = todo.pop()
            for m in moves:
                if m['from'] == cur and m['to'] not in seen:
                    seen.add(m['to'])
                    todo.append(m['to'])
        return [(s, 'no listed transition path from the initial state') for s in states if s not in seen]
    # Initial state not stated: only a state with no incoming transition at all is reported, and the detail says why it is weak.
    entered = {m['to'] for m in moves}
    return [(s, 'no incoming transition; initial state is not stated so this may be the initial state')
            for s in states if s not in entered]


def _fsm_obligations(fsm):
    _validate_fsm(fsm)
    states = [s['id'] for s in fsm.get('states', [])]
    events = list(fsm.get('events', []))
    if len(set(states)) != len(states) or len(set(events)) != len(events) or not states or not events:
        raise ValueError('States and events must be unique and non-empty')
    codes = [s['encoding'] for s in fsm['states'] if s.get('encoding') is not None]
    if len(set(map(str, codes))) != len(codes):
        raise ValueError('Two states share one encoding')
    by_pair = {}
    for transition in fsm.get('transitions', []):
        if transition['from'] not in states or transition['event'] not in events or transition['to'] not in states:
            raise ValueError('Transition refers to an unknown state or event')
        by_pair.setdefault((transition['from'], transition['event']), []).append(transition)
    hold = fsm.get('holdPolicy')          # 'implicit_hold' | 'explicit_self_loop' | None
    unlisted = fsm.get('unlistedPolicy')  # 'forbidden' | None
    policy_anchors = fsm.get('policyAnchors')
    out = []
    for state in states:
        for event in events:
            scope = dict(state=state, event=event)
            moves = by_pair.get((state, event), [])
            if not moves:
                if hold == 'implicit_hold':
                    out.append(_item(OBLIGATION, 'fsm_hold', scope, 'no listed transition: state is held', policy_anchors, state))
                elif unlisted == 'forbidden':
                    out.append(_item(OBLIGATION, 'fsm_illegal_transition', scope,
                                     'unlisted transition must not occur', policy_anchors, None))
                else:
                    out.append(_item(GAP, 'fsm_undefined', scope, 'neither a transition nor a hold/forbidden rule is stated',
                                     policy_anchors))
                continue
            if len(moves) > 1:
                priorities = [m.get('priority') for m in moves]
                ranked = all(type(p) is int for p in priorities) and len(set(priorities)) == len(priorities) \
                    and all(m.get('priorityAnchors') for m in moves)
                if ranked:
                    winner = min(moves, key=lambda m: m['priority'])
                    out.append(_item(OBLIGATION, 'fsm_priority', scope, 'sourced priority orders the applicable transitions',
                                     _anchors(*(m.get('priorityAnchors') for m in moves)), winner['id']))
                else:
                    out.append(_item(GAP, 'fsm_priority_undefined', scope,
                                     'several transitions can apply and no sourced priority orders them',
                                     _anchors(*(m.get('sourceAnchors') for m in moves))))
            for move in moves:
                kind = 'fsm_hold' if move['to'] == state else 'fsm_transition'
                out.append(_item(OBLIGATION, kind, dict(scope, transition=move['id']),
                                 'listed transition' if kind == 'fsm_transition' else 'explicit self-loop',
                                 move.get('sourceAnchors'), move['to']))
    # Events that can be true in the same cycle (e.g. start and reset): different destinations need a sourced winner.
    rules = {frozenset(r['events']): r for r in fsm.get('eventPriority', []) if r.get('anchors') and r.get('winner')}
    for pair in fsm.get('concurrentEvents', []):
        first, second = pair
        if first not in events or second not in events or first == second:
            raise ValueError('Concurrent events must be two different known events')
        for state in states:
            left, right = by_pair.get((state, first), []), by_pair.get((state, second), [])
            if left and right and {m['to'] for m in left} == {m['to'] for m in right}:
                continue
            scope = dict(state=state, events=sorted(pair))
            rule = rules.get(frozenset(pair))
            if rule and rule['winner'] in pair:
                out.append(_item(OBLIGATION, 'fsm_event_priority', scope, 'sourced priority between simultaneous events',
                                 rule['anchors'], rule['winner']))
            else:
                out.append(_item(GAP, 'fsm_event_priority_undefined', scope,
                                 'both events can occur together and the result is not fixed by a sourced priority'
                                 + ('' if left and right else ' (one event has no listed transition in this state)'),
                                 _anchors(rule and rule.get('anchors'), *(m.get('sourceAnchors') for m in left + right))))
    for state, why in _unreachable(fsm, states):
        out.append(_item(OBLIGATION, 'fsm_unreachable', dict(state=state), why, None, None))
    return sorted(out, key=lambda r: (r['group'], r['kind'], json.dumps(r['scope'], sort_keys=True)))


def memory_obligations(memory):
    _need(isinstance(memory, dict), 'Memory must be an object')
    _need(isinstance(memory.get('ports', []), list) and all(
        isinstance(p, dict) and isinstance(p.get('id'), str) and isinstance(p.get('kind'), str)
        for p in memory.get('ports', [])), 'Each port needs string id and kind')
    depth, width = memory.get('depth'), memory.get('width')
    if type(depth) is not int or depth < 1 or type(width) is not int or width < 1:
        raise ValueError('Memory depth and width must be positive integers')
    anchors = memory.get('sourceAnchors')
    out = [_item(OBLIGATION, 'mem_boundary', dict(address=a), 'valid address boundary', anchors, 'accessible')
           for a in sorted({0, depth - 1})]
    if memory.get('outOfRangePolicy'):
        out.append(_item(OBLIGATION, 'mem_boundary', dict(address=depth), 'first out-of-range address', anchors,
                         memory['outOfRangePolicy']))
    else:
        out.append(_item(GAP, 'mem_out_of_range_undefined', dict(address=depth),
                         'behaviour at the first out-of-range address is not stated', anchors))
    ports = memory.get('ports', [])
    writes = [p['id'] for p in ports if 'w' in p.get('kind', '')]
    reads = [p['id'] for p in ports if 'r' in p.get('kind', '')]
    # Retention is its own obligation: a write must not disturb other addresses, and an idle address keeps its data.
    if writes:
        out.append(_item(OBLIGATION, 'mem_retention', dict(writePorts=writes),
                         'a write changes only the addressed (masked) bits; other addresses keep their value', anchors, 'unchanged'))
    if writes and reads:
        policy = memory.get('sameAddressPolicy')  # 'old' | 'new' | 'no_change' | None
        if policy in ('old', 'new', 'no_change'):
            out.append(_item(OBLIGATION, 'mem_same_address', dict(readPorts=reads, writePorts=writes),
                             'same-address read and write in one cycle', anchors, policy))
        else:
            out.append(_item(GAP, 'mem_same_address_undefined', dict(readPorts=reads, writePorts=writes),
                             'old / new / no-change is not stated for a same-address read and write', anchors))
    if len(writes) > 1:
        if memory.get('writeCollisionPolicy'):
            out.append(_item(OBLIGATION, 'mem_write_collision', dict(writePorts=writes), 'two writes to one address',
                             anchors, memory['writeCollisionPolicy']))
        else:
            out.append(_item(GAP, 'mem_write_collision_undefined', dict(writePorts=writes),
                             'result of two writes to the same address is not stated', anchors))
    if memory.get('byteMask'):
        out.append(_item(OBLIGATION, 'mem_mask_isolation', dict(writePorts=writes), 'unmasked bytes keep their value',
                         anchors, 'unchanged'))
    return sorted(out, key=lambda r: (r['group'], r['kind'], json.dumps(r['scope'], sort_keys=True)))
