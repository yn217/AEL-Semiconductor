import sys
import unittest
from collections import OrderedDict
from pathlib import Path
from threading import Lock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from browse import BrowseIndex


class ReverseEligibilityTest(unittest.TestCase):
    def index(self, state):
        index = BrowseIndex.__new__(BrowseIndex)
        index.reverse_lock = Lock()
        index.reverse_cache, index.reverse_builds = OrderedDict(), {}
        index.by_anchor = {'A': ({'REQ'}, set())}
        index.by_pattern = {}
        index.records = {'REQ': {'kind': 'Requirement', 'sourceAnchors': ['SPEC']},
                         'T': {'reviewState': state, 'from': {'id': 'REQ'}}}
        index.traces_by_anchor = {'A': ['T']}
        index.selection_page = lambda *args, collect: collect('A')
        return index

    def test_candidate_requires_explicit_selection(self):
        for state in ('proposed', 'stale', 'rejected', 'approved'):
            with self.subTest(state=state):
                index = self.index(state)
                page = index.reverse_selection('RTL', 1, 1, 1, 2)
                self.assertEqual(page['autoEligible'], state == 'approved')
                self.assertEqual(index.reverse_selection('RTL', 1, 1, 1, 2), page)

    def test_direct_spec_and_ambiguous_results(self):
        index = self.index('proposed')
        index.by_anchor['SPEC'] = ({'REQ'}, set())
        index.selection_page = lambda *args, collect: collect('SPEC')
        self.assertTrue(index.reverse_selection('SPEC', 1, 1, 1, 2)['autoEligible'])
        index = self.index('approved')
        index.by_anchor['A'] = ({'REQ', 'OTHER'}, set())
        self.assertFalse(index.reverse_selection('RTL', 1, 1, 1, 2)['autoEligible'])

    def test_details_preserve_roles_states_and_paging(self):
        index = self.index('proposed')
        index.anchors = {'A': {'snapshot': {'span': dict(startLine=1, startColumn=1, endLine=1, endColumn=2)}}}
        index.records['T'].update(relation='implemented_by', anchors=[dict(anchorId='A', role='guard')], rationale='guard rule')
        index.records['REQ']['sourceAnchors'] = ['A']
        result = index.reverse_selection_details('REQ', 'RTL', 1, 1, 1, 2, start=1, size=1)
        self.assertEqual(result['total'], 2)
        self.assertEqual((result['items'][0]['role'], result['items'][0]['state']), ('guard', 'proposed'))
        self.assertEqual(result['items'][0]['span']['startLine'], 1)
        index.records['T']['anchors'].append(dict(anchorId='A', role='update'))
        result = index.reverse_selection_details('REQ', 'RTL', 1, 1, 1, 2, start=1, size=2)
        self.assertEqual([row['role'] for row in result['items']], ['guard', 'update'])
        self.assertEqual(result['total'], 3)
        with self.assertRaises(ValueError):
            index.reverse_selection_details('UNKNOWN', 'RTL', 1, 1, 1, 2)
