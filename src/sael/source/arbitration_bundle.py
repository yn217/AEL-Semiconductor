"""Read-only, explicitly scoped docs/43 §9.1 candidate data bundle."""
from copy import deepcopy

from sael.source.model_loader import check_arbitration_contract


def build_arbitration_bundle(records, arbiter_id, grant_ids, *, snapshot_id, profile,
                             anchor_ids=None, instance_paths=None, grant_bindings=None):
    """Bind selected grants to one arbiter without inferring an absent arbiterRef.

    The caller supplies the association because GrantRecord has no arbiterRef.
    Unknown fields and the original approval states are preserved.
    """
    if not snapshot_id or not profile:
        return dict(status='unknown', reason='scope_undefined')
    records = list(records)
    result = check_arbitration_contract(records, snapshot_id=snapshot_id, profile=profile,
                                        anchor_ids=anchor_ids, instance_paths=instance_paths)
    if result['findings']:
        return dict(status='blocked', findings=result['findings'], unresolved=result['unresolved'])
    by_id = {r['id']: r for r in records if r['id'] in result['accepted']}
    arbiter = by_id.get(arbiter_id)
    if not arbiter or arbiter['kind'] != 'Arbiter':
        return dict(status='blocked', reason='arbiter_not_found')
    ids = list(grant_ids)
    if len(set(ids)) != len(ids):
        return dict(status='blocked', reason='duplicate_grant')
    grants = []
    owners = {}
    for candidate in by_id.values():
        if candidate['kind'] == 'Arbiter':
            for requester in candidate['requesterRefs']:
                owners.setdefault((tuple(candidate['instancePath']), requester), []).append(candidate['id'])
    for rid in ids:
        grant = by_id.get(rid)
        if not grant or grant['kind'] != 'GrantRecord':
            return dict(status='blocked', reason='grant_not_found', id=rid)
        if grant['instancePath'] != arbiter['instancePath']:
            return dict(status='blocked', reason='grant_instance_mismatch', id=rid)
        if grant['requesterRef'] not in arbiter['requesterRefs']:
            return dict(status='blocked', reason='grant_requester_outside_arbiter', id=rid)
        possible = owners.get((tuple(grant['instancePath']), grant['requesterRef']), [])
        binding = (grant_bindings or {}).get(rid)
        if binding is not None:
            refs = binding.get('sourceAnchors') if isinstance(binding, dict) else None
            if (not isinstance(binding, dict) or binding.get('arbiterId') != arbiter_id
                    or (binding.get('snapshotId'), binding.get('profile')) != (snapshot_id, profile)
                    or not isinstance(refs, list) or not refs or anchor_ids is None
                    or any(not isinstance(ref, str) or ref not in anchor_ids for ref in refs)):
                return dict(status='blocked', reason='grant_binding_unresolved', id=rid)
        elif len(possible) != 1:
            return dict(status='blocked', reason='grant_arbiter_ambiguous', id=rid, candidates=sorted(possible))
        owner = grant['lockOwner']
        if owner['state'] == 'specified' and owner['value'] not in arbiter['requesterRefs']:
            return dict(status='blocked', reason='lock_owner_outside_arbiter', id=rid)
        for field in ('pointerPre', 'pointerPost'):
            value = grant[field]
            if value['state'] == 'specified' and value['value'] >= len(arbiter['requesterRefs']):
                return dict(status='blocked', reason='pointer_outside_arbiter', id=rid, field=field)
        grants.append(grant)
    ref = arbiter['fairnessRef']
    fairness = by_id.get(ref['value']) if ref['state'] == 'specified' else None
    selected = {arbiter_id, *ids}
    if fairness:
        selected.add(fairness['id'])
    return dict(status='candidate', snapshotId=snapshot_id, profile=profile,
                arbiter=deepcopy(arbiter), fairness=deepcopy(fairness), grants=deepcopy(grants),
                unresolved=[u for u in result['unresolved'] if u['id'] in selected],
                behaviorVerified=False)
