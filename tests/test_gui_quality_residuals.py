import unittest
from pathlib import Path

import gui_migration_ledger as migration
import usability_eval as usability
from tools.gui_contrast_audit import audit, contrast


class GuiResidualTest(unittest.TestCase):
    def test_theme_audit_is_not_a_rendered_conformance_claim(self):
        css = (Path(__file__).resolve().parents[1] / 'viewer/styles/style.css').read_text(encoding='utf-8-sig')
        self.assertEqual(contrast('#000000', '#ffffff'), 21)
        self.assertEqual(audit(css)['status'], 'PASS')
        self.assertEqual(audit(':root{--text:#000000}')['status'], 'BLOCKED')

    def test_log_drops_unrecognized_and_nested_payloads(self):
        event = dict(kind='key', amount=2, payload={'token': 'secret'}, input_text='private', taskId='T1')
        self.assertEqual(usability.sanitize_log_event(event), dict(kind='key', amount=2, taskId='T1'))
        self.assertEqual(usability.log_violations([event]), ['token', 'input_text'])

    def test_behavior_change_needs_matching_verification(self):
        old = dict(legacyId='L1', route='/old', behaviorDigest='a'*64)
        new = dict(old, route='/new', behaviorDigest='b'*64)
        record = dict(legacyId='L1', sourcePath='viewer', legacyBehavior='navigate', mappingKind='1:1',
                      migrationStrategy='adapter', risk='low', owner='dev', status='VERIFIED',
                      evidenceDigest='a'*64, targetSpecId='GUI-005', targetComponentId='C1', testIds=['T1'])
        self.assertFalse(migration.compare_behavior_contracts([old], [new], [record])['complete'])
        record['evidenceDigest'] = 'b'*64
        self.assertTrue(migration.compare_behavior_contracts([old], [new], [record])['complete'])
        self.assertFalse(migration.compare_behavior_contracts([old], [], [record])['complete'])

    def test_data_rollback_requires_restore_and_compatibility(self):
        plan = dict(layers=['schema-data'], targetCanReadCurrentSchema=True,
                    preservationTestDigest='a'*64, stopConditions=['data loss'], recoveryProcedure='restore')
        self.assertEqual(migration.evaluate_rollback(plan)['status'], 'BLOCKED')
        plan.update(backupDigest='b'*64, restoreTestDigest='c'*64)
        self.assertEqual(migration.evaluate_rollback(plan)['status'], 'REQUIRES_EVIDENCE_REVIEW')
        plan['targetCanReadCurrentSchema'] = False
        self.assertEqual(migration.evaluate_rollback(plan)['status'], 'BLOCKED')
