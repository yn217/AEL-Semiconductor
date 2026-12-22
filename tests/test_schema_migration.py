from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import schema_migration as sm


class SchemaMigrationTest(unittest.TestCase):
    def j(self, state, post='B'):
        return {'state': state, 'preDigest': 'A', 'postDigest': post}

    def test_states_and_transitions(self):
        self.assertEqual(len(sm.STATES), 7)
        self.assertTrue(sm.can_transition('planned', 'staged'))
        self.assertTrue(sm.can_transition('publishing', 'committed'))
        self.assertTrue(sm.can_transition('validated', 'rolled_back'))
        self.assertFalse(sm.can_transition('planned', 'validated'))
        self.assertFalse(sm.can_transition('committed', 'rolled_back'))
        self.assertFalse(sm.can_transition('failed', 'planned'))
        with self.assertRaises(ValueError):
            sm.can_transition('x', 'failed')

    def test_recover_unpublished_keeps_old(self):
        for state in ('planned', 'staged', 'validated'):
            d = sm.recover(self.j(state), 'A')
            self.assertEqual((d.action, d.read_write), ('keep_old_generation', True))

    def test_recover_publishing(self):
        self.assertEqual(sm.recover(self.j('publishing'), 'A').action, 'keep_old_generation')
        d = sm.recover(self.j('publishing'), 'B')
        self.assertEqual((d.action, d.read_write), ('restore_validated_generation', False))
        d = sm.recover(self.j('publishing'), 'MIXED')
        self.assertEqual((d.action, d.read_write), ('unknown', False))
        self.assertEqual(sm.recover(self.j('publishing', post=None), 'B').action, 'unknown')

    def test_recover_terminal_and_bad(self):
        self.assertTrue(sm.recover(self.j('committed'), 'B').read_write)
        self.assertFalse(sm.recover(self.j('committed'), 'A').read_write)
        self.assertTrue(sm.recover(self.j('rolled_back'), 'A').read_write)
        self.assertFalse(sm.recover(self.j('failed'), 'Z').read_write)
        self.assertEqual(sm.recover({'state': 'zzz'}, 'A').action, 'unknown')

    def test_resume_hash_checks(self):
        steps = [{'id': 's1', 'inputHash': 'i', 'outputHash': 'o'}]
        journal = {'planDigest': 'P', 'completedSteps': [dict(steps[0])]}
        self.assertEqual(sm.check_resume(journal, 'P', steps).action, 'resume')
        self.assertEqual(sm.check_resume(journal, 'Q', steps).action, 'refuse')
        self.assertEqual(sm.check_resume(journal, 'P', [dict(steps[0], outputHash='x')]).action, 'refuse')
        self.assertEqual(sm.check_resume(journal, 'P', [dict(steps[0], inputHash='x')]).action, 'refuse')
        self.assertEqual(sm.check_resume(journal, 'P', []).action, 'refuse')
        missing = {'planDigest': 'P', 'completedSteps': [{'id': 's1'}]}
        self.assertEqual(sm.check_resume(missing, 'P', [{'id': 's1'}]).action, 'refuse')

    def test_downgrade(self):
        self.assertEqual(sm.check_downgrade(2, 1).action, 'refuse')
        self.assertEqual(sm.check_downgrade(1, 1).action, 'allow')
        self.assertEqual(sm.check_downgrade(1, 2).action, 'allow')
        self.assertEqual(sm.check_downgrade('1.0', 2).action, 'unknown')
        self.assertEqual(sm.check_downgrade(True, 2).action, 'unknown')

    def test_derived_failure(self):
        self.assertEqual(sm.derived_failure_action(False, False).action, 'reindex')
        self.assertEqual(sm.derived_failure_action(True, False).action, 'unknown')
        self.assertEqual(sm.derived_failure_action(False, True).action, 'none')

    def test_command_classification(self):
        self.assertEqual(sm.classify_command('migrate --dry-run'), 'additional_candidate')
        self.assertEqual(sm.classify_command('other'), 'unknown')


if __name__ == '__main__':
    unittest.main()
