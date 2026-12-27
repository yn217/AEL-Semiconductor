from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import interface_contract as interface


class CrossingRulesTests(unittest.TestCase):
    def setUp(self):
        common = dict(snapshot='s', profile='p', width=8)
        self.endpoints = [dict(common, id='src', direction='out', domainRefs=['a']),
                          dict(common, id='dst', direction='in', domainRefs=['b'])]
        self.binding = dict(id='b1', producerRef='src', consumerRef='dst', adapterRef='bridge')
        self.bridge = dict(id='bridge', kind='cdc', snapshot='s', profile='p', reviewState='approved',
                           sourceAnchorRefs=['A'], sourceDomainRefs=['a'], targetDomainRefs=['b'])

    def finding(self, bridge):
        result = interface.evaluate_binding(self.binding, self.endpoints, adapters=[bridge])
        return next(f for f in result['findings'] if f['check'] == 'domain')

    def test_explicit_crossing_contract_is_not_safety_proof(self):
        finding = self.finding(self.bridge)
        self.assertEqual(finding['status'], 'ok')
        self.assertFalse(finding['crossingSafetyVerified'])

    def test_unapproved_stale_and_reversed_contracts(self):
        for bridge in (dict(self.bridge, reviewState='draft'), dict(self.bridge, profile='other'),
                       dict(self.bridge, sourceAnchorRefs=[]), dict(self.bridge, targetDomainRefs=None)):
            self.assertEqual(self.finding(bridge)['status'], 'unknown')
        self.assertEqual(self.finding(dict(self.bridge, sourceDomainRefs=['b'], targetDomainRefs=['a']))['status'], 'mismatch')
