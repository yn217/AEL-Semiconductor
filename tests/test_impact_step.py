import sys
import unittest
from pathlib import Path
from threading import Lock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex, IMPACT_PAGE


class ImpactStepTests(unittest.TestCase):
    def setUp(self):
        self.index = BrowseIndex.__new__(BrowseIndex)
        self.index.records = {'REQ': {'kind': 'Requirement'},
                              'RTL': {'artifactKind': 'rtl'}, 'SPEC': {'artifactKind': 'spec'}}
        targets = []
        for i in range(IMPACT_PAGE * 3 + 1):
            anchor = dict(id=f'ANC-{i}', artifact='RTL', valid=True)
            targets.append(dict(anchor=anchor, anyProposed=i in (0, 201, 300)))
        targets[1]['anchor']['valid'] = False
        targets[2]['anchor']['artifact'] = 'SPEC'
        targets[3]['anchor'] = None
        self.impact = dict(targets=targets, _rangeLock=Lock())
        self.index.implementation = lambda _rid: self.impact

    def test_sparse_proposed_navigation_and_boundaries(self):
        step = self.index.impact_step
        self.assertEqual(step('REQ', 1, proposed_only=True)['anchor']['id'], 'ANC-0')
        result = step('REQ', 1, 'ANC-0', True)
        self.assertEqual((result['anchor']['id'], result['offset']), ('ANC-201', 200))
        self.assertEqual(step('REQ', -1, 'ANC-300', True)['anchor']['id'], 'ANC-201')
        self.assertIsNone(step('REQ', 1, 'ANC-300', True))
        self.assertIsNone(step('REQ', -1, 'ANC-0', True))
        self.assertEqual(step('REQ', 1, 'ANC-1')['anchor']['id'], 'ANC-4')
        self.assertEqual(step('REQ', -1, 'ANC-4')['anchor']['id'], 'ANC-0')
        self.assertEqual(step('REQ', -1)['anchor']['id'], 'ANC-300')

    def test_invalid_request(self):
        with self.assertRaises(KeyError):
            self.index.impact_step('UNKNOWN', 1)
        with self.assertRaises(KeyError):
            self.index.impact_step('REQ', 1, 'UNKNOWN')
        with self.assertRaises(ValueError):
            self.index.impact_step('REQ', 0)


if __name__ == '__main__':
    unittest.main()
