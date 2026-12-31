"""Combination exploration cells for a spec-side memory contract (docs/42 §9.3).

Input is a neutral dict taken from the specification (never RTL). Each output cell is a candidate registered for
the 33-35 exploration plan (see decision_table.memory_candidate_rows) and mapped to the 09 obligations of
fsm_memory_obligations. Categories with no obligation kind in 09 say so with obligationState='no_obligation_kind';
no obligation is invented. expectedDefinition is 'defined' only when a stated obligation (OBL-) is mapped; a gap
(GAP-) or no mapping leaves it unknown. Status values: unexplored (applicable, no current evidence), explored (a
ledger entry for the same snapshot/profile/instance), stale (ledger entry for another one), not_applicable
(structurally impossible, or the spec states the feature is absent with anchors) and unknown (the spec does not
say, or it both states and denies a feature). Nothing is excluded or filled in without a stated basis.
"""
from hashlib import sha256
from itertools import combinations, islice
import json

from fsm_memory_obligations import classify_accesses, memory_obligations, memory_port_combinations

UNKNOWN = 'unknown'
REACHABILITY_BASIS = 'the memory model has no initial state or transition relation (docs/35 section 6)'
OPEN_DEFAULT = 'the inputs this cell depends on'
PORT_KINDS = ('r', 'w', 'rw')

CATEGORIES = ('read_read', 'read_write', 'write_write', 'mask_all', 'mask_partial', 'mask_none',
              'init', 'reset', 'bank_conflict', 'address_first', 'address_last', 'address_out_of_range',
              'ecc_scrub_write')
OBLIGATION_KINDS = {
    'read_read': ('mem_port_combination',),
    'read_write': ('mem_same_address', 'mem_same_address_undefined', 'mem_same_address_update',
                   'mem_same_address_update_unknown', 'mem_read_output_hold', 'mem_cross_domain_collision_undefined',
                   'mem_domain_unknown'),
    'write_write': ('mem_write_collision', 'mem_write_collision_undefined', 'mem_cross_domain_collision_undefined',
                    'mem_domain_unknown'),
    'mask_all': (), 'mask_partial': ('mem_mask_isolation', 'mem_retention'), 'mask_none': (),
    'init': ('mem_initialization',), 'reset': (), 'bank_conflict': ('mem_bank_mapping_undefined',),
    'address_first': ('mem_boundary',), 'address_last': ('mem_boundary',),
    'address_out_of_range': ('mem_boundary', 'mem_out_of_range_undefined'), 'ecc_scrub_write': ()}
EXPECTATION_KINDS = {
    'read_write': ('mem_same_address', 'mem_same_address_update'), 'write_write': ('mem_write_collision',),
    'mask_partial': ('mem_mask_isolation',), 'init': ('mem_initialization',), 'address_first': ('mem_boundary',),
    'address_last': ('mem_boundary',), 'address_out_of_range': ('mem_boundary',)}
CONDITION_PORTS = {
    'read_read': 'reads', 'read_write': 'all', 'write_write': 'writes', 'mask_partial': 'writes',
    'mask_all': 'writes', 'mask_none': 'writes', 'bank_conflict': 'all', 'ecc_scrub_write': 'writes'}


def _pair_applies(category, ports, context):
    first, second = ports
    if category == 'write_write':
        return first in context['writeIds'] and second in context['writeIds']
    if category == 'read_write':
        return ((first in context['readIds'] and second in context['writeIds'])
                or (second in context['readIds'] and first in context['writeIds']))
    return False


def _selected(category, obligation, context):
    kind, scope = obligation['kind'], obligation['scope']
    if kind in ('mem_cross_domain_collision_undefined', 'mem_domain_unknown'):
        return _pair_applies(category, scope['ports'], context)
    if category == 'read_read':
        return kind == 'mem_port_combination' and set(scope.get('ports', [])) <= context['readIds']
    if category in ('address_first', 'address_last', 'address_out_of_range'):
        address = {'address_first': 0, 'address_last': context['depth'] - 1, 'address_out_of_range': context['depth']}
        return kind in OBLIGATION_KINDS[category] and scope.get('address') == address[category]
    return kind in OBLIGATION_KINDS[category]


def _cell(category, status, reason, anchors, obligations, context, identity):
    snapshot, profile, instance = identity
    seed = json.dumps([category, snapshot, profile, instance], ensure_ascii=False)
    selected = [o for o in obligations if _selected(category, o, context)]
    refs = sorted(o['id'] for o in selected)
    kinds = OBLIGATION_KINDS[category]
    state = 'no_obligation_kind' if not kinds else 'mapped' if refs else 'no_obligation_for_this_memory'
    stated = {o['kind'] for o in selected if o['id'].startswith('OBL-')}
    expected = EXPECTATION_KINDS.get(category, ())
    undecided = [o for o in selected if not o['id'].startswith('OBL-')]
    defined = bool(anchors) and bool(expected) and set(expected) <= stated and not undecided
    return dict(id='MEMX-' + sha256(seed.encode()).hexdigest()[:12].upper(), category=category, status=status,
                reason=reason, sourceAnchorRefs=sorted(anchors or []), snapshot=snapshot, profile=profile,
                instanceScope=instance, obligationRefs=refs, obligationState=state,
                reachability=UNKNOWN, reachabilityReason=REACHABILITY_BASIS,
                expectedDefinition='defined' if defined else UNKNOWN,
                expectedBasis='stated obligation' if defined else 'no stated expectation for this cell',
                reviewState='candidate', generated=True)


def _check_fields(memory):
    for key in ('snapshot', 'profile', 'instance', 'initializationPolicy', 'resetPolicy', 'outOfRangePolicy',
                'writeCollisionPolicy'):
        if memory.get(key) is not None and not (isinstance(memory[key], str) and memory[key]):
            raise ValueError(key + ' must be a non-empty string or absent')
    for key in ('byteMask', 'ecc', 'scrub'):
        if memory.get(key) is not None and type(memory[key]) is not bool:
            raise ValueError(key + ' must be true, false or absent')
    if memory.get('sameAddressPolicy') not in (None, 'old', 'new', 'no_change'):
        raise ValueError('sameAddressPolicy must be old, new, no_change or absent')
    if memory.get('sameAddressWriteResult') not in (None, 'written', 'not_written'):
        raise ValueError('sameAddressWriteResult must be written, not_written or absent')
    anchors = memory.get('sourceAnchors')
    if anchors is not None and not (isinstance(anchors, list) and all(isinstance(a, str) and a for a in anchors)):
        raise ValueError('sourceAnchors must be a list of anchor strings or absent')
    ports = memory.get('ports', [])
    for port in ports if isinstance(ports, list) else []:
        if isinstance(port, dict) and port.get('domainRef') is not None and not isinstance(port['domainRef'], str):
            raise ValueError('domainRef must be a string or absent')


def explore_memory(memory, ledger=None):
    """ledger: list of {category, snapshot, profile, instance?} evidence entries from real runs."""
    if not isinstance(memory, dict):
        raise ValueError('Memory must be an object')
    if ledger is not None and not (isinstance(ledger, list) and all(isinstance(e, dict) for e in ledger)):
        raise ValueError('Ledger must be a list of objects')
    if ledger is not None and any(e.get('category') not in CATEGORIES for e in ledger):
        raise ValueError('Ledger entry has an unknown category')
    snapshot, profile, instance = memory.get('snapshot'), memory.get('profile'), memory.get('instance')
    absent = memory.get('absentFeatures', {})
    if not isinstance(absent, dict) or any(not isinstance(v, list) or not all(isinstance(a, str) and a for a in v)
                                          for v in absent.values()):
        raise ValueError('absentFeatures must map features to anchor lists')
    _check_fields(memory)
    count = memory.get('bankCount')
    base = memory if 'bankCount' not in memory or (type(count) is int and count >= 1) else {
        k: v for k, v in memory.items() if k != 'bankCount'}
    obligations = memory_obligations(base) + memory_port_combinations(base)
    depth = memory['depth']
    anchors = memory.get('sourceAnchors')
    ports = memory.get('ports', [])
    if any(p['kind'] not in PORT_KINDS for p in ports):
        raise ValueError('Port kind must be r, w or rw')
    if len({p['id'] for p in ports}) != len(ports):
        raise ValueError('Port ids must be unique')
    has_ports = bool(ports)
    reads = [p for p in ports if 'r' in p['kind']]
    writes = [p for p in ports if 'w' in p['kind']]
    rw_pair = any(r['id'] != w['id'] for r in reads for w in writes)
    context = dict(depth=depth, readIds=frozenset(p['id'] for p in reads),
                   writeIds=frozenset(p['id'] for p in writes))
    identity = (snapshot, profile, instance)
    byte_mask = memory.get('byteMask')
    bank_count = memory.get('bankCount')
    ecc = memory.get('ecc')
    init_policy = memory.get('initializationPolicy')
    reset_policy = memory.get('resetPolicy')

    def cell(category, status, reason):
        return _cell(category, status, reason, anchors, obligations, context, identity)

    def gate(category, applicable, feature=None, why='', open_q=OPEN_DEFAULT, present=False):
        """applicable: True / False (structurally impossible) / None (the spec does not say)."""
        if feature and absent.get(feature):
            if present:
                return cell(category, 'unknown', 'spec both states and denies ' + feature)
            return _cell(category, 'not_applicable', 'spec states ' + feature + ' is absent', absent[feature],
                         obligations, context, identity)
        if applicable is None:
            return cell(category, 'unknown', 'spec does not state ' + open_q)
        if applicable is False:
            return cell(category, 'not_applicable', why)
        return cell(category, 'unexplored', '')

    def ports_need(ok):
        return None if not has_ports else ok

    if not has_ports:
        read_write = None
    elif not reads or not writes:
        read_write = False
    elif rw_pair:
        read_write = True
    else:
        read_write = None

    if type(bank_count) is not int or bank_count < 1:
        bank = None
    elif bank_count == 1:
        bank = False
    else:
        bank = ports_need(len(ports) > 1)

    if ecc is True:
        ecc_write = ports_need(bool(writes))
    elif ecc is False:
        ecc_write = False if memory.get('scrub') is False else None
    else:
        ecc_write = None

    mask = None if byte_mask is None else (False if not byte_mask else ports_need(bool(writes)))
    cells = [
        gate('read_read', ports_need(len(reads) > 1), why='fewer than two read ports'),
        gate('read_write', read_write, why='no read port or no write port',
             open_q='whether one rw port can read and write in the same cycle'),
        gate('write_write', ports_need(len(writes) > 1), why='fewer than two write ports'),
        *[gate(c, mask, 'byteMask', 'no byte mask or no write port', 'byteMask', bool(byte_mask))
          for c in ('mask_all', 'mask_partial', 'mask_none')],
        gate('init', None if init_policy is None else True, 'initialization', open_q='initializationPolicy',
             present=init_policy is not None),
        gate('reset', None if reset_policy is None else True, 'reset', open_q='resetPolicy',
             present=reset_policy is not None),
        gate('bank_conflict', bank, 'bank', 'single bank, or fewer than two ports', 'a valid bankCount',
             type(bank_count) is int and bank_count > 1),
        gate('address_first', True),
        gate('address_last', True),
        gate('address_out_of_range', True),
        gate('ecc_scrub_write', ecc_write, 'ecc', 'no ECC or no write port', 'ECC and scrub', ecc is True),
    ]
    selected_ports = {'reads': [p['id'] for p in reads], 'writes': [p['id'] for p in writes],
                      'all': [p['id'] for p in ports]}
    for item in cells:
        item['division'] = dict(
            condition=selected_ports[CONDITION_PORTS[item['category']]] if item['category'] in CONDITION_PORTS else [],
            action=item['category'],
            resource=dict(bankCount=bank_count if type(bank_count) is int else None, ports=len(ports)),
            time=dict(readLatency={p['id']: p.get('readLatency') for p in reads}))
    for item in cells:
        if item['status'] != 'unexplored':
            continue
        entries = [e for e in (ledger or []) if e.get('category') == item['category']]
        if not entries:
            continue
        if not (snapshot and profile):
            item['reason'] = 'snapshot/profile identity required to match evidence'
        elif any(e.get('snapshot') == snapshot and e.get('profile') == profile and e.get('instance') == instance
                 for e in entries):
            item['status'] = 'explored'
        elif any(e.get('snapshot') and e.get('profile') for e in entries):
            item['status'] = 'stale'
            item['reason'] = 'evidence belongs to another snapshot or profile'
        else:
            item['reason'] = 'evidence lacks snapshot/profile identity'
    return cells


def summarize(cells):
    counts = {}
    for cell in cells:
        counts[cell['status']] = counts.get(cell['status'], 0) + 1
    return dict(total=len(cells), byStatus=counts)


def port_pair_targets(memory, *, limit=500, offset=0, ledger=None):
    """Enumerate concrete port pairs separately from category-level exploration.

    A category ledger cannot establish that a particular pair was explored.
    No addresses, timing or expected values are inferred for these targets.
    """
    if type(limit) is not int or not 1 <= limit <= 5000 or type(offset) is not int or offset < 0:
        raise ValueError('Invalid port-pair page')
    cells = {c['category']: c for c in explore_memory(memory)}
    ports = memory.get('ports', [])
    obligations = memory_obligations(memory) + memory_port_combinations(memory)
    identity = [memory.get(k) for k in ('snapshot', 'profile', 'instance')]
    by_pair = {}
    for obligation in obligations:
        pair = obligation['scope'].get('ports', [])
        by_pair.setdefault(frozenset(pair), []).append(obligation)
    if ledger is not None and not (isinstance(ledger, list) and all(isinstance(e, dict) for e in ledger)):
        raise ValueError('Ledger must be a list of objects')
    explored_ids = {e.get('targetId') for e in ledger or [] if isinstance(e.get('targetId'), str)
                    and isinstance(e.get('runId'), str) and e['runId'].strip()
                    and isinstance(e.get('evidenceRefs'), list) and e['evidenceRefs']
                    and all(isinstance(ref, str) and ref.strip() for ref in e['evidenceRefs'])
                    and [e.get(k) for k in ('snapshot', 'profile', 'instance')] == identity and all(identity)}

    def targets():
        for first, second in combinations(sorted(ports, key=lambda p: p['id']), 2):
            for category, pair in [('read_read', (first, second)), ('write_write', (first, second)),
                                   ('read_write', (first, second)), ('read_write', (second, first))]:
                a, b = pair
                ops = {'read_read': ('r', 'r'), 'write_write': ('w', 'w'), 'read_write': ('r', 'w')}[category]
                if ops[0] not in a['kind'] or ops[1] not in b['kind']:
                    continue
                ids = [a['id'], b['id']]
                seed = json.dumps([identity, category, ids], ensure_ascii=False, separators=(',', ':'))
                tid = 'MEMP-' + sha256(seed.encode()).hexdigest()[:16].upper()
                refs = sorted(o['id'] for o in by_pair.get(frozenset(ids), [])
                              if o['kind'] in OBLIGATION_KINDS[category])
                base = cells[category]
                explored = tid in explored_ids
                yield dict(base, id=tid, status='explored' if explored else 'unexplored',
                           reason='specific pair evidence' if explored else 'no evidence for this port pair',
                           obligationRefs=refs, obligationState='mapped' if refs else 'no_obligation_for_this_memory',
                           expectedDefinition=UNKNOWN, expectedBasis='pair expectation not evaluated',
                           division=dict(base['division'], condition=ids, operations=list(ops)))

    page = list(islice(targets(), offset, offset + limit + 1))
    more = len(page) > limit
    return dict(targets=page[:limit], nextOffset=offset + limit if more else None)


def access_pair_candidate(memory, first, second):
    """Classify an explicitly supplied pair of port accesses as a draft target.

    Address and mask relations are structural. Different or missing domains do
    not establish a common edge or a collision result.
    """
    obligations = memory_port_combinations(memory)
    ports = {p['id']: p for p in memory.get('ports', [])}
    if len(ports) != len(memory.get('ports', [])) or any(p.get('kind') not in PORT_KINDS for p in ports.values()):
        raise ValueError('Port IDs must be distinct and port kinds valid')
    for access in (first, second):
        if (not isinstance(access, dict) or not isinstance(access.get('portRef'), str)
                or access['portRef'] not in ports):
            raise ValueError('Access needs a declared portRef')
        op = access.get('op')
        if op not in ('read', 'write') or op[0] not in ports[access['portRef']]['kind']:
            raise ValueError('Access is not supported by its port')
    if first['portRef'] == second['portRef']:
        raise ValueError('A port pair requires distinct ports')
    relation = classify_accesses(memory, first, second)
    p1, p2 = (ports[a['portRef']] for a in (first, second))
    d1, d2 = p1.get('domainRef'), p2.get('domainRef')
    timing = 'same_domain' if d1 and d2 and d1 == d2 else 'unknown'
    category = {'readread': 'read_read', 'readwrite': 'read_write',
                'writeread': 'read_write', 'writewrite': 'write_write'}[first['op'] + second['op']]
    pair = {first['portRef'], second['portRef']}
    refs = sorted(o['id'] for o in obligations if set(o['scope'].get('ports', [])) == pair)
    identity = [memory.get(k) for k in ('snapshot', 'profile', 'instance')] + [first, second]
    digest = sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16].upper()
    return dict(id='MEMP-' + digest, category=category, accesses=[dict(first), dict(second)],
                relation=relation, timing=timing, obligationRefs=refs, status='unexplored',
                expectedDefinition='unknown', reachability='unknown', reviewState='candidate',
                snapshot=memory.get('snapshot'), profile=memory.get('profile'), instanceScope=memory.get('instance'))
