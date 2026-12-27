"""Candidate §8.2 publication review over the existing elaboration pipeline."""
from copy import deepcopy

from . import elaborated_design as design


def review_pipeline(previous, result, stage_evidence):
    """Return the protected current snapshot and a publication recommendation.

    Stage evidence is supplied by the caller, not inferred from a nominal
    elaborated status. This review does not publish or mutate either snapshot.
    """
    report = design.stage_report(result)
    blockers = []
    evidence = stage_evidence if isinstance(stage_evidence, dict) else {}
    for stage in report:
        number = stage['stage']
        if number == 9:
            continue
        item = evidence.get(number)
        if not isinstance(item, dict) or item.get('state') != 'done' or not item.get('evidenceRef'):
            blockers.append(dict(stage=number, code='STAGE_EVIDENCE_MISSING'))
        if stage['state'] != 'done':
            blockers.append(dict(stage=number, code='STAGE_NOT_COMPLETE', state=stage['state']))
    if not design.publishable(result):
        blockers.append(dict(stage=9, code='PUBLICATION_QUALITY_FAILED'))
    return previous, dict(eligibleForReview=not blockers, blockers=blockers,
                          failedScopes=design.failed_scopes(result), stages=deepcopy(report),
                          published=False)
