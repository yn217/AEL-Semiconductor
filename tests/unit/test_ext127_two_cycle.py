"""EXT-127 bounded order and prefix identity controls."""
from copy import deepcopy
import unittest

from sael.combination.two_cycle_cases import two_cycle_cases


class TwoCycleTests(unittest.TestCase):
    def setUp(self):
        self.events = {k: dict(clockDomain='clk', edge='rising', phase='sample', evidenceRefs=['S' + k])
                       for k in ('A', 'B', 'C')}
        self.scope = dict(planId='P', snapshotId='S1', profileId='p', catalogDigest='v1')

    def cases(self, prefixes, **kw):
        return two_cycle_cases(self.events, self.scope, 'A', 'B', prefixes, **kw)

    def test_orders_same_edge_and_prefix_are_distinct(self):
        before = deepcopy(self.events)
        result = self.cases([[], [['C']], [[]]])
        cases = result['cases']
        self.assertEqual([c['family'] for c in cases[:3]], ['A_then_B', 'B_then_A', 'same_edge'])
        self.assertEqual([c['edges'] for c in cases[:3]], [[['A'], ['B']], [['B'], ['A']], [['A', 'B']]])
        self.assertEqual(len({c['id'] for c in cases}), 9)
        self.assertNotEqual(cases[0]['prefixDigests'][-1], cases[6]['prefixDigests'][-1])
        self.assertEqual(cases[0]['events'][0]['evidenceRefs'], ['SA'])
        self.assertTrue(all(c['expected'] is None and c['reachability'] == 'UNTESTED' for c in cases))
        self.assertEqual(self.events, before)

    def test_simultaneous_prefix_order_canonical_and_page_resume(self):
        self.assertEqual(self.cases([[['A', 'B']]])['cases'][0]['id'],
                         self.cases([[['B', 'A']]])['cases'][0]['id'])
        whole = self.cases([[], [['C']]])
        page = self.cases([[], [['C']]], limit=2)
        rest = self.cases([[], [['C']]], cursor=page['nextCursor'])
        self.assertEqual(page['cases'] + rest['cases'], whole['cases'])
        self.assertIsNone(rest['nextCursor'])

    def test_unknown_clock_and_invalid_bound_do_not_claim_completion(self):
        self.events['B']['clockDomain'] = 'other'
        result = self.cases([[]])
        self.assertEqual(result['status'], 'unsupported_clock_schedule')
        self.assertFalse(result['complete'])
        self.assertEqual(result['cases'], [])
        with self.assertRaises(ValueError):
            self.cases([[['A']]], max_edges=2)
        with self.assertRaises(ValueError):
            self.cases([[['A', 'B']], [['B', 'A']]])
        with self.assertRaises(ValueError):
            self.cases([[]], cursor=4)

    def test_scope_and_event_revision_change_identity(self):
        old = self.cases([[]])['cases'][0]['id']
        self.scope['snapshotId'] = 'S2'
        self.assertNotEqual(old, self.cases([[]])['cases'][0]['id'])
        self.events['A']['phase'] = 'post'
        self.assertNotEqual(old, self.cases([[]])['cases'][0]['id'])
