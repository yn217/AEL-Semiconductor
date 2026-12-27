"""Scoped §51.9.3 preview using the existing ordering candidate registry."""
from hashlib import sha256
import json

from .transaction_ordering import register_loaded_contract, map_obligations, summarize
from .exploration_plan import new_cursor, page
from sael.combination.interaction_cases import plan_ordering_candidates
from sael.verification.coverage_report import map_ordering_candidates_to_obligations


def preview_ordering(contract, obligations, *, table_id, snapshot, profile,
                     declarations=None, evidence=None, cursor=None, page_size=100):
    """Register only the selected contract's conditions. Evidence must carry its scope.

    Evidence is keyed by condition and contains contractId, snapshotId, profileId, ref.
    An old or foreign evidence reference never marks a condition explored.
    """
    if not all(isinstance(v, str) and v for v in (snapshot, profile)):
        return dict(status='unknown', reason='scope_undefined')
    if not isinstance(contract, dict) or contract.get('kind') != 'TransactionContract':
        return dict(status='unknown', reason='contract_missing')
    if (contract.get('baseSnapshotId'), contract.get('profileId')) != (snapshot, profile):
        return dict(status='stale', reason='scope_mismatch')
    cid = contract['id']
    explored, rejected = {}, []
    for condition, item in (evidence or {}).items():
        if not isinstance(item, dict) or (item.get('contractId'), item.get('snapshotId'), item.get('profileId')) != (cid, snapshot, profile):
            rejected.append(dict(condition=condition, reason='scope_mismatch'))
        elif not isinstance(item.get('ref'), str) or not item['ref']:
            rejected.append(dict(condition=condition, reason='evidence_missing'))
        else:
            explored[condition] = item['ref']
    candidates = register_loaded_contract({cid: contract}, cid, declarations, explored)
    candidates = map_obligations(candidates, obligations)
    plan = plan_ordering_candidates(table_id, cid, profile, snapshot, candidates, page_size=page_size)
    links = {c['id']: c['obligationIds'] for c in candidates if c['id'] in plan['registrations']}
    mapping = map_ordering_candidates_to_obligations(plan['registrations'], links, obligations, profile, snapshot)
    for row in plan['rows']:
        row['obligationRefs'] = list(links[row['candidateId']])
    revision = sha256(json.dumps([candidates, mapping], sort_keys=True).encode()).hexdigest()
    queue_plan = dict(id='ordering-' + table_id + '-' + cid, revision=snapshot + ':' + profile + ':' + revision)
    queue, next_cursor = page(queue_plan, cursor or new_cursor(queue_plan['id'], queue_plan['revision']),
                              len(plan['rows']), lambda i: plan['rows'][i], size=page_size)
    return dict(status='candidate', candidates=candidates, rows=plan['rows'], registrations=plan['registrations'],
                interactions=plan['interactions'], mapping=mapping, summary=summarize(candidates, profile, snapshot),
                queue=queue, cursor=next_cursor, rejected=rejected, behaviorVerified=False)
