from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import arbitration_contract as arb


class LockStartTests(unittest.TestCase):
    def test_start_acquires_only_with_known_owner(self):
        self.assertEqual(arb.lock_state(False, True, False, True, None)['status'], 'locked')
        self.assertEqual(arb.lock_state(False, True, False, False, None)['status'], 'inconsistent')
        self.assertEqual(arb.lock_state(False, True, False, None, None)['status'], 'unknown')

    def test_simultaneous_start_end_has_no_implicit_priority(self):
        self.assertEqual(arb.lock_state(False, True, True, True, None)['status'], 'unknown')
        self.assertEqual(arb.lock_state(False, True, None, True, None)['status'], 'unknown')
