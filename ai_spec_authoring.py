"""AI spec authoring input/output contract (docs/79 7.1). Candidate types only; not canonical records."""

DECISION_STATUSES = ('open', 'proposed', 'decided', 'deferred')
ORIGINS = ('source_extraction', 'design_proposal')
REVIEW_STATES = ('draft', 'in_review', 'needs_changes', 'approved')
FIELD_STATES = ('stated', 'proposed', 'unknown')
CANDIDATE_FIELDS = ('statement', 'subject', 'condition', 'trigger', 'expectation', 'sideEffects',
                    'retention', 'exceptions', 'timing', 'acceptance')
PLAN_FIELDS = ('id', 'snapshotId', 'profileId', 'componentRef', 'sourceManifestRef',
               'chapterTemplateVersion', 'terminologyDigest')
_TRANSITIONS = {
    'open': {'proposed', 'deferred', 'decided'},
    'proposed': {'open', 'deferred', 'decided'},
    'deferred': {'open', 'proposed', 'decided'},
    'decided': set(),
}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _text_list(value):
    return isinstance(value, list) and all(_text(v) for v in value)


def _object(value, name, errors):
    if not isinstance(value, dict):
        errors.append(f'{name}: object required')
        return False
    return True


def validate_plan(plan):
    errors = []
    if not _object(plan, 'plan', errors):
        return errors
    for key in PLAN_FIELDS:
        if not _text(plan.get(key)):
            errors.append(f'plan.{key}: non-empty string required')
    rev = plan.get('revision')
    if isinstance(rev, bool) or not isinstance(rev, int) or rev < 1:
        errors.append('plan.revision: integer >= 1 required')
    if not _text_list(plan.get('taskRefs')):
        errors.append('plan.taskRefs: list of non-empty strings required')
    return errors


def plan_mismatches(plan, *, snapshot_id, profile_id):
    errors = []
    if plan.get('snapshotId') != snapshot_id:
        errors.append('plan.snapshotId: differs from current snapshot')
    if plan.get('profileId') != profile_id:
        errors.append('plan.profileId: differs from current profile')
    return errors


def validate_requirement_candidate(candidate, name='candidate'):
    errors = []
    if not _object(candidate, name, errors):
        return errors
    if not _text(candidate.get('id')):
        errors.append(f'{name}.id: non-empty string required')
    origin = candidate.get('origin')
    if origin not in ORIGINS:
        errors.append(f'{name}.origin: one of {ORIGINS} required')
    refs = candidate.get('sourceRefs')
    if not _text_list(refs):
        errors.append(f'{name}.sourceRefs: list of non-empty strings required')
        refs = []
    if origin == 'source_extraction' and not refs:
        errors.append(f'{name}.sourceRefs: source_extraction requires source unit citations')
    for key in CANDIDATE_FIELDS:
        field = candidate.get(key)
        if not isinstance(field, dict):
            errors.append(f'{name}.{key}: {{state, value?}} required (use state=unknown if not determined)')
            continue
        state = field.get('state')
        if state not in FIELD_STATES:
            errors.append(f'{name}.{key}.state: one of {FIELD_STATES} required')
        elif state == 'unknown':
            if field.get('value') not in (None, ''):
                errors.append(f'{name}.{key}: unknown must not carry a value')
        elif not _text(field.get('value')):
            errors.append(f'{name}.{key}.value: required unless state=unknown')
        elif origin == 'design_proposal' and state == 'stated':
            errors.append(f'{name}.{key}: design_proposal must not confirm a value (state=stated)')
        elif origin == 'source_extraction' and state == 'proposed':
            errors.append(f'{name}.{key}: source_extraction must not carry proposed values')
        elif state == 'stated' and not refs:
            errors.append(f'{name}.{key}: stated value needs sourceRefs')
    return errors


def validate_decision(item, name='decision'):
    errors = []
    if not _object(item, name, errors):
        return errors
    for key in ('id', 'question'):
        if not _text(item.get(key)):
            errors.append(f'{name}.{key}: non-empty string required')
    for key in ('alternatives', 'affectedRequirementRefs', 'affectedCaseRefs'):
        if not _text_list(item.get(key)):
            errors.append(f'{name}.{key}: list of non-empty strings required')
    status = item.get('status')
    if status not in DECISION_STATUSES:
        errors.append(f'{name}.status: one of {DECISION_STATUSES} required')
    if status == 'decided':
        actor = item.get('decisionActor')
        if not (isinstance(actor, dict) and actor.get('kind') == 'designer' and _text(actor.get('id'))):
            errors.append(f'{name}.decisionActor: designer {{kind, id}} required when decided')
    elif item.get('decisionActor') is not None:
        errors.append(f'{name}.decisionActor: only allowed when decided')
    if 'rationale' in item and not _text(item['rationale']):
        errors.append(f'{name}.rationale: non-empty string when present')
    return errors


def transition_decision(item, new_status, *, actor=None, rationale=None):
    """Return a new DecisionItem; decided only with a designer actor."""
    errors = validate_decision(item)
    if errors:
        raise ValueError('; '.join(errors))
    if new_status not in DECISION_STATUSES:
        raise ValueError(f'unknown status: {new_status}')
    old = item['status']
    if new_status not in _TRANSITIONS[old]:
        raise ValueError(f'transition {old} -> {new_status} not allowed')
    result = {k: v for k, v in item.items() if k != 'decisionActor'}
    result['status'] = new_status
    if rationale is not None:
        result['rationale'] = rationale
    if new_status == 'decided':
        result['decisionActor'] = actor
    errors = validate_decision(result)
    if errors:
        raise ValueError('; '.join(errors))
    return result


def validate_chapter_draft(draft):
    errors = []
    if not _object(draft, 'draft', errors):
        return errors
    for key in ('id', 'chapterKey'):
        if not _text(draft.get(key)):
            errors.append(f'draft.{key}: non-empty string required')
    ref, digest = draft.get('baseArtifactRef'), draft.get('baseDigest')
    if (ref is None) != (digest is None):
        errors.append('draft.baseArtifactRef/baseDigest: both or neither')
    for key, value in (('baseArtifactRef', ref), ('baseDigest', digest)):
        if value is not None and not _text(value):
            errors.append(f'draft.{key}: non-empty string when present')
    for key in ('sections', 'requirementCandidates', 'decisions'):
        if not isinstance(draft.get(key), list):
            errors.append(f'draft.{key}: list required')
    for key in ('unresolvedRefs', 'sourceUnitRefs'):
        if not _text_list(draft.get(key)):
            errors.append(f'draft.{key}: list of non-empty strings required')
    if draft.get('reviewState') not in REVIEW_STATES:
        errors.append(f'draft.reviewState: one of {REVIEW_STATES} required')
    for i, cand in enumerate(draft.get('requirementCandidates') or []):
        errors += validate_requirement_candidate(cand, f'requirementCandidates[{i}]')
    for i, dec in enumerate(draft.get('decisions') or []):
        errors += validate_decision(dec, f'decisions[{i}]')
    return errors
