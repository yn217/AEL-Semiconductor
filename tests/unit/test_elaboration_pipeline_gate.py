from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import elaborated_design as design


class PipelineGateTests(unittest.TestCase):
    def setUp(self):
        self.root = dict(path='top', parent=None, artifactId='A', line=1)
        self.child = dict(path='top.u', parent='top', artifactId='A', line=2)
        self.result = dict(status='elaborated', items=[self.root, self.child], includeEdges={})

    def test_unresolved_scope_prevents_even_nominally_elaborated_publication(self):
        self.result['unresolved'] = [dict(kind='package', name='missing', file='a.sv', line=3)]
        current, outcome = design.publish('previous', self.result)
        self.assertEqual(current, 'previous')
        self.assertFalse(outcome['published'])
        self.assertEqual(outcome['failedScopes'][0]['kind'], 'package')
        self.assertEqual(outcome['stages'][3]['state'], 'partial')

    def test_parent_cycle_and_empty_hierarchy_cannot_replace_snapshot(self):
        self.root['parent'] = 'top.u'
        self.assertIn('parent_cycle', [p['problem'] for p in design.quality_problems(self.result)])
        self.assertEqual(design.publish('previous', self.result)[0], 'previous')
        self.assertFalse(design.publishable(dict(status='elaborated', items=[])))

    def test_valid_hierarchy_is_publishable(self):
        self.assertTrue(design.publishable(self.result))
