"""Combination exploration cells for a spec-side memory contract (docs/42 §9.3).

Input is a neutral dict taken from the specification (never RTL). Each output cell is a candidate registered for
the 33-35 exploration plan (see decision_table.memory_candidate_rows) and mapped to the 09 obligations of
fsm_memory_obligations. Categories with no obligation kind in 09 (reset, ecc_scrub_write) say so with
obligationState='no_obligation_kind'; no obligation is invented. Status values: unexplored (applicable, no
current evidence), explored (a ledger entry for the same snapshot/profile), stale (ledger entry for another
snapshot/profile), not_applicable (structurally impossible, or the spec states the feature is absent with
anchors) and unknown (the spec does not say). Nothing is excluded or filled in without a stated basis.
"""
from hashlib import sha256
import json

from fsm_memory_obligations import memory_obligations, memory_port_combinations

UNKNOWN = 'unknown'
REACHABILITY_BASIS = 'the memory model has no initial state or transition relation (docs/35 section 6)'
PORT_KINDS = ('r', 'w', 'rw')
PORT_BASIS = 'needs a read and a write port on distinct ports (docs/42 section 3 and 9.2 port combinations)'

CATEGORIES = ('read_read', 'read_write', 'write_write', 'mask_all', 'mask_partial', 'mask_none',
              'init', 'reset', 'bank_conflict', 'address_first', 'address_last', 'address_out_of_range',
              'ecc_scrub_write')
OBLIGATION_KINDS = {
    'read_read': ('mem_port_combination',), 'read_write': ('mem_same_address', 'mem_same_address_undefined'),
    'write_write': ('mem_write_collision', 'mem_write_collision_undefined'),
    'mask_all': ('mem_mask_isolation',), 'mask_partial': ('mem_mask_isolation',), 'mask_none': ('mem_mask_isolation',),
    'init': ('mem_initialization',), 'reset': (), 'bank_conflict': ('mem_bank_mapping_undefined',),
    'address_first': ('mem_boundary',), 'address_last': ('mem_boundary',),
    'address_out_of_range': ('mem_boundary', 'mem_out_of_range_undefined'), 'ecc_scrub_write': ()}


def _selected(category, obligation, depth):
    kind, scope = obligation['kind'], obligation['scope']
    if category == 'read_read':
        return kind == 'mem_port_combination' and scope.get('operations') == ['read']
    if category in ('address_first', 'address_last', 'address_out_of_range'):
        address = {'address_first': 0, 'address_last': depth - 1, 'address_out_of_range': depth}[category]
        return kind in OBLIGATION_KINDS[category] and scope.get('address') == address
    return kind in OBLIGATION_KINDS[category]


def _cell(category, status, reason, anchors, obligations, depth, identity):
    snapshot, profile, instance = identity
    seed = json.dumps([category, snapshot, profile, instance], ensure_ascii=False)
    refs = sorted(o['id'] for o in obligations if _selected(category, o, depth))
    kinds = OBLIGATION_KINDS[category]
    state = 'no_obligation_kind' if not kinds else 'mapped' if refs else 'no_obligation_for_this_memory'
    return dict(id='MEMX-' + sha256(seed.encode()).hexdigest()[:12].upper(), category=category, status=status,
                reason=reason, sourceAnchorRefs=sorted(anchors or []), snapshot=snapshot, profile=profile,
                instanceScope=instance, obligationRefs=refs, obligationState=state,
                reachability=UNKNOWN, reachabilityReason=REACHABILITY_BASIS,
                expectedDefinition='defined' if state == 'mapped' else UNKNOWN,
                reviewState='candidate', generated=True)


def explore_memory(memory, ledger=None):
    """ledger: list of {category, snapshot, profile} evidence entries from real runs."""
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
    count = memory.get('bankCount')
    base = memory if 'bankCount' not in memory or (type(count) is int and count >= 1) else {
        k: v for k, v in memory.items() if k != 'bankCount'}
    obligations = memory_obligations(base) + memory_port_combinations(base)
    depth = memory['depth']
    anchors = memory.get('sourceAnchors')
    has_ports = 'ports' in memory
    ports = memory.get('ports', [])
    if any(p['kind'] not in PORT_KINDS for p in ports):
        raise ValueError('Port kind must be r, w or rw')
    reads = [p for p in ports if 'r' in p['kind']]
    writes = [p for p in ports if 'w' in p['kind']]
    identity = (snapshot, profile, instance)

    def cell(category, status, reason):
        return _cell(category, status, reason, anchors, obligations, depth, identity)

    def gate(category, applicable, feature=None, why=''):
        """applicable: True / False (structurally impossible) / None (spec silent)."""
        if feature and absent.get(feature):
            return _cell(category, 'not_applicable', 'spec states ' + feature + ' is absent', absent[feature],
                         obligations, depth, identity)
        if applicable is None:
            return cell(category, 'unknown', 'spec does not state ' + why)
        if applicable is False:
            return cell(category, 'not_applicable', why)
        return cell(category, 'unexplored', '')

    def ports_need(ok):
        return None if not has_ports else ok

    rw_pair = any(r['id'] != w['id'] for r in reads for w in writes)
    byte_mask = memory.get('byteMask')
    bank_count = memory.get('bankCount')
    ecc = memory.get('ecc')
    cells = [
        gate('read_read', ports_need(len(reads) > 1), why='fewer than two read ports'),
        gate('read_write', ports_need(rw_pair), why=PORT_BASIS),
        gate('write_write', ports_need(len(writes) > 1), why='fewer than two write ports'),
        *[gate(c, None if byte_mask is None else (False if not byte_mask else ports_need(bool(writes))), 'byteMask',
               'byteMask' if byte_mask is None else 'no byte mask or no write port')
          for c in ('mask_all', 'mask_partial', 'mask_none')],
        gate('init', None if memory.get('initializationPolicy') is None else True, 'initialization',
             'initializationPolicy'),
        gate('reset', None if memory.get('resetPolicy') is None else True, 'reset', 'resetPolicy'),
        gate('bank_conflict', None if type(bank_count) is not int else bank_count > 1, 'bank',
             'bankCount' if type(bank_count) is not int else 'single bank'),
        gate('address_first', True),
        gate('address_last', True),
        gate('address_out_of_range', True),
        gate('ecc_scrub_write', None if ecc is None else False if not ecc else ports_need(bool(writes)), 'ecc',
             'ecc' if ecc is None else 'no ECC or no write port'),
    ]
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
