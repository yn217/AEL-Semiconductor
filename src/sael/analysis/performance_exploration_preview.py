"""Scoped docs/48 §9.3 candidate registration and obligation mapping."""
from hashlib import sha256
import json
from types import SimpleNamespace

from .performance_exploration import explore_contract, explore_pairs
from .exploration_plan import new_cursor, page
from sael.combination.interaction_cases import register_performance_candidates, register_performance_pairs
from sael.combination.decision_table import performance_candidate_rows, case_id
from sael.verification.coverage_report import map_performance_candidates


def preview_performance(entries, pairs, cases, model, *, table_id, snapshot, profile, spec_version,
                        instance_scope, cursor=None, page_size=100):
    """Resolve only explicitly supplied, current combination cases and §09 obligations."""
    if not all(isinstance(v, str) and v for v in (snapshot, profile, spec_version, instance_scope)):
        return dict(status='unknown', reason='scope_undefined')
    if getattr(model, 'profile', None) != profile:
        return dict(status='stale', reason='profile_mismatch')
    if getattr(model, 'snapshot_id', None) != snapshot:
        return dict(status='stale', reason='snapshot_mismatch')
    scope = (snapshot, profile, spec_version)
    known = {o['id']: o for o in model.by_kind.get('VerificationObligation', [])
             if (o.get('snapshotId'), o.get('profileId'), o.get('specVersion')) == scope
             and o.get('instanceScope') == instance_scope
             and o.get('lifecycle') != 'deprecated'}
    current_cases = set()
    for c in cases:
        if (c.get('snapshotId'), c.get('profileId'), c.get('specVersion'), c.get('instanceScope')) == (*scope, instance_scope):
            if c['id'] in current_cases:
                raise ValueError('Duplicate case reference')
            current_cases.add(c['id'])
    result = explore_contract(entries, known, current_cases, profile, spec_version, snapshot, instance_scope)
    # All 55 unordered pairs are independently evaluated. Axis status does not
    # establish the pair's status.
    pair_result = explore_pairs(result['axes'], profile, spec_version, size=55, pairs=pairs,
                                known_obligations=known, registered_cases=current_cases)
    axes_reg = register_performance_candidates(result, profile, spec_version)
    pair_reg = register_performance_pairs(pair_result, profile, snapshot, spec_version)
    registered = axes_reg['registered'] + pair_reg['registered']
    if len({r['id'] for r in registered}) != len(registered):
        raise ValueError('Duplicate candidate id')
    rows, row_refs = performance_candidate_rows(table_id, profile, registered)
    interactions = []
    for item in pair_result['items']:
        v = item['value']
        if v['combinationState'] != 'registered':
            continue
        selection = dict(performancePair=v['caseRef'])
        interactions.append(dict(id=case_id(table_id, profile, selection), candidateId=v['caseRef'],
                                 axes=v['axes'], selections=selection, obligationRefs=v['obligationRefs'],
                                 timing='unknown', resource='unknown', verified=False))
    scoped_model = SimpleNamespace(profile=profile, by_kind={'VerificationObligation': list(known.values())})
    mapping = map_performance_candidates(scoped_model, registered)
    digest = sha256(json.dumps([scope, instance_scope, result['axes'], pair_result['items'], registered, mapping],
                               sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    plan = dict(id='performance-' + table_id, revision=spec_version + ':' + snapshot + ':' + digest)
    queue, next_cursor = page(plan, cursor or new_cursor(plan['id'], plan['revision']), len(rows),
                              lambda i: rows[i], size=page_size)
    return dict(status='candidate', axes=result['axes'], pairs=pair_result['items'], registered=registered,
                decisionRows=rows, rowRefs=row_refs, interactions=interactions, mapping=mapping,
                queue=queue, cursor=next_cursor, behaviorVerified=False)
