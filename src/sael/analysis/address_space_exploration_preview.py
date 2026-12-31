"""Scoped docs/50 §9.3 address-space candidates for 33–35 and 09 review."""
from hashlib import sha256
import json
from types import SimpleNamespace

from .address_space_exploration import explore
from .exploration_plan import new_cursor, page
from sael.combination.decision_table import case_id
from sael.combination.interaction_cases import register_address_space_candidates
from sael.verification.coverage_report import map_address_space_candidates


def preview_address_space(space, model, *, table_id, snapshot, profile, spec_version,
                          obligation_links=(), cursor=None, page_size=100):
    """Build unverified rows from specification data and explicitly supplied 09 links.

    Links are {id: obligation ID, candidateRefs: [...]} records. Only current,
    non-deprecated obligations can resolve. No link or expectation is inferred.
    """
    if not all(isinstance(v, str) and v for v in (snapshot, profile, spec_version)):
        return dict(status='unknown', reason='scope_undefined')
    if (not isinstance(space, dict) or
        (space.get('snapshotId'), space.get('profileId'), space.get('specVersion')) !=
            (snapshot, profile, spec_version) or
        (getattr(model, 'snapshot_id', None), getattr(model, 'profile', None)) != (snapshot, profile)):
        return dict(status='stale', reason='scope_mismatch')
    obligations = [o for o in model.by_kind.get('VerificationObligation', [])
                   if o.get('kind') == 'VerificationObligation'
                   and (o.get('snapshotId'), o.get('profileId'), o.get('specVersion')) ==
                       (snapshot, profile, spec_version) and o.get('lifecycle') != 'deprecated']
    result = explore(space)
    registration = register_address_space_candidates(result, obligation_links, profile, spec_version)
    registered = registration['registered']
    scoped_model = SimpleNamespace(profile=profile, by_kind={'VerificationObligation': obligations})
    mapping = map_address_space_candidates(scoped_model, registered)
    rows, registrations = [], {}
    for item in registered:
        if item['explorationState'] == 'not_applicable':
            continue
        selections = dict(addressKind=item['kind'], addressCandidate=item['id'])
        row_id = case_id(table_id, profile, selections)
        rows.append(dict(id=row_id, candidateId=item['id'], selections=selections,
                         specificationState=item['explorationState'], verified=False,
                         obligationRefs=list(item['obligationRefs']), traceRefs=[], evidenceRefs=[]))
        registrations[item['id']] = row_id
    revision = sha256(json.dumps([result, registered], sort_keys=True).encode()).hexdigest()
    plan = dict(id='address-' + table_id, revision=spec_version + ':' + snapshot + ':' + revision)
    queue, next_cursor = page(plan, cursor or new_cursor(plan['id'], plan['revision']), len(rows),
                              lambda i: rows[i]['candidateId'], size=page_size)
    return dict(status='candidate', exploration=result, registered=registered, decisionRows=rows,
                registrations=registrations, mapping=mapping, queue=queue, cursor=next_cursor,
                rejected=registration['rejected'], behaviorVerified=False)
