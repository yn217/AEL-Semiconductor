import unittest

from sael.core.gui_migration_ledger import evaluate_data_preview


class MigrationPreservationTests(unittest.TestCase):
    def test_nested_unknown_and_evidence_types_are_preserved(self):
        source = dict(id='R1', sourceDigest='a' * 64, references=[], approvalHistory=[],
                      evidence={'approved': True}, expectedSet=[], extension={'items': [1]})
        self.assertEqual(evaluate_data_preview([source], [dict(source)])['status'], 'REQUIRES_EVIDENCE_REVIEW')
        target = dict(source, evidence={'approved': 1}, extension={'items': [2]})
        result = evaluate_data_preview([source], [target])
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertIn('evidence not preserved', result['quarantine']['R1'])
        self.assertIn('extension unknown field changed', result['quarantine']['R1'])
