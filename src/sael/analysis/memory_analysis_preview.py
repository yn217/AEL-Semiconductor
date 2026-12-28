"""Read-only docs/42 §9.2 adapter from candidate records to the existing Core."""
from itertools import combinations

from sael.core import memory_contract as core
from sael.source.model_loader import load_memory_candidate

_KINDS = {'r': 'r', 'w': 'w', 'rw': 'rw', 'read': 'r', 'write': 'w', 'read_write': 'rw'}
_RELATIONS = {'same': core.SAME, 'same_address': core.SAME,
              'different_address_same_bank': core.SAME_BANK, 'same_bank_diff_address': core.SAME_BANK,
              'different_bank': core.OTHER_BANK, 'diff_bank': core.OTHER_BANK}


def preview_memory(records, memory_id, *, snapshot_id, profile_id, accesses=(), pre=None,
                   previous_output=None, common_edge=False, priority_scopes=None, bank_policy=None, lifecycle=None):
    """Analyze explicitly supplied accesses. Unknown vocabulary is never guessed.

    A missing write priority is retained as a diagnostic while the remaining
    valid structure is analyzed. Results are candidate expectations only.
    Optional priority_scopes binds a rule ID to a separately anchored bit or
    port priority scope without changing the candidate record contract.
    An optional bank_policy declares simultaneous per-bank capacity and priority.
    An optional lifecycle supplies a scoped initialization or reset event.
    """
    if not snapshot_id or not profile_id:
        return dict(status='unknown', reason='scope_undefined')
    if priority_scopes is not None and not isinstance(priority_scopes, dict):
        raise ValueError('priority_scopes must map rule IDs to scoped policies')
    if bank_policy is not None:
        if not isinstance(bank_policy, dict) or not bank_policy.get('snapshotId') or not bank_policy.get('profileId'):
            return dict(status='unknown', reason='bank_policy_scope_undefined')
        if (bank_policy['snapshotId'], bank_policy['profileId']) != (snapshot_id, profile_id):
            return dict(status='stale', reason='bank_policy_scope_mismatch')
    records = list(records)
    accepted, problems = load_memory_candidate(records, snapshot=snapshot_id, profile=profile_id)
    if any(p['code'] != 'PRIORITY_MISSING' for p in problems):
        return dict(status='blocked', diagnostics=problems)
    # The loader excludes a rule with missing priority. Retain it without
    # manufacturing a winner, after the remaining checks have succeeded.
    usable = accepted + [r for r in records if isinstance(r, dict)
                         and any(p['id'] == r.get('id') and p['code'] == 'PRIORITY_MISSING' for p in problems)]
    by_id = {r['id']: r for r in usable}
    mem = by_id.get(memory_id)
    if not mem or mem['kind'] != 'Memory':
        return dict(status='blocked', reason='memory_not_found')
    ports = []
    for ref in mem['portRefs']:
        p = by_id[ref]
        kind = _KINDS.get(p['portKind'])
        if kind is None:
            return dict(status='unknown', reason='port_kind_undefined', port=ref)
        ports.append(dict(id=ref, kind=kind, domainRef=p['domainRef'],
                          readLatency=p['readLatency'], writeMaskGranularity=p['writeMaskGranularity']))
    port_map = {p['id']: p for p in ports}
    mapping = mem['addressMapping']
    model = dict(depth=mem['depth'], width=mem['width'], bankCount=mem['bankCount'],
                 addressMapping=mapping if mapping in core.MAPPINGS else None,
                 ports=ports, sourceAnchors=mem['sourceAnchors'], collisionRules=[])
    unresolved, scope_evidence = [], {}
    for r in usable:
        if r['kind'] != 'CollisionRule' or r['instancePath'] != mem['instancePath'] or not set(r['portPair']) <= set(port_map):
            continue
        relation = _RELATIONS.get(r['addressRelation'])
        if relation is None:
            unresolved.append(dict(id=r['id'], field='addressRelation'))
            continue
        rule = dict(r, addressRelation=relation)
        scope = (priority_scopes or {}).get(r['id'])
        if scope is not None:
            if (not isinstance(scope, dict) or scope.get('scope') not in ('bit', 'port')
                    or (scope.get('snapshotId'), scope.get('profileId')) != (snapshot_id, profile_id)
                    or not isinstance(scope.get('sourceAnchors'), list) or not scope['sourceAnchors']
                    or not all(isinstance(a, str) and a for a in scope['sourceAnchors'])):
                unresolved.append(dict(id=r['id'], field='priorityScope'))
            else:
                rule.update(priorityScope=scope['scope'], priorityScopeAnchors=scope['sourceAnchors'])
                scope_evidence[r['id']] = dict(scope=scope['scope'], sourceAnchors=list(scope['sourceAnchors']))
        model['collisionRules'].append(rule)
    accesses = list(accesses)
    try:
        arbitration = lifecycle_evidence = None
        if lifecycle is not None:
            cycle, arbitration, lifecycle_evidence = core.expected_lifecycle_cycle(model, pre or {}, accesses, lifecycle,
                previous_output, snapshot_id, profile_id, bank_policy)
        elif bank_policy is not None:
            cycle, arbitration = core.expected_arbitrated_cycle(model, pre or {}, accesses, bank_policy,
                                                                previous_output, snapshot_id, profile_id)
        else:
            cycle = core.expected_cycle(model, pre or {}, accesses, previous_output, snapshot_id, profile_id)
        timing, checked = [], []
        for index, a in enumerate(accesses):
            port = port_map[a['port']]
            disposition = arbitration['requests'][index]['status'] if arbitration else 'assumed'
            if lifecycle_evidence and lifecycle_evidence['accessOrder'] in ('suppress', 'unknown'):
                disposition = 'rejected' if lifecycle_evidence['accessOrder'] == 'suppress' else 'unknown'
            checked.append(dict(port=a['port'], address=core.check_address(model, a.get('address')),
                                bankRow=core.bank_row(model, a.get('address')),
                                disposition=disposition,
                                mask=core.check_mask(model, port, a.get('mask')) if a['op'] == 'write' else None))
            if a['op'] == 'read' and disposition in ('accepted', 'assumed'):
                timing.append(dict(port=a['port'], **core.read_timing(
                    a.get('acceptCycle'), port_map[a['port']]['readLatency'], a.get('consumeCycle'))))
        pairs = []
        for a, b in combinations(accesses, 2):
            pa, pb = port_map[a['port']], port_map[b['port']]
            relation = core.classify_pair(model, a, b, pa, pb)
            priority = None
            if a['op'] == b['op'] == 'write':
                rule = core._rule_for(model, [a['port'], b['port']], core.SAME,
                                      ['write', 'write'], relation['maskRelation'], snapshot_id, profile_id)
                priority = core.diagnose_write_write(
                    model, a, b, priority=rule.get('priority') if rule and rule.get('priority') in (a['port'], b['port']) else None,
                    port_a=pa, port_b=pb,
                    anchors=rule.get('sourceAnchors') if rule else None)
            pairs.append(dict(ports=[a['port'], b['port']],
                              **relation,
                              domain=core.check_common_edge(pa, pb, common_edge),
                              writePriority=priority))
    except (ValueError, KeyError, TypeError) as exc:
        return dict(status='blocked', reason='invalid_access', detail=str(exc), diagnostics=problems)
    return dict(status='candidate', snapshotId=snapshot_id, profileId=profile_id, memoryId=memory_id,
                diagnostics=problems, unresolvedRules=unresolved, structural=core.check_memory(model),
                portCombinations=core.port_combinations(model), accesses=checked, pairs=pairs, readTiming=timing,
                cycle=cycle, priorityScopeEvidence=scope_evidence, bankArbitration=arbitration,
                lifecycleEvidence=lifecycle_evidence,
                reviewState='candidate', behaviorVerified=False)
