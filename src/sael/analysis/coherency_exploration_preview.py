"""Scoped docs/52 §9.3 registration for review in 33–35 and 09."""
from hashlib import sha256
import json
from types import SimpleNamespace

from .coherency_exploration import explore
from .exploration_plan import new_cursor, page
from sael.combination.decision_table import case_id
from sael.combination.interaction_cases import register_coherency_candidates
from sael.verification.coverage_report import map_coherency_candidates


def preview_coherency(spec, obligations, *, table_id, snapshot, profile, obligation_rules=(),
                      exclusions=(), expectations=(), evidence=(), cursor=None, page_size=100):
    """Rules carry snapshot, profile and match. Obligation rules also carry a 09 id.

    Only current, non-deprecated obligations can be linked. Expectations and
    exclusions still require source anchors in the underlying explorer.
    """
    if not all(isinstance(v, str) and v for v in (snapshot, profile)):
        return dict(status='unknown', reason='scope_undefined')
    if not isinstance(spec, dict) or (spec.get('snapshot'), spec.get('profile')) != (snapshot, profile):
        return dict(status='stale', reason='scope_mismatch')
    current = [o for o in obligations if o.get('kind') == 'VerificationObligation'
               and (o.get('snapshotId'), o.get('profileId')) == (snapshot, profile)
               and o.get('lifecycle') != 'deprecated']
    known = {o['id'] for o in current}
    rejected = []
    def scoped(rules, kind):
        result = []
        for rule in rules:
            if not isinstance(rule, dict) or (rule.get('snapshot'), rule.get('profile')) != (snapshot, profile):
                rejected.append(dict(kind=kind, reason='scope_mismatch'))
            elif kind == 'obligation' and rule.get('id') not in known:
                rejected.append(dict(kind=kind, reason='obligation_unresolved', id=rule.get('id')))
            else:
                result.append(rule)
        return result
    result = explore(dict(profile=profile, snapshot=snapshot, operations=spec.get('operations'),
                          obligations=scoped(obligation_rules, 'obligation'),
                          exclusions=scoped(exclusions, 'exclusion'), expectations=scoped(expectations, 'expectation'),
                          evidence=list(evidence)))
    registration = register_coherency_candidates(result, profile, snapshot)
    registered = registration['registered']
    mapping = map_coherency_candidates(SimpleNamespace(profile=profile, by_kind={'VerificationObligation': current}), registered)
    rows, registrations, interactions = [], {}, []
    for item in registered:
        if item['explorationState'] == 'out_of_scope':
            continue
        scope = item['scope']
        selections = dict(coherencyOps='+'.join(scope['ops']), lineRelation=scope['relation'], modifier=scope['modifier'])
        row_id = case_id(table_id, profile, selections)
        rows.append(dict(id=row_id, candidateId=item['id'], selections=selections, specificationState='unknown',
                         obligationRefs=list(item['obligationRefs']), verified=False, traceRefs=[], evidenceRefs=[]))
        registrations[item['id']] = row_id
        interactions.append(dict(id=row_id, candidateId=item['id'], scope=scope, behaviorVerified=False))
    revision = sha256(json.dumps([result, registered], sort_keys=True).encode()).hexdigest()
    plan = dict(id='coherency-' + table_id, revision=snapshot + ':' + profile + ':' + revision)
    queue, next_cursor = page(plan, cursor or new_cursor(plan['id'], plan['revision']), len(rows),
                              lambda i: rows[i], size=page_size)
    return dict(status='candidate', exploration=result, registered=registered, rows=rows, registrations=registrations,
                interactions=interactions, mapping=mapping, queue=queue, cursor=next_cursor,
                rejected=rejected + result['rejectedRules'] + registration['rejected'], behaviorVerified=False)
