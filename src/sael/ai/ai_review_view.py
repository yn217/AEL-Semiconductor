"""Read-only AI review view for the Workbench API (EXT-156..160 candidate, AIR-12/13/15/16/17/20).

Combines already-implemented checks (answer preview, citations, freshness, comparison, route status)
into one response. It never runs a provider, sends data, creates a Review or approves anything.
Nothing is persisted: question/answer history storage waits for the storage boundary (#26).
"""
import reviews
from ai_answer_preview import answer_digest, check_citations, preview_answer
from ai_answer_review import compare_answers, freshness
from ai_judgment_freshness import reask_candidate
from subscription_status import read_status

_BODY = {'snapshotId', 'items', 'currentDigests', 'merged', 'viewLane', 'route', 'requestSend'}
_ITEM = {'answer', 'dependencies', 'lane'}
MAX_ITEMS = 10


def _digests(value, name):
    if not isinstance(value, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in value.items()):
        raise ValueError('Invalid ' + name)
    return value


def _axes(model, preview):
    traces = []
    for ref in preview['targetRefs']:
        record = model.records.get(ref)
        traces.append(dict(traceId=ref, reviewState=reviews.describe(model, record)['reviewState']))
    return dict(aiJudgment=dict(verdict=preview['verdict'], status='candidate_review'),
                traceReview=traces, executionEvidence='none', approval='none')


def _previous_version(model, answer):
    return (isinstance(answer, dict) and isinstance(answer.get('snapshotId'), str)
            and (answer['snapshotId'] != model.snapshot_id or answer.get('profileId') != model.profile))


def _previous_judgment(model, item, entry, current):
    answer = entry['answer']
    if (not isinstance(answer.get('modelLabel'), str) or not isinstance(answer.get('summary'), str)
            or answer.get('verdict') not in ('supported', 'contradicted', 'insufficient')
            or not isinstance(answer.get('limitations'), list) or not isinstance(answer.get('findings'), list)):
        item.update(state='rejected', error='Invalid answer content', axes=dict(
            aiJudgment=dict(verdict=None, status='rejected'), traceReview=[], executionEvidence='none', approval='none'))
        return item
    digest = answer_digest(answer)
    record = dict(id=digest, snapshot=answer['snapshotId'], profile=answer.get('profileId'),
                  currentSnapshot=model.snapshot_id, currentProfile=model.profile, previousVersion=True,
                  requiredInputs=('spec', 'rtl', 'pattern'), dependencies=entry.get('dependencies', {}))
    item.update(state='stale-version', modelId=answer['modelLabel'] + '（自己申告）', verdict=answer['verdict'],
                summary=answer['summary'], limitations=answer['limitations'], inputDigest=digest,
                citations=check_citations(model, answer), freshness=freshness(record, current),
                reask=reask_candidate(record, current), axes=dict(
                    aiJudgment=dict(verdict=answer['verdict'], status='stale-version'), traceReview=[],
                    executionEvidence='none', approval='none'))
    return item


def build(model, body, send_enabled=False):
    if not isinstance(body, dict) or not set(body) <= _BODY or not {'snapshotId', 'items'} <= set(body):
        raise ValueError('Invalid review view fields')
    raw = body['items']
    if not isinstance(raw, list) or not 0 < len(raw) <= MAX_ITEMS:
        raise ValueError('Invalid items')
    merged = body.get('merged', False)
    if not isinstance(merged, bool):
        raise ValueError('Invalid merged flag')
    current = _digests(body.get('currentDigests', {}), 'currentDigests')
    lanes = []
    for entry in raw:
        if not isinstance(entry, dict) or not set(entry) <= _ITEM or 'answer' not in entry:
            raise ValueError('Invalid item')
        lane = entry.get('lane', 'default')
        if not isinstance(lane, str) or not 0 < len(lane) <= 64:
            raise ValueError('Invalid lane')
        if 'dependencies' in entry:
            _digests(entry['dependencies'], 'dependencies')
        lanes.append(lane)
    view_lane = body.get('viewLane')
    if not merged:
        if view_lane is None and len(set(lanes)) > 1:
            raise ValueError('viewLane is required before blind lanes are merged')
        if view_lane is None:
            view_lane = lanes[0]
        if view_lane not in lanes:
            raise ValueError('Unknown lane')

    items, previews, hidden = [], [], 0
    for index, entry in enumerate(raw):
        lane = lanes[index]
        if not merged and lane != view_lane:
            hidden += 1
            continue
        item = dict(index=index, lane=lane)
        if _previous_version(model, entry['answer']):
            items.append(_previous_judgment(model, item, entry, current))
            continue
        try:
            preview = preview_answer(model, entry['answer'])
        except (ValueError, KeyError, TypeError) as exc:
            item.update(state='rejected', error=str(exc), axes=dict(
                aiJudgment=dict(verdict=None, status='rejected'), traceReview=[], executionEvidence='none', approval='none'))
            items.append(item)
            continue
        record = dict(id=preview['answerDigest'], snapshot=preview['snapshotId'], profile=preview['profileId'],
                      currentSnapshot=model.snapshot_id, currentProfile=model.profile,
                      requiredInputs=('spec', 'rtl', 'pattern'),
                      dependencies=entry.get('dependencies', {}))
        fresh = freshness(record, current)
        item.update(state='candidate', modelId=preview['modelId'], verdict=preview['verdict'],
                    summary=preview['summary'], limitations=preview['limitations'],
                    snapshotId=preview['snapshotId'], profileId=preview['profileId'], requirementId=preview['requirementId'],
                    targetId=preview['targetId'], targetRefs=preview['targetRefs'],
                    sourceScopeDigest=preview['sourceScopeDigest'], targetScopeOnly=True,
                    inputDigest=preview['inputDigest'], answerDigest=preview['answerDigest'],
                    inputBasis=preview['inputBasis'], findings=preview['findings'], counterevidence=preview['counterevidence'],
                    citations=check_citations(model, entry['answer']), freshness=fresh,
                    reask=reask_candidate(record, current), axes=_axes(model, preview))
        items.append(item)
        previews.append(preview)

    if not merged:
        comparison = dict(available=False, reason='blind lanes are not merged')
    elif len(previews) < 2:
        comparison = dict(available=False, reason='fewer than two valid answers')
    elif len({p['modelId'] for p in previews}) != len(previews):
        raise ValueError('Duplicate model label in comparison')
    else:
        comparison = dict(compare_answers(previews, merged=True), available=True)

    route = read_status(body['route']) if 'route' in body else None
    requested = body.get('requestSend', False)
    if not isinstance(requested, bool):
        raise ValueError('Invalid requestSend')
    if not requested:
        reason = None
    elif not send_enabled:
        reason = 'external-send-disabled'
    elif route is None or route['status'] != 'available':
        reason = 'route-not-available'
    else:
        reason = 'send-not-implemented'
    send = dict(requested=requested, performed=False, refused=requested, reason=reason, paidApiFallback=False)
    return dict(snapshotId=model.snapshot_id, profileId=model.profile, merged=merged, hiddenLaneCount=hidden,
                items=items, comparison=comparison, route=route, send=send,
                modelIdentity='self-declared', approval='none', executionEvidence='none')
