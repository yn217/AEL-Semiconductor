from copy import deepcopy
import unittest

from sael.core.interface_bundle_review import review_interface_bundle


def bundle():
    head = dict(schemaVersion=1, revision=1, lifecycle='draft', profileId='p', baseSnapshotId='s')
    def row(kind, id, **fields):
        return dict(head, kind=kind, id=id, sourceAnchorRefs=['A-1'], **fields)
    def endpoint(id, inst, direction):
        return row('Endpoint', id, instanceRef=inst, portRef='P-DATA', direction=direction,
                   typeRef=None, domainRefs=[], role=None, width=8, signedness=None, slice=None, protocolVersion=None)
    clause = dict(head, kind='Clause', id='CL-1', clauseKind='guarantee', endpointRef='EP-A',
                  predicateRef='PRED-1', eventRef=None, sourceAnchors=['A-1'])
    return [row('InterfaceDefinition', 'IF-1', protocolRef='PROTO-1', version='1',
                roles=['producer', 'consumer'], channelRefs=['CH-1']),
            row('Channel', 'CH-1', payloadRefs=['PAY-1'], acceptPredicate=None, stabilityRule=None,
                idScope=None, orderingRef=None, outstandingLimit=None, errorPolicy=None),
            endpoint('EP-A', 'INST-A', 'output'), endpoint('EP-B', 'INST-B', 'input'),
            row('Binding', 'BND-1', producerRef='EP-A', consumerRef='EP-B',
                bitMappings=[dict(producerSlice=dict(msb=7, lsb=0), consumerSlice=dict(msb=7, lsb=0))],
                adapterRef=None, tieOff=None, unconnectedReason=None), clause]


def check(records, **overrides):
    args = dict(profile_id='p', snapshot_id='s', instance_ids={'INST-A', 'INST-B'}, anchor_ids={'A-1'},
                external_ids={'P-DATA', 'PROTO-1', 'PAY-1', 'PRED-1'})
    return review_interface_bundle(records, **dict(args, **overrides))


class InterfaceBundleReviewTests(unittest.TestCase):
    def test_valid_bundle_stays_unapproved(self):
        result = check(bundle())
        self.assertEqual(result['status'], 'validated', result)
        self.assertFalse(result['approved'])
        self.assertFalse(result['executionEvidence'])

    def test_unknown_registry_and_scope(self):
        self.assertIn('anchors', check(bundle(), anchor_ids=None)['unchecked'])
        rows = bundle(); rows[2]['baseSnapshotId'] = 'other'
        self.assertEqual(check(rows)['status'], 'unknown')
        self.assertEqual(check(bundle(), profile_id='other')['status'], 'unknown')

    def test_invalid_type_duplicate_and_dangling(self):
        rows = bundle(); rows[1]['outstandingLimit'] = 0
        self.assertEqual(check(rows)['status'], 'unknown')
        rows = bundle(); rows.append(deepcopy(rows[2])); rows[4]['consumerRef'] = 'EP-MISSING'
        problems = check(rows)['diagnostics']
        self.assertTrue(any('duplicate' in p for p in problems))
        self.assertTrue(any('EP-MISSING' in p for p in problems))
