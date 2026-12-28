import unittest

from sael.verification.verification_result_gui import audit_checkpoint_record


class CheckpointPassAuditTests(unittest.TestCase):
    def test_current_recorded_pass_never_proves_nonempty_comparison(self):
        result = audit_checkpoint_record('pass', 'current', 'tool', 'matched', 'LOG', {'startLine': 1})
        self.assertEqual(result, dict(status='UNVERIFIED', reasons=['comparison_counts_not_recorded']))

    def test_synthetic_old_and_unlocated_pass_are_suspect(self):
        result = audit_checkpoint_record('pass', 'stale', 'synthetic', 'unverified', None, None)
        self.assertEqual(result['status'], 'SUSPECT')
        self.assertEqual(result['reasons'], ['synthetic', 'command_unverified', 'source_locator_missing',
                                             'comparison_counts_not_recorded'])
        self.assertEqual(audit_checkpoint_record('fail', 'current', 'tool', 'matched', 'LOG', {})['status'],
                         'NOT_APPLICABLE')


if __name__ == '__main__':
    unittest.main()
