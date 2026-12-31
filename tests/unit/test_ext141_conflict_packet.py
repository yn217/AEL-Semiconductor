"""EXT-141 bounded, read-only human review over fixed candidate history."""
import unittest

from sael.review.candidate_conflict import Candidate, ConflictHold
from sael.review.conflict_review_packet import conflict_packet


def candidate(cid, digest, version='v1'):
    return Candidate(cid, 'T', version, digest, 'agent-' + cid, ('evidence-' + cid,))


class ConflictPacketTest(unittest.TestCase):
    def setUp(self):
        self.ledger = ConflictHold()
        self.ledger.open_target('T', 'v1')
        self.ledger.submit(candidate('A', 'd1'))

    def test_compatible_and_late_conflict_preserve_approval_and_evidence(self):
        self.ledger.approve('T', 'A', human=True)
        self.ledger.submit(candidate('B', 'd1'))
        self.ledger.submit(candidate('C', 'd2'))
        self.ledger.submit(candidate('D', 'd1', 'old'))
        before = self.ledger.report('T')
        packet = conflict_packet(self.ledger, 'T')
        self.assertEqual((packet['first'], packet['approved']), ('A', 'A'))
        self.assertEqual(packet['staleCandidates'], ['D'])
        self.assertEqual(packet['heldForHuman'], ['A', 'B', 'C', 'D'])
        self.assertEqual(packet['comparisons'][0]['classification'], 'compatible')
        self.assertEqual(packet['candidates']['A']['evidence'], ['evidence-A'])
        packet['candidates']['A']['evidence'].append('modified')
        self.assertEqual(before, self.ledger.report('T'))

    def test_verified_relation_is_bound_to_exact_versions_and_digests(self):
        self.ledger.submit(candidate('B', 'd2'))
        relation = dict(left='A', right='B', target='T', inputVersion='v1', status='compatible',
                        resultDigests={'A': 'd1', 'B': 'd2'}, evidenceRefs=['checked-1'])
        packet = conflict_packet(self.ledger, 'T', relations=[relation])
        self.assertFalse(packet['needsHuman'])
        self.assertEqual(packet['comparisons'][0]['basis'], 'checked_relation')
        relation['inputVersion'] = 'v0'
        with self.assertRaises(ValueError):
            conflict_packet(self.ledger, 'T', relations=[relation])

    def test_all_pairs_and_budget(self):
        self.ledger.submit(candidate('B', 'd2'))
        self.ledger.submit(candidate('C', 'd2'))
        packet = conflict_packet(self.ledger, 'T', max_pairs=1)
        self.assertEqual(packet['status'], 'incomplete')
        self.assertEqual(packet['heldForHuman'], ['A', 'B', 'C'])
        packet = conflict_packet(self.ledger, 'T')
        self.assertEqual([(p['left'], p['right'], p['classification']) for p in packet['comparisons']],
                         [('A', 'B', 'conflict_candidate'), ('A', 'C', 'conflict_candidate'), ('B', 'C', 'compatible')])
