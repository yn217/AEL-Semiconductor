import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest

from sael.analysis import high_order_exploration as high, high_order_frontier as frontier
from sael.core.plan_assessments import Conflict


class HighOrderFrontierTests(unittest.TestCase):
    def test_resume_budget_and_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            model = SimpleNamespace(root=Path(directory), snapshot_id='S', profile='P')
            record = high.build_record('S', ['a', 'b'], 'simultaneous_k', 4, 5)
            first = frontier.advance(model, record, expected_next=0, budget=2)
            self.assertEqual((first['next'], first['state']), ('2', 'budget_stopped'))
            with self.assertRaises(Conflict):
                frontier.advance(model, record, expected_next=0, budget=5)
            final = frontier.advance(model, record, expected_next=2, budget=5)
            self.assertEqual((final['next'], final['state']), ('5', 'enumerated'))
            self.assertFalse(final['evaluationComplete'])
            page = frontier.page(model, record, start=2, limit=2)
            self.assertEqual([r['ordinal'] for r in page['rows']], ['2', '3'])
            self.assertEqual(page['next'], '4')
            model.profile = 'other'
            with self.assertRaises(Conflict):
                frontier.page(model, record)
            model.snapshot_id = 'changed'
            with self.assertRaises(Conflict):
                frontier.advance(model, record, expected_next=5, budget=5)
