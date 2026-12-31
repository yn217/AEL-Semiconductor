import unittest
from datetime import datetime, timezone

from sael.core.gui_migration_ledger import evaluate_data_preview, evaluate_migration_evidence, evaluate_rollback
from sael.core.gui_migration_ledger import preview_flag_transition


class MigrationPreservationTests(unittest.TestCase):
    def test_expired_flag_can_be_disabled_but_not_enabled(self):
        now = datetime(2026, 12, 1, tzinfo=timezone.utc)
        flag = dict(workId='W1', audience='team', schemaCompatibility='v1', expiresAt='2026-11-01T00:00:00Z',
                    dependencyIds=[], sharedCanonicalStore=True, sharedCAS=True, sharedIdempotency=True,
                    draftPreserved=True, selectionPreserved=True, permissionsRechecked=True,
                    snapshotBound=True, evidenceDigest='a'*64)
        workspace = dict(projectId='P', snapshotId='S', profileId='F', dirty=False)
        off = preview_flag_transition([flag], ['W1'], [], 'team', workspace, now)
        self.assertEqual(off['disable'], ['W1'])
        self.assertFalse(off['canonicalChanged'])
        on = preview_flag_transition([flag], [], ['W1'], 'team', workspace, now)
        self.assertEqual(on['status'], 'BLOCKED')
        self.assertEqual(on['enable'], [])

    def test_rollback_requires_actionable_stop_conditions_and_procedure(self):
        plan = dict(layers=['ui-flag'], targetCanReadCurrentSchema=True, preservationTestDigest='a'*64,
                    stopConditions=['誤承認を検出'], recoveryProcedure='切替を停止して記録を確認')
        self.assertEqual(evaluate_rollback(plan)['status'], 'REQUIRES_EVIDENCE_REVIEW')
        for change in (dict(stopConditions=True), dict(stopConditions=[' ']), dict(recoveryProcedure=True),
                       dict(recoveryProcedure=' ')):
            self.assertEqual(evaluate_rollback(dict(plan, **change))['status'], 'BLOCKED')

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
