"""Candidate §8.3 review of CSR exploration and explicit obligation links."""
from sael.combination.interaction_cases import register_csr_candidates
from sael.verification.coverage_report import map_csr_candidates


def review_register_exploration(result, model, profile_id, spec_version):
    """Project existing drafts into combination and obligation review views.

    An explored axis is not verified coverage. Missing sides and unknown
    expectations remain visible even when candidates have been registered.
    """
    registration = register_csr_candidates(result, profile_id, spec_version)
    if registration['rejected'] or getattr(model, 'profile', None) != profile_id:
        return dict(status='unknown', rejected=registration['rejected'] or [dict(reason='model_profile_mismatch')],
                    registered=[], behaviorVerified=False)
    rows = registration['registered']
    mapping = map_csr_candidates(model, rows)
    axes = result['axes']
    return dict(status='candidate_review', registered=rows, mapping=mapping,
                unexplored=sorted(a for a, row in axes.items() if row['status'] == 'unexplored'),
                notApplicable=sorted(a for a, row in axes.items() if row['status'] == 'not_applicable'),
                missingSides={a: row['missingSides'] for a, row in axes.items() if row.get('missingSides')},
                unknownExpectations={c['id']: sorted(k for k, v in c['expectations'].items()
                                                       if v['value'] == 'unknown')
                                     for c in result['cases']}, behaviorVerified=False)
