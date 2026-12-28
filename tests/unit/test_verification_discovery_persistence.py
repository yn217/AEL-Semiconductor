import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from verification_discovery_ledger import (DiscoveryQueue, LedgerError, partition_proposal, source_disposition,
                                           target_key, unit_requirement_map)


def key(i, profile='P1'):
    return target_key('R1', 'A1', profile, 'FUNC', f'part{i}', 'rv1')


class Persistence(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, 'queue.json')

    def tearDown(self):
        self.dir.cleanup()

    def test_restore_after_restart(self):
        d = DiscoveryQueue('s1', path=self.path)
        ks = [key(i) for i in range(3)]
        d.register(ks, 'cursor-3')
        picked = d.claim(0, 10, {k: 'dg' for k in ks}, limit=2)
        d.commit(picked[0][0], picked[0][1], 'dg', ['r1'], now=1)
        r = DiscoveryQueue.load(self.path)
        self.assertEqual(r.cursor, 'cursor-3')
        self.assertEqual(r.targets, d.targets)
        self.assertEqual(r.counts(), d.counts())
        r.register(ks, 'cursor-3')
        self.assertEqual(len(r.targets), 3)
        again = r.claim(1, 10, {k: 'dg' for k in ks}, limit=5)
        self.assertEqual(len(again), 1)
        self.assertNotEqual(again[0][1], picked[1][1])

    def test_lease_expiry_and_quarantine_survive_restart(self):
        d = DiscoveryQueue('s1', path=self.path)
        k = key(0)
        d.register([k], 'c')
        (_, tok), = d.claim(0, 5, {k: 'dg'})
        r = DiscoveryQueue.load(self.path)
        self.assertEqual(r.claim(1, 5, {k: 'dg'}), [])
        (_, tok2), = r.claim(6, 5, {k: 'dg'})
        self.assertFalse(r.commit(k, tok, 'dg', ['x'], now=7))
        self.assertEqual(DiscoveryQueue.load(self.path).counts()['quarantined'], 1)
        self.assertTrue(r.commit(k, tok2, 'dg', ['x'], now=7))

    def test_stale_scope_persisted(self):
        d = DiscoveryQueue('s1', path=self.path)
        d.register([key(0)], 'c')
        d.mark_stale('s2')
        r = DiscoveryQueue.load(self.path)
        self.assertEqual(r.scope_digest, 's2')
        self.assertEqual(r.counts()['byState']['stale'], 1)

    def test_no_path_is_memory_only_and_missing_file_errors(self):
        d = DiscoveryQueue('s1')
        d.register([key(0)], 'c')
        self.assertFalse(os.path.exists(self.path))
        with self.assertRaises(FileNotFoundError):
            DiscoveryQueue.load(self.path)

    def test_profile_difference_is_separate_target(self):
        d = DiscoveryQueue('s1', path=self.path)
        d.register([key(0, 'P1'), key(0, 'P2'), key(0, 'P1')], 'c')
        self.assertEqual(len(DiscoveryQueue.load(self.path).targets), 2)


class Partition(unittest.TestCase):
    def test_unconfirmed_is_unknown(self):
        for ex, tot in ((None, None), (True, None), (None, True), (False, True), (True, False)):
            p = partition_proposal('level', 'p1', 'count==0', ['a1'], exclusive=ex, total=tot)
            self.assertEqual(p['status'], 'unknown')
        self.assertEqual(partition_proposal('level', 'p1', 'x', ['a1'], exclusive=True, total=True)['status'],
                         'confirmed')

    def test_boundary_dedup_and_required_fields(self):
        p = partition_proposal('depth', 'p1', 'x', [], boundaryValues=[1, 1, 2], assumptions=['DEPTH=1'])
        self.assertEqual(p['boundaryValues'], [1, 2])
        self.assertEqual(p['assumptions'], ['DEPTH=1'])
        with self.assertRaises(LedgerError):
            partition_proposal('', 'p1', 'x', [])


class Disposition(unittest.TestCase):
    def test_normative_needs_requirement_or_gap(self):
        self.assertEqual(source_disposition('U1', 'normative')['status'], 'unprocessed')
        self.assertEqual(source_disposition('U1', 'normative', ['R1'], reviewRef='rv')['status'], 'processed')
        self.assertEqual(source_disposition('U1', 'normative', gapCandidateRefs=['G1'])['status'], 'processed')
        self.assertEqual(source_disposition('U1', 'unclassified')['status'], 'unprocessed')
        self.assertEqual(source_disposition('U1', 'informative', reason='note')['status'], 'processed')

    def test_invalid_input(self):
        with self.assertRaises(LedgerError):
            source_disposition('U1', 'bogus')
        with self.assertRaises(LedgerError):
            source_disposition('', 'normative')

    def test_unit_requirement_map(self):
        ds = [source_disposition('U1', 'normative', ['R1', 'R1']), source_disposition('U2', 'normative')]
        m = unit_requirement_map(['U1', 'U2', 'U3'], ds)
        self.assertEqual(m['mapped']['U1']['requirementRefs'], ['R1'])
        self.assertEqual(m['unprocessed'], ['U2', 'U3'])


if __name__ == '__main__':
    unittest.main()
