"""Versioned AI question / designer answer ledger bound to a requirement (EXT-158 candidate).

In-memory and append-only. It never approves, edits a specification, or runs a provider.
Persistence is deliberately out of scope until the storage boundary (#26) is settled.
"""
from datetime import datetime, timezone
from copy import deepcopy
from hashlib import sha256
import json
from ai_answer_preview import question_bundle, preview_answer, check_citations

STATES = ('open', 'held', 'awaiting_reevaluation', 'reevaluated')


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


class QuestionLedger:
    def __init__(self):
        self._events = {}

    def _latest(self, question_id):
        history = self._events.get(question_id)
        if not history:
            raise KeyError('Unknown question')
        return history[-1]

    def _append(self, question_id, expected_version, state, **extra):
        last = self._latest(question_id)
        if expected_version != last['version']:
            raise ValueError('Version conflict')
        event = deepcopy(dict(last, **extra, version=last['version'] + 1, state=state))
        self._events[question_id].append(event)
        return deepcopy(event)

    def ask(self, model, request, parent=None):
        bundle = question_bundle(model, request)
        parent_ref = None
        if parent is not None:
            parent_last = self._latest(parent)
            if not parent_last['designerAnswer']:
                raise ValueError('Follow-up requires a designer answer on the parent question')
            if (request['requirementId'], request['targetRefs']) != (parent_last['requirementId'], parent_last['targetRefs']):
                raise ValueError('Follow-up scope differs from the parent question')
            parent_ref = dict(questionId=parent, answerVersion=parent_last['designerAnswer']['version'])
        qid = 'QA-' + _digest([bundle, parent_ref])[:24]
        if qid in self._events:
            raise ValueError('Question already recorded')
        self._events[qid] = [dict(
            id=qid, questionId=qid, version=1, state='open', snapshotId=model.snapshot_id, profileId=model.profile,
            requirementId=request['requirementId'], targetRefs=list(request['targetRefs']),
            question=request['question'], bundleDigest=_digest(bundle), sourceDigests=bundle['sourceDigests'],
            createdAt=_now(), parentAnswerRef=parent_ref,
            designerAnswer=None, reevaluation=None)]
        self._events[qid][0] = deepcopy(self._events[qid][0])
        return deepcopy(self._events[qid][0])

    def hold(self, question_id, expected_version):
        if self._latest(question_id)['state'] != 'open':
            raise ValueError('Only an open question can be held')
        return self._append(question_id, expected_version, 'held')

    def resume(self, question_id, expected_version):
        if self._latest(question_id)['state'] != 'held':
            raise ValueError('Only a held question can resume')
        return self._append(question_id, expected_version, 'open')

    def answer(self, question_id, expected_version, author, text):
        last = self._latest(question_id)
        if last['state'] not in ('open', 'held'):
            raise ValueError('Question already answered')
        if not all(isinstance(v, str) and 0 < len(v.strip()) <= limit for v, limit in ((author, 128), (text, 4000))):
            raise ValueError('Invalid designer answer')
        answer = dict(author=author, text=text, version=expected_version + 1)
        digest = _digest(dict(questionBundleDigest=last['bundleDigest'], questionId=question_id,
                              designerAnswer=answer))
        return self._append(question_id, expected_version, 'awaiting_reevaluation',
                            designerAnswer=answer, reevaluationInputDigest=digest)

    def reevaluate(self, model, question_id, expected_version, ai_answer, *, input_digest=None, answer_version=None):
        last = self._latest(question_id)
        if last['state'] != 'awaiting_reevaluation':
            raise ValueError('No designer answer awaiting reevaluation')
        if (last['snapshotId'], last['profileId']) != (model.snapshot_id, model.profile):
            raise ValueError('Question snapshot or profile differs')
        if (ai_answer.get('requirementId'), ai_answer.get('targetRefs')) != (last['requirementId'], last['targetRefs']):
            raise ValueError('Answer scope differs from the question')
        if (input_digest != last['reevaluationInputDigest'] or
                answer_version != last['designerAnswer']['version']):
            raise ValueError('Reevaluation input or answer version differs')
        request = dict(snapshotId=last['snapshotId'], profileId=last['profileId'],
                       requirementId=last['requirementId'], targetRefs=last['targetRefs'], question=last['question'])
        if _digest(question_bundle(model, request)) != last['bundleDigest']:
            raise ValueError('Question source bundle has changed')
        preview = preview_answer(model, ai_answer)
        answer_version = last['designerAnswer']['version']
        record_id = 'AR-' + _digest(dict(questionRef=question_id, answerDigest=preview['answerDigest'],
                                         answerVersion=answer_version))[:24]
        return self._append(question_id, expected_version, 'reevaluated',
                            reevaluation=dict(id=record_id, questionRef=question_id,
                                              parentAnswerRef=last['parentAnswerRef'],
                                              inputDigest=preview['inputDigest'], answerDigest=preview['answerDigest'], verdict=preview['verdict'],
                                              reevaluationInputDigest=input_digest,
                                              modelId=preview['modelId'], answerVersion=answer_version,
                                              findings=preview['findings'],
                                              citations=check_citations(model, ai_answer)['citations'],
                                              limitations=preview['limitations'], importedAt=_now()))

    def history(self, question_id):
        self._latest(question_id)
        return deepcopy(self._events[question_id])

    def view(self, model):
        """Latest versioned state per question. Never an approval or an execution result."""
        items = []
        for history in self._events.values():
            e = deepcopy(history[-1])
            e['stale'] = (e['snapshotId'], e['profileId']) != (model.snapshot_id, model.profile)
            e['approval'] = 'none'
            e['executionEvidence'] = 'none'
            items.append(e)
        return sorted(items, key=lambda e: e['questionId'])
