import unittest

from sael.core.gui_migration_ledger import evaluate_data_preview, evaluate_migration_evidence


class MigrationPreservationTests(unittest.TestCase):
    def test_evidence_requires_all_rollback_layers_and_preserved_data(self):
        row = dict(id='R', sourceDigest='a'*64, references=[], approvalHistory=[], evidence=[], expectedSet=[])
        preview = dict(before=[row], after=[dict(row)])
        plan = dict(layers=['ui-flag', 'frontend', 'api', 'schema-data'], targetCanReadCurrentSchema=True,
                    preservationTestDigest='a'*64, backupDigest='b'*64, restoreTestDigest='c'*64,
                    stopConditions=['corruption'], recoveryProcedure='restore')
        self.assertEqual(evaluate_migration_evidence(preview, [plan])['status'], 'REQUIRES_EVIDENCE_REVIEW')
        self.assertEqual(evaluate_migration_evidence(preview, [dict(plan, layers=['ui-flag'])])['status'], 'BLOCKED')
        self.assertEqual(evaluate_migration_evidence(dict(preview, after=[]), [plan])['status'], 'BLOCKED')
        self.assertEqual(evaluate_migration_evidence(None, None)['status'], 'BLOCKED')

    def test_nested_unknown_and_evidence_types_are_preserved(self):
        source = dict(id='R1', sourceDigest='a' * 64, references=[], approvalHistory=[],
                      evidence={'approved': True}, expectedSet=[], extension={'items': [1]})
        self.assertEqual(evaluate_data_preview([source], [dict(source)])['status'], 'REQUIRES_EVIDENCE_REVIEW')
        target = dict(source, evidence={'approved': 1}, extension={'items': [2]})
        result = evaluate_data_preview([source], [target])
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertIn('evidence not preserved', result['quarantine']['R1'])
        self.assertIn('extension unknown field changed', result['quarantine']['R1'])
