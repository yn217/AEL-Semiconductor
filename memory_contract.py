"""Core side of docs/42 §9.4: compare port combinations, pre/post memory and read responses (spec vs macro vs RTL).

Every field is judged here so the viewer only renders it. A value the spec does not fix is `unknown` (never a
guessed old/new/no-change, priority or bank mapping). Inputs are neutral dicts; no RTL or spec text is changed.
The record shapes are provisional (docs/42 §8: formal types/API are a separate review).
"""
from itertools import combinations_with_replacement

READ_RESULTS = ('old', 'new', 'no_change', 'undefined', 'unknown')
MAPPINGS = ('low_bits', 'high_bits')
SAME, SAME_BANK, OTHER_BANK, UNKNOWN = 'same_address', 'different_address_same_bank', 'different_bank', 'unknown'


def _need(condition, message):
    if not condition:
        raise ValueError(message)


def _is_int(value):
    return type(value) is int


def _check_memory(memory):
    _need(isinstance(memory, dict), 'Memory must be an object')
    _need(_is_int(memory.get('depth')) and memory['depth'] > 0 and _is_int(memory.get('width')) and memory['width'] > 0,
          'Memory depth and width must be positive integers')
    ports = memory.get('ports')
    _need(isinstance(ports, list) and ports and all(isinstance(p, dict) and isinstance(p.get('id'), str) and p.get('kind') in ('r', 'w', 'rw') for p in ports),
          'Each port needs a string id and kind r/w/rw')
    _need(len({p['id'] for p in ports}) == len(ports), 'Port ids must be unique')
    banks = memory.get('bankCount', 1)
    _need(_is_int(banks) and banks > 0 and memory['depth'] % banks == 0, 'bankCount must divide depth')
    mapping = memory.get('addressMapping')
    _need(mapping is None or mapping in MAPPINGS, 'Unknown addressMapping')


def _bank(memory, address):
    banks = memory.get('bankCount', 1)
    if banks == 1:
        return 0
    mapping = memory.get('addressMapping')
    if mapping == 'low_bits':
        return address % banks
    if mapping == 'high_bits':
        return address // (memory['depth'] // banks)
    return None


def address_relation(memory, first, second):
    """Same address / same bank / other bank; unknown when the bank mapping is not stated."""
    _check_memory(memory)
    for a in (first, second):
        _need(_is_int(a) and 0 <= a < memory['depth'], 'Address out of range')
    if first == second:
        return SAME
    b1, b2 = _bank(memory, first), _bank(memory, second)
    if b1 is None or b2 is None:
        return UNKNOWN
    return SAME_BANK if b1 == b2 else OTHER_BANK


def port_combinations(memory):
    """Every unordered port pair with the address relations that can occur; unstated bank mapping stays unknown."""
    _check_memory(memory)
    relations = [SAME]
    if memory['depth'] > 1:
        if memory.get('bankCount', 1) == 1:
            relations.append(SAME_BANK)
        elif memory.get('addressMapping'):
            relations += [SAME_BANK, OTHER_BANK]
        else:
            relations.append(UNKNOWN)
    return [dict(portPair=[a['id'], b['id']], addressRelation=r)
            for a, b in combinations_with_replacement(memory['ports'], 2) if a['id'] != b['id'] or a['kind'] == 'rw'
            for r in relations]


def _rule_for(memory, pair, relation):
    hits = [r for r in memory.get('collisionRules', [])
            if sorted(r.get('portPair', [])) == sorted(pair) and r.get('addressRelation') == relation]
    return hits[0] if len(hits) == 1 else None


def _apply_mask(old, new, mask, width):
    full = (1 << width) - 1
    return (old & ~mask & full) | (new & mask & full)


def expected_cycle(memory, pre, accesses, previous_output=None):
    """Expected post memory and read responses of one cycle from the spec rules; `unknown` where the spec is silent.

    pre: {address: value}; accesses: [{port, op: read|write, address, data?, mask?, domain?}].
    """
    _check_memory(memory)
    ports = {p['id']: p for p in memory['ports']}
    width, depth = memory['width'], memory['depth']
    for a in accesses:
        _need(a.get('port') in ports and a.get('op') in ('read', 'write'), 'Access needs a known port and op')
        _need(_is_int(a.get('address')) and 0 <= a['address'] < depth, 'Address out of range')
        if a['op'] == 'write':
            _need(_is_int(a.get('data')) and 0 <= a['data'] < (1 << width), 'Write data does not fit the width')
            _need(_is_int(a.get('mask', (1 << width) - 1)) and 0 <= a.get('mask', 0) < (1 << width), 'Mask does not fit the width')
    post = {addr: ('value', v) for addr, v in pre.items()}
    reads, notes = {}, []
    writes = [a for a in accesses if a['op'] == 'write']
    reads_in = [a for a in accesses if a['op'] == 'read']
    domains = {a.get('domain') for a in accesses}
    cross_domain = len(domains) > 1
    by_addr = {}
    for w in writes:
        by_addr.setdefault(w['address'], []).append(w)
    for addr, group in by_addr.items():
        current = pre.get(addr)
        if len(group) > 1:
            pair = [g['port'] for g in group[:2]]
            rule = _rule_for(memory, pair, SAME) if len(group) == 2 else None
            overlap = len(group) == 2 and (group[0].get('mask', -1) & group[1].get('mask', -1)) != 0
            if cross_domain:
                post[addr] = ('undefined', 'different clock domains collide: timing not defined')
            elif not overlap and len(group) == 2:
                merged = current if current is not None else 0
                for g in group:
                    merged = _apply_mask(merged, g['data'], g.get('mask', (1 << width) - 1), width)
                post[addr] = ('value', merged) if current is not None else ('unknown', 'pre value not given')
            elif rule and rule.get('priority') in pair and rule.get('sourceAnchors'):
                win = next(g for g in group if g['port'] == rule['priority'])
                post[addr] = ('value', _apply_mask(current if current is not None else 0, win['data'],
                                                   win.get('mask', (1 << width) - 1), width)) if current is not None \
                    else ('unknown', 'pre value not given')
            else:
                post[addr] = ('unknown', 'overlapping writes without a sourced priority')
                notes.append(dict(kind='write_priority_missing', address=addr, ports=sorted(g['port'] for g in group)))
        else:
            w = group[0]
            if current is None:
                full = w.get('mask', (1 << width) - 1) == (1 << width) - 1
                post[addr] = ('value', w['data']) if full else ('unknown', 'pre value not given for a partial write')
            else:
                post[addr] = ('value', _apply_mask(current, w['data'], w.get('mask', (1 << width) - 1), width))
    for r in reads_in:
        addr, key = r['address'], r['port']
        same = by_addr.get(addr)
        if not same:
            reads[key] = ('value', pre[addr]) if addr in pre else ('unknown', 'pre value not given')
            continue
        if cross_domain:
            reads[key] = ('undefined', 'different clock domains collide: timing not defined')
            continue
        rule = _rule_for(memory, [r['port'], same[0]['port']], SAME)
        result = rule.get('readResult') if rule and rule.get('sourceAnchors') else None
        if result == 'old':
            reads[key] = ('value', pre[addr]) if addr in pre else ('unknown', 'pre value not given')
        elif result == 'new':
            reads[key] = post[addr] if post[addr][0] == 'value' else ('unknown', 'post value is not known')
        elif result == 'no_change':
            reads[key] = ('value', previous_output) if previous_output is not None else ('unknown', 'previous output not given')
        elif result == 'undefined':
            reads[key] = ('undefined', 'spec states the result is undefined')
        else:
            reads[key] = ('unknown', 'same-address read result is not stated for this port pair')
            notes.append(dict(kind='read_result_missing', address=addr, ports=[r['port'], same[0]['port']]))
    return dict(post=post, reads=reads, notes=notes)


def _judge(expected, observed):
    if observed is None:
        return 'not_observed'
    if expected is None or expected[0] == 'unknown':
        return 'unknown'
    if expected[0] == 'undefined':
        return 'undefined_by_spec'
    return 'match' if observed == expected[1] else 'mismatch'


def compare_views(memory, cycle, observations, snapshot=None, profile=None):
    """Judge the spec expectation against named observations (e.g. macro, rtl). Evidence from another snapshot/profile is stale."""
    _need(isinstance(observations, dict), 'Observations must be an object')
    rows = []
    for source, obs in sorted(observations.items()):
        _need(isinstance(obs, dict), 'Each observation must be an object')
        stale = (snapshot is not None and obs.get('snapshot') != snapshot) or (profile is not None and obs.get('profile') != profile)
        for kind, expected in (('read', cycle['reads']), ('memory', cycle['post'])):
            for key in sorted(expected, key=str):
                value = obs.get('reads' if kind == 'read' else 'post', {}).get(key)
                rows.append(dict(source=source, kind=kind, key=key, expected=expected[key], observed=value,
                                 status='stale' if stale else _judge(expected[key], value)))
    return dict(rows=rows, notes=cycle['notes'], snapshot=snapshot, profile=profile)
