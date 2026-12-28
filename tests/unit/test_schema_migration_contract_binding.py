from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import schema_migration as migration
from model_loader import validate_migration_candidate


VERSIONS = dict(recordSchemaVersion=1, projectSchemaVersion=1, apiMajor=1,
                indexFormatVersion=1, uiSettingsFormatVersion=1)


def rename(record):
    return dict(record, text=record['body'])


class MigrationContractBinding(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'store'
        migration.init_store(self.root, {'records.json': {'schemaVersion': 1, 'records': [
            {'id': 'R1', 'kind': 'Requirement', 'body': 'reset'},
            {'id': 'A1', 'kind': 'Review', 'decision': 'approved', 'target': 'R1'},
        ]}})

    def test_candidate_keeps_version_axes_and_step_contract(self):
        step = migration.Step(1, 2, rename, target_kind='Requirement', version='rename-v1')
        before = migration.manifest(migration.open_current(self.root))
        plan = migration.plan(self.root, iter([step]), 2)
        candidate = migration.describe_plan(plan, plan_id='MP-1', source_versions=VERSIONS,
            target_versions=dict(VERSIONS, recordSchemaVersion=2), compatibility='major')
        validate_migration_candidate(candidate)
        self.assertEqual(candidate['steps'][0]['targetKind'], 'Requirement')
        self.assertEqual(candidate['steps'][0]['transformVersion'], 'rename-v1')
        self.assertEqual(candidate['targetVersions']['apiMajor'], 1)
        self.assertEqual(migration.manifest(migration.open_current(self.root)), before)
        journal = migration.migrate(self.root, plan['planDigest'], [step], 2, confirmed_by='reviewer')
        projected = migration.describe_journal(journal, candidate)
        validate_migration_candidate(projected, candidate)
        self.assertEqual(projected['completedSteps'], ['step-1'])
        self.assertEqual(projected['state'], 'committed')
        with self.assertRaises(migration.MigrationRefused):
            migration.describe_journal(journal, dict(candidate, sourceManifestDigest='a' * 64))
        import json
        records = json.loads((migration.open_current(self.root) / 'records.json').read_text())['records']
        self.assertEqual(records[0]['text'], 'reset')
        self.assertNotIn('text', records[1])
        self.assertEqual(journal['state'], 'committed')

    def test_unknown_invariants_and_changed_step_metadata_are_refused(self):
        step = migration.Step(1, 2, rename, target_kind='Requirement')
        bad = migration.Step(1, 2, rename, post_invariants=('unverified',))
        self.assertEqual(migration.plan(self.root, [bad], 2)['compatibility'], 'incompatible')
        plan = migration.plan(self.root, [step], 2)
        altered = migration.Step(1, 2, rename, target_kind='Other')
        with self.assertRaises(migration.MigrationRefused):
            migration.migrate(self.root, plan['planDigest'], [altered], 2, confirmed_by='reviewer')

    def test_nonrecord_changes_are_not_inferred_from_record_migration(self):
        plan = migration.plan(self.root, [migration.Step(1, 2, rename, target_kind='Requirement')], 2)
        candidate = migration.describe_plan(plan, plan_id='MP-2', source_versions=VERSIONS,
            target_versions=dict(VERSIONS, recordSchemaVersion=2, indexFormatVersion=2), compatibility='major')
        self.assertEqual(candidate['compatibility'], 'unknown')
        self.assertTrue(candidate['diagnostics'])
        with self.assertRaises(migration.MigrationRefused):
            migration.describe_plan(plan, plan_id='MP-3', source_versions=dict(VERSIONS, recordSchemaVersion=3),
                target_versions=dict(VERSIONS, recordSchemaVersion=2))

    def test_resume_requires_ordered_unique_step_evidence(self):
        steps = [dict(id='one', inputHash='a', outputHash='b'), dict(id='two', inputHash='b', outputHash='c')]
        journal = dict(planDigest='plan', completedSteps=[steps[0]])
        self.assertEqual(migration.check_resume(journal, 'plan', steps).action, 'resume')
        self.assertEqual(migration.check_resume(dict(journal, completedSteps=[steps[1]]), 'plan', steps).action, 'refuse')
        self.assertEqual(migration.check_resume(journal, 'plan', steps + [steps[0]]).action, 'refuse')
        self.assertEqual(migration.check_resume(dict(journal, completedSteps=[dict(steps[0], outputHash='')]),
                                                'plan', steps).action, 'refuse')
        self.assertEqual(migration.check_downgrade(0, 1).action, 'unknown')

    def test_unknown_journal_state_never_recovers_as_old_generation(self):
        journal = dict(id='mig-test', state='mystery', newGeneration='g0002', sourceGeneration='g0001',
                       preDigest=migration.digest(migration.manifest(migration.open_current(self.root))))
        migration._save_journal(self.root, journal)
        with self.assertRaises(migration.RecoveryRequired):
            migration.recover_store(self.root)
        with self.assertRaises(migration.RecoveryRequired):
            migration.open_current(self.root)

    def test_conversion_hashes_are_bound_to_dry_run_and_replay(self):
        steps = [migration.Step(1, 2, rename, target_kind='Requirement')]
        plan = migration.plan(self.root, steps, 2)
        trace = plan['conversionTrace']['records.json']
        self.assertEqual((trace[0]['source'], trace[0]['target']), (1, 2))
        self.assertNotEqual(trace[0]['inputHash'], trace[0]['outputHash'])
        journal = migration.migrate(self.root, plan['planDigest'], steps, 2, confirmed_by='reviewer')
        self.assertEqual(journal['conversionTrace'], plan['conversionTrace'])
        journal['conversionTrace']['records.json'][0]['outputHash'] = 'changed'
        migration._save_journal(self.root, journal)
        with self.assertRaises(migration.RecoveryRequired):
            migration.migrate(self.root, plan['planDigest'], steps, 2, confirmed_by='reviewer')
