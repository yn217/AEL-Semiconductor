from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
from ai_qa_thread import QuestionLedger


class QuestionLedgerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = model_loader.load(ROOT / 'examples/sync_fifo')
        trace = cls.model.records['TR-RTL-001']
        cls.req, cls.trace = trace['from']['id'], trace['id']
        anchor = trace['anchors'][0]['anchorId']
        span = cls.model.anchor_spans[anchor]
        quote = cls.model.sources[cls.model.records[anchor]['artifact']].range_text(
            span['startLine'], span['startColumn'], span['endLine'], span['endColumn'], 4000)
        cls.ai = dict(snapshotId=cls.model.snapshot_id, profileId=cls.model.profile, requirementId=cls.req,
            targetRefs=[cls.trace], modelLabel='manual', verdict='insufficient', summary='s', limitations=['l'],
            findings=[dict(anchorId=anchor, quote=quote, category='c', severity='low', issue='i', impact='m')])

    def request(self, text='Q?'):
        return dict(snapshotId=self.model.snapshot_id, profileId=self.model.profile,
                    requirementId=self.req, targetRefs=[self.trace], question=text)

    def test_normal_flow_is_versioned_and_never_approved(self):
        led = QuestionLedger()
        q = led.ask(self.model, self.request())
        self.assertEqual((q['version'], q['state']), (1, 'open'))
        q = led.hold(q['questionId'], 1)
        self.assertEqual(q['state'], 'held')
        q = led.resume(q['questionId'], 2)
        q = led.answer(q['questionId'], 3, 'designer', 'Use the registered condition')
        self.assertEqual((q['version'], q['state']), (4, 'awaiting_reevaluation'))
        q = led.reevaluate(self.model, q['questionId'], 4, self.ai)
        self.assertEqual((q['version'], q['state']), (5, 'reevaluated'))
        self.assertEqual(q['designerAnswer']['version'], 4)
        self.assertEqual(q['reevaluation']['answerVersion'], 4)
        self.assertEqual(len(led.history(q['questionId'])), 5)
        view = led.view(self.model)[0]
        self.assertEqual((view['approval'], view['executionEvidence'], view['stale']), ('none', 'none', False))

    def test_rejections(self):
        led = QuestionLedger()
        q = led.ask(self.model, self.request())
        qid = q['questionId']
        with self.assertRaises(ValueError): led.ask(self.model, self.request())
        with self.assertRaises(ValueError): led.hold(qid, 7)
        with self.assertRaises(ValueError): led.resume(qid, 1)
        with self.assertRaises(ValueError): led.answer(qid, 1, '', 'x')
        with self.assertRaises(ValueError): led.reevaluate(self.model, qid, 1, self.ai)
        led.answer(qid, 1, 'd', 'a')
        with self.assertRaises(ValueError): led.hold(qid, 2)
        with self.assertRaises(ValueError): led.answer(qid, 2, 'd', 'a')
        with self.assertRaises(ValueError): led.reevaluate(self.model, qid, 2, dict(self.ai, targetRefs=[]))
        with self.assertRaises(ValueError): led.reevaluate(self.model, qid, 2, dict(self.ai, snapshotId='old'))
        with self.assertRaises(ValueError): led.ask(self.model, dict(self.request('x'), requirementId='REQ-NONE'))
        with self.assertRaises(KeyError): led.history('QA-none')

    def test_stale_marker(self):
        led = QuestionLedger()
        led.ask(self.model, self.request())
        other = SimpleNamespace(snapshot_id='new', profile=self.model.profile)
        self.assertTrue(led.view(other)[0]['stale'])
        self.assertFalse(led.view(self.model)[0]['stale'])


if __name__ == '__main__':
    unittest.main()
