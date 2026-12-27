"""Combination exploration cells for a spec-side memory contract (docs/42 §9.3).

Input is a neutral dict taken from the specification (never RTL). Each output cell is a candidate registered for
the 33-35 exploration plan (see decision_table.memory_candidate_rows) and mapped to the 09 obligation kinds of
fsm_memory_obligations. Categories with no obligation kind in 09 (read_read, init, reset, bank_conflict,
ecc_scrub_write) say so with obligationState='no_obligation_kind'; no obligation is invented. Status values:
unexplored (applicable, no current evidence), explored (a ledger entry for the same snapshot/profile),
stale (ledger entry for another snapshot/profile), not_applicable (structurally impossible, or the spec states
the feature is absent with anchors) and unknown (the spec does not say). Nothing is excluded or filled in
without a stated basis.
"""
from hashlib import sha256
import json

from fsm_memory_obligations import memory_obligations

UNKNOWN = 'unknown'
REACHABILITY_BASIS = 'the memory model has no initial state or transition relation (docs/35 section 6)'

CATEGORIES = ('read_read', 'read_write', 'write_write', 'mask_all', 'mask_partial', 'mask_none',
              'init', 'reset', 'bank_conflict', 'address_first', 'address_last', 'address_out_of_range',
              'ecc_scrub_write')
OBLIGATION_KINDS = {
    'read_read': (), 'read_write': ('mem_same_address', 'mem_same_address_undefined'),
    'write_write': ('mem_write_collision', 'mem_write_collision_undefined'),
    'mask_all': ('mem_mask_isolation',), 'mask_partial': ('mem_mask_isolation',), 'mask_none': ('mem_mask_isolation',),
    'init': (), 'reset': (), 'bank_conflict': (),
    'address_first': ('mem_boundary',), 'address_last': ('mem_boundary',),
    'address_out_of_range': ('mem_boundary', 'mem_out_of_range_undefined'), 'ecc_scrub_write': ()}


def _cell(category, status, reason, anchors, obligations, snapshot, profile):
    seed = json.dumps([category, snapshot, profile], ensure_ascii=False)
    kinds = OBLIGATION_KINDS[category]
    refs = sorted(o['id'] for o in obligations if o['kind'] in kinds)
    state = 'no_obligation_kind' if not kinds else 'mapped' if refs else 'no_obligation_for_this_memory'
    return dict(id='MEMX-' + sha256(seed.encode()).hexdigest()[:12].upper(), category=category, status=status,
                reason=reason, sourceAnchorRefs=sorted(anchors or []),
                obligationRefs=refs, obligationState=state,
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
    snapshot, profile = memory.get('snapshot'), memory.get('profile')
    absent = memory.get('absentFeatures', {})
    if not isinstance(absent, dict) or any(not isinstance(v, list) or not all(isinstance(a, str) and a for a in v)
                                          for v in absent.values()):
        raise ValueError('absentFeatures must map features to anchor lists')
    count = memory.get('bankCount')
    obligations = memory_obligations(memory if 'bankCount' not in memory or (type(count) is int and count >= 1)
                                     else {k: v for k, v in memory.items() if k != 'bankCount'})
    anchors = memory.get('sourceAnchors')
    ports = memory.get('ports', [])
    reads = [p for p in ports if 'r' in p['kind']]
    writes = [p for p in ports if 'w' in p['kind']]

    def gate(category, applicable, feature=None, why=''):
        """applicable: True / False (structurally impossible) / None (spec silent)."""
        if feature and absent.get(feature):
            return _cell(category, 'not_applicable', 'spec states ' + feature + ' is absent', absent[feature],
                         obligations, snapshot, profile)
        if applicable is None:
            return _cell(category, 'unknown', 'spec does not state ' + why, anchors, obligations, snapshot, profile)
        if applicable is False:
            return _cell(category, 'not_applicable', why, anchors, obligations, snapshot, profile)
        return _cell(category, 'unexplored', '', anchors, obligations, snapshot, profile)

    byte_mask = memory.get('byteMask')
    bank_count = memory.get('bankCount')
    ecc = memory.get('ecc')
    cells = [
        gate('read_read', len(reads) > 1, why='fewer than two read ports'),
        gate('read_write', bool(reads and writes), why='needs a read and a write port'),
        gate('write_write', len(writes) > 1, why='fewer than two write ports'),
        *[gate(c, None if byte_mask is None else (bool(byte_mask) and bool(writes)), 'byteMask',
               'byteMask' if byte_mask is None else 'no byte mask or no write port')
          for c in ('mask_all', 'mask_partial', 'mask_none')],
        gate('init', None if memory.get('initializationPolicy') is None else True, why='initializationPolicy'),
        gate('reset', None if memory.get('resetPolicy') is None else True, why='resetPolicy'),
        gate('bank_conflict', None if type(bank_count) is not int else bank_count > 1, 'bank',
             'bankCount' if type(bank_count) is not int else 'single bank'),
        gate('address_first', True),
        gate('address_last', True),
        gate('address_out_of_range', True),
        gate('ecc_scrub_write', None if ecc is None else bool(ecc) and bool(writes), 'ecc',
             'ecc' if ecc is None else 'no ECC or no write port'),
    ]
    for cell in cells:
        if cell['status'] != 'unexplored':
            continue
        entries = [e for e in (ledger or []) if e.get('category') == cell['category']]
        if snapshot and profile and any(e.get('snapshot') == snapshot and e.get('profile') == profile for e in entries):
            cell['status'] = 'explored'
        elif entries and snapshot and profile:
            cell['status'] = 'stale'
            cell['reason'] = 'evidence belongs to another snapshot or profile'
        elif entries:
            cell['reason'] = 'snapshot/profile identity required to match evidence'
    return cells


def summarize(cells):
    counts = {}
    for cell in cells:
        counts[cell['status']] = counts.get(cell['status'], 0) + 1
    return dict(total=len(cells), byStatus=counts)
