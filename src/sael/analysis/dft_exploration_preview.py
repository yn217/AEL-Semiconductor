"""Scoped docs/49 §9.3 registration using the existing DFT explorer."""
from hashlib import sha256
import json

from .dft_contract_exploration import explore
from .exploration_plan import new_cursor, page
from sael.combination.decision_table import dft_candidate_rows
from sael.combination.interaction_cases import dft_interaction_candidates
from sael.verification.coverage_report import map_dft_candidates_to_obligations


def preview_dft(spec, model, *, table_id, snapshot, profile, spec_version, cursor=None, page_size=100):
    """Keep explicit dispositions and §09 links scoped to the selected version."""
    if not all(isinstance(v, str) and v for v in (snapshot, profile, spec_version)):
        return dict(status='unknown', reason='scope_undefined')
    if (not isinstance(spec, dict) or (spec.get('snapshot'), spec.get('profile'), spec.get('specVersion'))
            != (snapshot, profile, spec_version) or getattr(model, 'profile', None) != profile):
        return dict(status='stale', reason='scope_mismatch')
    obligations = [o for o in model.by_kind.get('VerificationObligation', [])
                   if o.get('kind') == 'VerificationObligation'
                   and (o.get('snapshotId'), o.get('profileId'), o.get('specVersion')) == (snapshot, profile, spec_version)
                   and o.get('lifecycle') != 'deprecated']
    known = {o['id'] for o in obligations}
    # A disposition lacking its version cannot count as current evidence.
    dispositions = []
    for d in spec.get('dispositions', []):
        item = dict(d)
        if not item.get('specVersion'):
            item.pop('snapshot', None)
        elif item['specVersion'] != spec_version:
            item['snapshot'] = 'stale-spec-version'
        dispositions.append(item)
    result = explore(dict(spec, dispositions=dispositions), known)
    rows, registrations = dft_candidate_rows(table_id, profile, result)
    interactions, interaction_refs = dft_interaction_candidates(table_id, profile, result)
    links = {c['id']: c['obligationRefs'] for c in result['candidates']}
    for row in rows:
        row['obligationRefs'] = list(links[row['candidateId']])
    for row in interactions:
        row['obligationRefs'] = list(links[row['candidateId']])
    mapping = map_dft_candidates_to_obligations(
        registrations, {cid: links[cid] for cid in registrations}, obligations, profile)
    revision = sha256(json.dumps(result['candidates'], sort_keys=True).encode()).hexdigest()
    plan = dict(id='dft-' + table_id, revision=spec_version + ':' + snapshot + ':' + revision)
    queue, next_cursor = page(plan, cursor or new_cursor(plan['id'], plan['revision']), len(rows),
                              lambda i: rows[i]['candidateId'], size=page_size)
    return dict(status='candidate', exploration=result, decisionRows=rows, registrations=registrations,
                interactions=interactions, interactionRefs=interaction_refs, mapping=mapping,
                outOfScope=[c['id'] for c in result['candidates'] if c['status'] == 'not_applicable'],
                queue=queue, cursor=next_cursor, behaviorVerified=False)
