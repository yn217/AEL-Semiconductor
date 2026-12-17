from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from semantic_trace_metrics import matches, score_case, summarize


def span(start=0, end=10, **kw):
    return dict(profileId='P', role='guard', artifact='RTL', scope='fifo',
                kind='expression', byteStart=start, byteEnd=end) | kw


class TraceMetricsTest(unittest.TestCase):
    def test_scope_and_iou(self):
        self.assertFalse(matches(span(0, 8), span()))
        self.assertTrue(matches(span(0, 8), span(), approximate=True))
        self.assertFalse(matches(span(0, 7), span(), approximate=True))
        for key in ('profileId', 'role', 'artifact', 'scope', 'kind'):
            self.assertFalse(matches(span(**{key: 'other'}), span(), approximate=True))

    def test_alternatives_cannot_be_mixed_and_duplicates_count_once(self):
        gold = [[span(0, 10), span(20, 30)], [span(40, 50), span(60, 70)]]
        result = score_case(gold, [span(0, 10), span(0, 10), span(60, 70)])
        self.assertEqual(result['duplicates'], 1)
        self.assertEqual(result['atK'][5], dict(recall=.5, precision=1/3, complete=False))
        self.assertEqual(result['reciprocalRank'], 1)
        self.assertTrue(score_case(gold, [span(40, 50), span(60, 70)])['atK'][5]['complete'])

    def test_empty_and_incomplete_runs_remain_visible(self):
        result = summarize([dict(status='resolved', alternatives=[[span()]], candidates=[]),
                            dict(status='truncated'), dict(status='error'), dict(status='ambiguous')])
        self.assertEqual(result['statusCounts']['truncated'], 1)
        self.assertEqual(result['atK'][1]['recall'], 0)
        self.assertIsNone(result['atK'][1]['precision'])
        self.assertIsNone(summarize([])['mrr'])
        with self.assertRaises(ValueError):
            score_case([[]], [])
