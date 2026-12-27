"""Scoped docs/44 §9.3 registration using the existing configuration explorer."""
from hashlib import sha256
import json
from types import SimpleNamespace

from sael.analysis.configuration_exploration import explore
from sael.analysis.exploration_plan import new_cursor, page
from sael.combination.interaction_cases import register_configuration_candidates
from sael.combination.decision_table import configuration_candidate_rows, case_id
from sael.verification.coverage_report import map_configuration_candidates


def preview_configuration(parameters, constraints, instances, obligation_links, model, *,
                          table_id, snapshot_id, profile_id, cursor=None, page_size=100, evaluated=()):
    """Register candidates and explicit §09 links for one snapshot/profile.

    obligation_links supplies parameterRefs and optional candidateKinds for
    actual obligation IDs. It cannot establish execution or approval.
    """
    if not snapshot_id or not profile_id or getattr(model, 'profile', None) != profile_id:
        return dict(status='unknown', reason='scope_undefined_or_mismatched')
    known, rejected = {}, []
    for ob in model.by_kind.get('VerificationObligation', []):
        if (ob.get('profileId') != profile_id or ob.get('snapshotId') != snapshot_id
                or ob.get('lifecycle') == 'deprecated'):
            rejected.append(ob.get('id'))
        else:
            known[ob['id']] = ob
    links = []
    for link in obligation_links:
        if link.get('id') in known:
            links.append(link)
        else:
            rejected.append(link.get('id'))
    result = explore(parameters, constraints, instances, links, evaluated, profile_id, snapshot_id)
    registration = register_configuration_candidates(result['candidates'], profile_id, snapshot_id)
    registered = registration['registered']
    rows, row_refs = configuration_candidate_rows(table_id, profile_id, registered)
    by_id = {c['id']: c for c in registered}
    for row in rows:
        row['obligationRefs'] = list(by_id[row['candidateId']]['obligationRefs'])
    interactions = []
    for c in registered:
        if (c['kind'].startswith('dependency_') or c['kind'] in ('forbidden_combination', 'same_definition_instances')) \
                and c['explorationState'] in ('unexplored', 'stale'):
            selection = dict(configurationInteraction=c['id'])
            interactions.append(dict(id=case_id(table_id, profile_id, selection), candidateId=c['id'],
                                     selections=selection, bindings=c['bindings'],
                                     obligationRefs=list(c['obligationRefs']), timing='unknown',
                                     resource='unknown', verified=False))
    scoped_model = SimpleNamespace(profile=profile_id, by_kind={'VerificationObligation': list(known.values())})
    mapping = map_configuration_candidates(scoped_model, registered)
    digest = sha256(json.dumps(registered, sort_keys=True, default=str).encode()).hexdigest()
    plan = dict(id='configuration-' + table_id, revision=snapshot_id + ':' + digest)
    queue_items = [r['candidateId'] for r in rows]
    queue, next_cursor = page(plan, cursor or new_cursor(plan['id'], plan['revision']), len(queue_items),
                              lambda i: queue_items[i], size=page_size)
    return dict(status='candidate', candidates=result['candidates'], diagnostics=result['diagnostics'],
                registration=registration, decisionRows=rows, rowRefs=row_refs, interactions=interactions,
                mapping=mapping, rejectedObligationIds=sorted(set(rejected), key=str),
                queue=queue, cursor=next_cursor, behaviorVerified=False)
