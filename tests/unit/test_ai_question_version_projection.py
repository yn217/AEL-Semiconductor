from pathlib import Path
from types import SimpleNamespace
import unittest

import model_loader
from sael.ai.ai_qa_thread import QuestionLedger
from sael.ai.ai_question_version_projection import question_version_projection

ROOT = Path(__file__).resolve().parents[2]


class QuestionVersionProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = model_loader.load(ROOT / 'examples/sync_fifo')
        trace = cls.model.records['TR-RTL-001']
        cls.req = trace['from']['id']
        cls.request = dict(snapshotId=cls.model.snapshot_id, profileId=cls.model.profile,
                           requirementId=cls.req, targetRefs=[trace['id']], question='Q?')
        anchor = trace['anchors'][0]['anchorId']
        span = cls.model.anchor_spans[anchor]
        quote = cls.model.sources[cls.model.records[anchor]['artifact']].range_text(
            span['startLine'], span['startColumn'], span['endLine'], span['endColumn'], 4000)
        cls.ai = dict(snapshotId=cls.model.snapshot_id, profileId=cls.model.profile,
            requirementId=cls.req, targetRefs=[trace['id']], modelLabel='manual', verdict='insufficient',
            summary='s', limitations=['l'], findings=[dict(anchorId=anchor, quote=quote,
                category='c', severity='low', issue='i', impact='m')])

    def test_versioned_hold_answer_and_stale_projection(self):
        ledger = QuestionLedger()
        q = ledger.ask(self.model, self.request)
        qid = q['questionId']
        ledger.hold(qid, 1)
        self.assertEqual(question_version_projection(ledger, self.model, self.req)[0]['state'], 'held')
        ledger.answer(qid, 2, 'designer', 'Answer')
        row = question_version_projection(ledger, self.model, self.req)[0]
        self.assertEqual((row['version'], row['state'], row['designerAnswer']['version']),
                         (3, 'awaiting_reevaluation', 3))
        self.assertEqual((row['approval'], row['executionEvidence']), ('none', 'none'))
        row['designerAnswer']['text'] = 'changed locally'
        self.assertEqual(question_version_projection(ledger, self.model, self.req)[0]['designerAnswer']['text'], 'Answer')
        self.assertEqual(question_version_projection(ledger, self.model, 'OTHER'), [])
        old = SimpleNamespace(snapshot_id='new', profile=self.model.profile)
        self.assertTrue(question_version_projection(ledger, old, self.req)[0]['stale'])

    def test_invalid_chain_rejected(self):
        ledger = QuestionLedger()
        q = ledger.ask(self.model, self.request)
        ledger._events[q['questionId']][0]['version'] = 9  # Deliberately corrupt the fixture.
        with self.assertRaises(ValueError):
            question_version_projection(ledger, self.model, self.req)
        with self.assertRaises(ValueError):
            question_version_projection(ledger, self.model, '')

    def test_reevaluation_refers_to_answer_version(self):
        ledger = QuestionLedger()
        qid = ledger.ask(self.model, self.request)['questionId']
        answer = ledger.answer(qid, 1, 'designer', 'answer')
        event = ledger.reevaluate(self.model, qid, 2, self.ai,
                                  input_digest=answer['reevaluationInputDigest'], answer_version=2)
        row = question_version_projection(ledger, self.model, self.req)[0]
        self.assertEqual((row['state'], row['reevaluation']['answerVersion']), ('reevaluated', 2))
        ledger._events[qid][-1]['reevaluation']['answerVersion'] = 1
        with self.assertRaises(ValueError):
            question_version_projection(ledger, self.model, self.req)
