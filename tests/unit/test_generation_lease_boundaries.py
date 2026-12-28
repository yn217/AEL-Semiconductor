import unittest

from verification_discovery_ledger import DiscoveryQueue, LedgerError, target_key


class DiscoveryLeaseBoundaries(unittest.TestCase):
    def test_lazy_registration_and_zero_budget_preserve_cursor(self):
        keys = [target_key('R', 'A', 'P', 'FUNC', 'part' + str(i), 'v1') for i in range(2)]
        queue = DiscoveryQueue('scope')
        queue.register(iter(keys), 'next')
        self.assertEqual(set(queue.targets), set(keys))
        self.assertEqual(queue.claim(0, 5, dict.fromkeys(keys, 'digest'), limit=0), [])
        self.assertEqual(queue.cursor, 'next')
        with self.assertRaises(LedgerError):
            queue.claim(0, 0, dict.fromkeys(keys, 'digest'))

    def test_expiry_is_checked_even_without_a_replacement_worker(self):
        key = target_key('R', 'A', 'P', 'FUNC', 'part', 'v1')
        queue = DiscoveryQueue('scope')
        queue.register([key], 'next')
        (_, token), = queue.claim(10, 5, {key: 'digest'})
        self.assertFalse(queue.commit(key, token, 'digest', ['result'], now=15))
        self.assertEqual(queue.targets[key]['state'], 'running')
        (_, replacement), = queue.claim(15, 5, {key: 'digest'})
        self.assertTrue(queue.commit(key, replacement, 'digest', ['result'], now=19))
        self.assertEqual(len(queue.quarantine), 1)
