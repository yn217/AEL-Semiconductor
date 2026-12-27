from copy import deepcopy
import unittest

from sael.core.expression_contract_review import review_expression_envelope


class ExpressionContractReviewTests(unittest.TestCase):
    def setUp(self):
        self.bits = dict(type='Bits', width=4, signed=False, logicStates=True, digits='10xz')
        self.node = dict(id='n1', kind='literal', sourceSpan=dict(artifactId='spec', startByte=0, endByte=4),
                         children=[], typeRef='Bits4', resolution='resolved', provenance='spec', literal=self.bits)
        self.context = dict(snapshotId='s1', profileId='p1', scopeRef='fifo', event='sample', domainRef='clk',
                            phase='sampled', cycleOffset=0, bindings=[], inputDigest='digest1', limits={})
        self.result = dict(status='value', value=self.bits, typeRef='Bits4', diagnosticRefs=[],
                           dependencyRefs=[], inputDigest='digest1')

    def check(self):
        return review_expression_envelope(self.node, self.context, self.result, ('s1', 'p1'))

    def test_four_state_value_and_unknown_are_distinct(self):
        self.assertTrue(self.check()['valid'])
        self.result = dict(status='unknown', diagnosticRefs=['UNOBSERVED'], dependencyRefs=['a'], inputDigest='digest1')
        self.assertTrue(self.check()['valid'])
        self.result['value'] = self.bits
        self.assertFalse(self.check()['valid'])

    def test_identity_digest_and_duplicate_binding(self):
        self.context['profileId'] = 'p2'
        self.result['inputDigest'] = 'digest2'
        binding = dict(symbolRef='a', at=dict(phase='sampled', cycleOffset=0), value=self.bits)
        self.context['bindings'] = [binding, deepcopy(binding)]
        result = self.check()
        self.assertFalse(result['valid'])
        self.assertTrue(any('duplicates' in p for p in result['problems']))
        self.assertTrue(any('pinned identity' in p for p in result['problems']))
        self.assertTrue(any('digest differs' in p for p in result['problems']))

    def test_unlisted_operator_and_invalid_bits_rejected(self):
        self.node['literal']['digits'] = '10qz'
        self.assertFalse(self.check()['valid'])
        self.node = dict(id='n2', kind='unary', sourceSpan=dict(artifactId='s', startByte=0, endByte=1),
                         children=[], typeRef=None, resolution=None, provenance=None, operator='eval')
        self.assertFalse(self.check()['valid'])
