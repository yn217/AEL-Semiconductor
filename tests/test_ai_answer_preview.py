import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
from ai_answer_preview import preview_answer


class AnswerPreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = model_loader.load(ROOT / 'examples/sync_fifo')
        trace = cls.model.records['TR-RTL-001']
        cls.req = trace['from']['id']
        cls.anchor = trace['anchors'][0]['anchorId']
        span = cls.model.anchor_spans[cls.anchor]
        source = cls.model.sources[cls.model.records[cls.anchor]['artifact']]
        quote = source.range_text(span['startLine'], span['startColumn'], span['endLine'], span['endColumn'], 4000)
        cls.answer = dict(snapshotId=cls.model.snapshot_id, profileId=cls.model.profile,
            requirementId=cls.req, targetRefs=[trace['id']], modelLabel='manual', verdict='insufficient',
            summary='Review the condition', limitations=['No simulation'], findings=[dict(anchorId=cls.anchor,
                quote=quote, category='condition', severity='medium', issue='Check condition', impact='Unknown')])

    def test_valid_source_is_bound_without_approval(self):
        result = preview_answer(self.model, self.answer)
        self.assertEqual(result['status'], 'candidate_review')
        self.assertEqual(result['findings'][0]['span'], self.model.anchor_spans[self.anchor])
        self.assertIn('自己申告', result['modelId'])

    def test_rejects_stale_forged_and_out_of_scope(self):
        for change in ('snapshot', 'profile', 'quote', 'trace', 'anchor'):
            answer = copy.deepcopy(self.answer)
            if change == 'snapshot': answer['snapshotId'] = 'old'
            if change == 'profile': answer['profileId'] = 'other'
            if change == 'quote': answer['findings'][0]['quote'] = 'forged'
            if change == 'trace': answer['targetRefs'] = ['TR-UNKNOWN']
            if change == 'anchor': answer['findings'][0]['anchorId'] = 'ANC-UNKNOWN'
            with self.subTest(change=change), self.assertRaises(ValueError):
                preview_answer(self.model, answer)
