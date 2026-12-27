"""EXT-158 candidate read projection over the existing in-memory question ledger."""
from copy import deepcopy

from sael.ai.ai_qa_thread import STATES


def question_version_projection(ledger, model, requirement_id):
    """Return detached versioned records for one requirement without changing the ledger.

    Reject broken version chains instead of showing an answer as current. Old
    snapshots remain visible with the ledger's stale marker.
    """
    if not isinstance(requirement_id, str) or not requirement_id:
        raise ValueError('Requirement ID required')
    rows = []
    for item in ledger.view(model):
        if item['requirementId'] != requirement_id:
            continue
        history = ledger.history(item['questionId'])
        for version, event in enumerate(history, 1):
            if (event['version'] != version or event['state'] not in STATES or
                any(event[k] != item[k] for k in ('questionId', 'requirementId', 'snapshotId', 'profileId', 'targetRefs'))):
                raise ValueError('Invalid question version chain')
            answer, reevaluation = event.get('designerAnswer'), event.get('reevaluation')
            if answer and not 1 < answer['version'] <= version:
                raise ValueError('Invalid answer version')
            if reevaluation and (not answer or reevaluation['answerVersion'] != answer['version']):
                raise ValueError('Invalid reevaluation reference')
        if not history or history[-1]['version'] != item['version']:
            raise ValueError('Incomplete question history')
        rows.append(deepcopy(item))
    return rows
