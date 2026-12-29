"""Expand a spec-side FSM / memory description into SEPARATE obligation candidates (L09 / REM-039).

Input is a neutral dict taken from the specification (never from RTL). Every output is a candidate
(reviewState=candidate, generated=True): it is neither approved nor verified. FSM illegal transitions,
holds and priority conflicts are different kinds, and anything the spec leaves open is emitted as an
`undefined` gap candidate instead of being filled in. Nothing here reads or changes RTL.
"""
from hashlib import sha256
import json

OBLIGATION = 'obligation'
GAP = 'gap'              # the spec is silent or ambiguous
UNKNOWN = 'unknown'      # not judged: the input lacks what the judgement needs
DIAGNOSTIC = 'diagnostic'  # a definite finding about the spec itself (e.g. unreachable state)
_PREFIX = {OBLIGATION: 'OBL-', GAP: 'GAP-', UNKNOWN: 'UNK-', DIAGNOSTIC: 'DIA-'}


def _item(group, kind, scope, detail, anchors, expected=None):
    seed = json.dumps([group, kind, scope, detail], sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return dict(id=_PREFIX[group] + sha256(seed.encode()).hexdigest()[:16].upper(),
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
    for key in ('policyAnchors', 'holdPolicyAnchors', 'unlistedPolicyAnchors'):
        _need(key not in fsm or isinstance(fsm[key], list) and all(isinstance(a, str) and a.strip() for a in fsm[key]),
              key + ' must contain source anchor strings')
    for rule in fsm.get('eventPriority', []):
        _need(isinstance(rule, dict) and isinstance(rule.get('events'), list) and rule.get('events')
              and all(isinstance(e, str) for e in rule['events'])
              and (rule.get('winner') is None or isinstance(rule['winner'], str))
              and isinstance(rule.get('anchors', []), list)
              and all(isinstance(a, str) and a.strip() for a in rule.get('anchors', [])), 'Malformed eventPriority rule')
    for move in fsm.get('transitions', []):
        _need(move.get('actions') is None or (isinstance(move['actions'], list) and all(isinstance(a, str) for a in move['actions'])),
              'Transition actions must be a list of strings')
    codes = {}
    width = fsm.get('stateWidth')
    _need(width is None or (type(width) is int and width >= 1), 'stateWidth must be a positive integer')
    for state in fsm.get('states', []):
        code = state.get('encoding')
        if code is None:
            continue
        _need(type(code) is int and code >= 0 or isinstance(code, str) and code, 'State encoding must be a non-negative integer or a non-empty string')
        _need(width is None or type(code) is not int or code.bit_length() <= width, 'State encoding does not fit stateWidth: ' + state['id'])
        _need(code not in codes, 'Duplicate state encoding %r: %s and %s' % (code, codes.get(code), state['id']))
        codes[code] = state['id']
    initial = _initial_state(fsm)
    _need(initial is None or initial in [s['id'] for s in fsm.get('states', [])], 'initialState is not a known state')


def _initial_state(fsm):
    reset = fsm.get('resetRule')
    stated = reset.get('initial') if isinstance(reset, dict) else None
    initial = fsm.get('initialState')
    _need(stated is None or initial is None or stated == initial, 'initialState and resetRule.initial disagree')
    return initial if initial is not None else stated


def _reachability(fsm, states, events, by_pair, hold, unlisted, anchors):
    initial = _initial_state(fsm)
    if initial is None:
        return [_item(UNKNOWN, 'fsm_reachability_unknown', dict(state=s), 'no initial state is stated, reachability is not judged', anchors)
                for s in states]
    seen, todo = {initial}, [initial]
    while todo:
        for event in events:
            for move in by_pair.get((todo[-1], event), []):
                if move['to'] not in seen:
                    seen.add(move['to'])
                    todo.insert(0, move['to'])
        todo.pop()
    open_pairs = sorted((s, e) for s in seen for e in events if not by_pair.get((s, e)) and hold != 'implicit_hold' and unlisted != 'forbidden')
    out = []
    for state in states:
        if state in seen:
            continue
        if open_pairs:
            out.append(_item(UNKNOWN, 'fsm_reachability_unknown', dict(state=state),
                             'not reached by listed transitions, but the spec is silent for %d reached (state, event) pairs' % len(open_pairs), anchors))
        else:
            out.append(_item(DIAGNOSTIC, 'fsm_unreachable_state', dict(state=state, initial=initial),
                             'no sequence of listed transitions from the initial state reaches this state',
                             _anchors(*(m.get('sourceAnchors') for m in fsm.get('transitions', [])))))
    return out


def _bind(items, snapshot_id, profile_id):
    for item in items:
        item['snapshotId'], item['profileId'] = snapshot_id, profile_id
    return items


def _illegal_encoding_obligations(fsm):
    # Unlisted events and unused state encodings have different recovery rules.
    # Reuse the FSM contract's bounded representation of unused encodings.
    if fsm.get('stateWidth') is None:
        return []
    from sael.core.fsm_contract import check_illegal_encodings
    out = []
    for finding in check_illegal_encodings(fsm):
        scope = dict(finding['scope'])
        recovery = scope.pop('recoverTo', None)
        anchors = finding['sourceAnchorRefs']
        if recovery is not None and anchors:
            out.append(_item(OBLIGATION, 'fsm_illegal_state_recovery', scope,
                             'recovery from an unused state encoding', anchors, recovery))
        elif finding['code'] == 'illegal_unknown':
            out.append(_item(UNKNOWN, 'fsm_illegal_encoding_unknown', scope,
                             'state encodings are not fully specified', anchors))
        else:
            out.append(_item(GAP, 'fsm_illegal_state_recovery_undefined', scope,
                             'unused state encodings exist but sourced recovery is not stated', anchors))
    return out


def fsm_obligations(fsm, snapshot_id=None, profile_id=None):
    """Snapshot/profile come from the arguments or the input; when absent they stay None (unbound, never guessed)."""
    return _bind(_fsm_obligations(fsm), snapshot_id or fsm.get('snapshotId'), profile_id or fsm.get('profileId'))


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
    def sourced(value):
        return isinstance(value, list) and bool(value) and all(isinstance(a, str) and a.strip() for a in value)
    hold_anchors = fsm.get('holdPolicyAnchors', policy_anchors)
    forbid_anchors = fsm.get('unlistedPolicyAnchors', policy_anchors)
    hold_valid = hold == 'implicit_hold' and sourced(hold_anchors)
    forbid_valid = unlisted == 'forbidden' and sourced(forbid_anchors)
    out = []
    for state in states:
        for event in events:
            scope = dict(state=state, event=event)
            moves = by_pair.get((state, event), [])
            if not moves:
                if hold == 'implicit_hold' and unlisted == 'forbidden':
                    out.append(_item(GAP, 'fsm_policy_conflict', scope,
                                     'hold and forbidden policies both apply', _anchors(hold_anchors, forbid_anchors)))
                elif hold_valid:
                    out.append(_item(OBLIGATION, 'fsm_hold', scope, 'no listed transition: state is held', hold_anchors, state))
                elif forbid_valid:
                    out.append(_item(OBLIGATION, 'fsm_illegal_transition', scope,
                                     'unlisted transition must not occur', forbid_anchors, None))
                elif hold == 'implicit_hold' or unlisted == 'forbidden':
                    out.append(_item(UNKNOWN, 'fsm_policy_unsourced', scope,
                                     'policy lacks source anchors', []))
                else:
                    out.append(_item(GAP, 'fsm_undefined', scope, 'neither a transition nor a hold/forbidden rule is stated',
                                     policy_anchors))
                continue
            if len(moves) > 1:
                out.append(_item(GAP, 'fsm_priority_undefined', scope,
                                 'several transitions can apply and no sourced priority direction orders them',
                                 _anchors(*(m.get('sourceAnchors') for m in moves))))
            for move in moves:
                kind = 'fsm_hold' if move['to'] == state else 'fsm_transition'
                out.append(_item(OBLIGATION, kind, dict(scope, transition=move['id']),
                                 'listed transition' if kind == 'fsm_transition' else 'explicit self-loop',
                                 move.get('sourceAnchors'), move['to']))
                # State update and output/resource side effects are separate expectations; a self-loop keeps its actions.
                if move.get('actions') is not None:
                    out.append(_item(OBLIGATION, 'fsm_self_loop_action' if kind == 'fsm_hold' else 'fsm_action',
                                     dict(scope, transition=move['id']), 'side effects of the transition, judged apart from the state',
                                     move.get('sourceAnchors'), list(move['actions'])))
                elif kind == 'fsm_hold' and any(t.get('actions') is not None for t in fsm['transitions']):
                    out.append(_item(GAP, 'fsm_self_loop_action_undefined', dict(scope, transition=move['id']),
                                     'self-loop is listed but its output/resource side effects are not stated',
                                     move.get('sourceAnchors')))
    closed = (hold_valid != forbid_valid) and not (hold == 'implicit_hold' and unlisted == 'forbidden')
    out.extend(_reachability(fsm, states, events, by_pair, hold if closed else None,
                             unlisted if closed else None, policy_anchors))
    out.extend(_illegal_encoding_obligations(fsm))
    # Events that can be true in the same cycle (e.g. start and reset): different destinations need a sourced winner.
    rules = {}
    for rule in fsm.get('eventPriority', []):
        key = frozenset(rule['events'])
        if len(key) == 2 and key.issubset(events):
            rules.setdefault(key, []).append(rule)
    for pair in fsm.get('concurrentEvents', []):
        first, second = pair
        if first not in events or second not in events or first == second:
            raise ValueError('Concurrent events must be two different known events')
        for state in states:
            left, right = by_pair.get((state, first), []), by_pair.get((state, second), [])
            if left and right and {(m['to'], None if m.get('actions') is None else tuple(m['actions'])) for m in left} == {
                    (m['to'], None if m.get('actions') is None else tuple(m['actions'])) for m in right}:
                continue
            scope = dict(state=state, events=sorted(pair))
            candidates = rules.get(frozenset(pair), [])
            winners = {r.get('winner') for r in candidates}
            valid = [r for r in candidates if sourced(r.get('anchors')) and r.get('winner') in pair]
            rule = valid[0] if valid and len(winners) == 1 else None
            if rule:
                out.append(_item(OBLIGATION, 'fsm_event_priority', scope, 'sourced priority between simultaneous events',
                                 rule['anchors'], rule['winner']))
            elif len(winners) > 1:
                out.append(_item(GAP, 'fsm_event_priority_conflict', scope,
                                 'priority declarations disagree', _anchors(*(r.get('anchors') for r in candidates))))
            else:
                out.append(_item(GAP, 'fsm_event_priority_undefined', scope,
                                 'both events can occur together and the result is not fixed by a sourced priority'
                                 + ('' if left and right else ' (one event has no listed transition in this state)'),
                                 _anchors(*(r.get('anchors') for r in candidates), *(m.get('sourceAnchors') for m in left + right))))
    return sorted(out, key=lambda r: (r['group'], r['kind'], json.dumps(r['scope'], sort_keys=True)))


def same_address_result(policy, old, new, previous_output):
    """Oracle for one same-address read/write cycle: the read response and the memory update are judged apart."""
    if policy not in ('old', 'new', 'no_change'):
        raise ValueError('Same-address policy must be old, new or no_change')
    return dict(readResult=dict(old=old, new=new, no_change=previous_output)[policy])


def bank_of(memory, address):
    count = memory.get('bankCount', 1)
    if count == 1:
        return 0
    mapping = memory.get('addressMapping')
    if isinstance(mapping, list) and len(mapping) == memory['depth'] and all(type(b) is int and 0 <= b < count for b in mapping):
        return mapping[address]
    return None  # bank mapping is not stated: never guessed


def classify_accesses(memory, first, second):
    """Relation of two accesses {op, address, mask?}: address relation and, for two writes, mask relation."""
    depth, width = memory['depth'], memory['width']
    for access in (first, second):
        _need(isinstance(access, dict) and access.get('op') in ('read', 'write') and type(access.get('address')) is int,
              'Each access needs op (read/write) and an integer address')
        mask = access.get('mask')
        _need(mask is None or (type(mask) is int and 0 <= mask < 2 ** width), 'Access mask must fit the memory width')
    if not all(0 <= a['address'] < depth for a in (first, second)):
        address = 'out_of_range'
    elif first['address'] == second['address']:
        address = 'same_address'
    else:
        banks = bank_of(memory, first['address']), bank_of(memory, second['address'])
        address = 'unknown_bank' if None in banks else 'same_bank_different_address' if banks[0] == banks[1] else 'different_bank'
    mask = None
    if first['op'] == second['op'] == 'write':
        masks = first.get('mask'), second.get('mask')
        mask = 'unknown' if None in masks else 'overlap' if masks[0] & masks[1] else 'disjoint'
    return dict(address=address, mask=mask)


def _memory_extension(memory, ports, reads, writes, anchors):
    count = memory.get('bankCount', 1)
    _need(type(count) is int and count >= 1, 'bankCount must be a positive integer')
    out = []
    for port in ports:
        latency = port.get('readLatency')
        _need(latency is None or (type(latency) is int and latency >= 0), 'readLatency must be a non-negative integer')
        if latency is not None and 'r' in port['kind']:
            out.append(_item(OBLIGATION, 'mem_read_latency', dict(port=port['id']),
                             'request accepted at the clock edge, data presented after the stated latency', anchors,
                             dict(acceptedAt='clock_edge', presentedAfterCycles=latency)))
    if memory.get('initializationPolicy'):
        out.append(_item(OBLIGATION, 'mem_initialization', {}, 'content after reset/power-up', anchors, memory['initializationPolicy']))
    if count > 1 and bank_of(memory, 0) is None:
        out.append(_item(GAP, 'mem_bank_mapping_undefined', dict(bankCount=count),
                         'several banks are stated but the address to bank mapping is not', anchors))
    policy = memory.get('sameAddressPolicy')
    if writes and reads and policy in ('old', 'new', 'no_change'):
        result = memory.get('sameAddressWriteResult')
        if result in ('written', 'not_written'):
            out.append(_item(OBLIGATION, 'mem_same_address_update', dict(readPorts=reads, writePorts=writes),
                             'memory content after a same-address read and write, judged apart from the read response', anchors, result))
        else:
            out.append(_item(UNKNOWN, 'mem_same_address_update_unknown', dict(readPorts=reads, writePorts=writes),
                             'the read response is stated but whether the write updates the memory is not', anchors))
    if policy == 'no_change' and reads:
        out.append(_item(OBLIGATION, 'mem_read_output_hold', dict(readPorts=reads), 'no-change keeps the previous read output', anchors,
                         'previous_output'))
    return out


def memory_port_combinations(memory):
    """Port-pair enumeration: address/mask relations to cover, and clock-domain findings per pair."""
    memory_obligations(memory)  # same validation
    ports, anchors, out = memory.get('ports', []), memory.get('sourceAnchors'), []
    count = memory.get('bankCount', 1)
    for i, first in enumerate(ports):
        for second in ports[i + 1:]:
            ops = sorted(set(op for p in (first, second) for op, flag in (('read', 'r'), ('write', 'w')) if flag in p['kind']))
            both_write = 'w' in first['kind'] and 'w' in second['kind']
            relations = ['same_address', 'same_bank_different_address'] + (['different_bank'] if count > 1 else [])
            out.append(_item(OBLIGATION, 'mem_port_combination', dict(ports=[first['id'], second['id']], operations=ops),
                             'every address relation of this port pair needs its own expectation', anchors,
                             dict(addressRelations=relations, maskRelations=['overlap', 'disjoint'] if both_write else [])))
            d1, d2 = first.get('domainRef'), second.get('domainRef')
            if d1 is None or d2 is None:
                if (d1 is None) != (d2 is None):
                    out.append(_item(UNKNOWN, 'mem_domain_unknown', dict(ports=[first['id'], second['id']]),
                                     'one port has no clock domain, the collision timing is not judged', anchors))
            elif d1 != d2:
                out.append(_item(GAP, 'mem_cross_domain_undefined', dict(ports=[first['id'], second['id']], domains=sorted([d1, d2])),
                                 'ports in different clock domains have no common edge, so the collision instant is undefined', anchors))
    if not anchors:
        for item in out:
            if item['group'] == OBLIGATION:
                item.update(group=UNKNOWN, kind=item['kind'] + '_unsourced', expected=None,
                            id='UNK-' + item['id'].split('-', 1)[1])
    return out


def memory_obligations(memory):
    _need(isinstance(memory, dict), 'Memory must be an object')
    _need(isinstance(memory.get('ports', []), list) and all(
        isinstance(p, dict) and isinstance(p.get('id'), str) and isinstance(p.get('kind'), str)
        for p in memory.get('ports', [])), 'Each port needs string id and kind')
    ports = memory.get('ports', [])
    _need(all(p['kind'] in ('r', 'w', 'rw') for p in ports), 'Port kind must be r, w or rw')
    _need(len({p['id'] for p in ports}) == len(ports), 'Port ids must be unique')
    _need(all(p.get('domainRef') is None or isinstance(p['domainRef'], str) and p['domainRef']
              for p in ports), 'domainRef must be a non-empty string')
    _need(isinstance(memory.get('byteMask', False), bool), 'byteMask must be boolean')
    anchors = memory.get('sourceAnchors', [])
    _need(isinstance(anchors, list) and all(isinstance(a, str) and a.strip() for a in anchors),
          'sourceAnchors must contain source anchor strings')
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
        out.append(_item(OBLIGATION, 'mem_idle_retention', dict(writePorts=writes),
                         'without an accepted write or a specified reset or scrub, stored data is retained', anchors, 'unchanged'))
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
    cross = sorted({tuple(sorted((a['id'], b['id']))) for a in ports for b in ports
                    if 'w' in a['kind'] and a['id'] != b['id'] and a.get('domainRef') and b.get('domainRef')
                    and a['domainRef'] != b['domainRef']})
    for pair in cross:
        out.append(_item(GAP, 'mem_cross_domain_collision_undefined', dict(ports=list(pair)),
                         'collision timing between different clock domains is undefined; no common edge may be assumed', anchors))
    if memory.get('byteMask'):
        out.append(_item(OBLIGATION, 'mem_mask_isolation', dict(writePorts=writes), 'unmasked bytes keep their value',
                         anchors, 'unchanged'))
    out.extend(_memory_extension(memory, ports, reads, writes, anchors))
    if not anchors:
        for item in out:
            if item['group'] == OBLIGATION:
                item.update(group=UNKNOWN, kind=item['kind'] + '_unsourced', expected=None,
                            id='UNK-' + item['id'].split('-', 1)[1])
    return sorted(out, key=lambda r: (r['group'], r['kind'], json.dumps(r['scope'], sort_keys=True)))


def _digest(spec):
    return sha256(json.dumps(spec, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def build_record(kind, spec, snapshot_id, profile_id):
    """Candidate record bound to the exact spec, snapshot and profile it was expanded from."""
    if kind == 'fsm':
        items = fsm_obligations(spec, snapshot_id, profile_id)
    elif kind == 'memory':
        items = sorted(memory_obligations(spec) + memory_port_combinations(spec),
                       key=lambda r: (r['group'], r['kind'], json.dumps(r['scope'], sort_keys=True)))
    else:
        raise ValueError('kind must be fsm or memory')
    _need(isinstance(snapshot_id, str) and snapshot_id and isinstance(profile_id, str) and profile_id,
          'snapshotId and profileId are required')
    counts = {}
    digest = _digest(spec)
    for item in items:
        item.update(snapshotId=snapshot_id, profileId=profile_id, specDigest=digest)
        counts[item['group']] = counts.get(item['group'], 0) + 1
    return dict(kind=kind, snapshotId=snapshot_id, profileId=profile_id, specDigest=_digest(spec), counts=counts, items=items)


def record_status(record, spec, snapshot_id, profile_id):
    """'current' only if the record still matches the spec, snapshot and profile; otherwise 'stale' (never a pass)."""
    same = (record.get('specDigest'), record.get('snapshotId'), record.get('profileId')) == (_digest(spec), snapshot_id, profile_id)
    digest = _digest(spec)
    items = record.get('items')
    bound = isinstance(items, list) and all(isinstance(i, dict) and
        (i.get('specDigest'), i.get('snapshotId'), i.get('profileId')) ==
        (digest, snapshot_id, profile_id) for i in items)
    return 'current' if same and bound else 'stale'


def main(argv=None, out=None):
    import argparse
    import sys
    parser = argparse.ArgumentParser(description='Expand an FSM or memory spec description into candidate obligations')
    parser.add_argument('kind', choices=['fsm', 'memory'])
    parser.add_argument('spec', help='JSON file with the neutral spec description')
    parser.add_argument('--snapshot', required=True)
    parser.add_argument('--profile', required=True)
    args = parser.parse_args(argv)
    try:
        with open(args.spec, encoding='utf-8') as handle:
            spec = json.load(handle)
        record = build_record(args.kind, spec, args.snapshot, args.profile)
    except (OSError, ValueError) as error:
        print('error: %s' % error, file=sys.stderr)
        return 2
    print(json.dumps(record, ensure_ascii=False, indent=2), file=out or sys.stdout)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
