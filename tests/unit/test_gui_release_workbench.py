import subprocess
import sqlite3
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from sael.core import gui_release_workbench as workbench


class GuiReleaseWorkbenchTest(unittest.TestCase):
    def test_restore_evidence_must_cover_all_current_stores(self):
        context = dict(projectId='P', snapshotId='S', profileId='F')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            coverage = root / '.sael/coverage'
            coverage.mkdir(parents=True)
            names = ['.sael/coverage/human-reviews.sqlite3', '.sael/coverage/gui-release.sqlite3']
            for name in names:
                db = sqlite3.connect(root / name)
                try:
                    db.execute('CREATE TABLE decisions(value TEXT)')
                    db.commit()
                finally:
                    db.close()
            def backup_plan(paths):
                preview = workbench.backup_preview(root, context, paths)
                backup = workbench.create_backup(root, context, paths, preview['previewDigest'])
                restore = workbench.stage_restore(root, context, backup['backupId'])
                staged = workbench.stage_restore(root, context, backup['backupId'], restore['previewDigest'], True)
                return dict(layers=['schema-data'], backupId=backup['backupId'], backupDigest=restore['previewDigest'],
                            restoreId=staged['restoreId'], restoreTestDigest=staged['restoreDigest'])
            partial = workbench.verify_migration_backups(root, context, [backup_plan(names[:1])])[0]
            self.assertFalse(partial['verified'])
            self.assertEqual(partial['missingSources'], [names[1]])
            complete = workbench.verify_migration_backups(root, context, [backup_plan(names)])[0]
            self.assertTrue(complete['verified'])
            self.assertEqual(complete['missingSources'], [])

    def test_build_identity_tracks_runtime_contracts_and_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                subprocess.run(['git', '-C', str(root), *args], check=True, capture_output=True)
            git('init')
            git('config', 'user.email', 'test@example.invalid')
            git('config', 'user.name', 'Test')
            (root / 'contracts').mkdir()
            contract = root / 'contracts' / 'runtime.json'
            contract.write_text('{}', encoding='utf-8')
            git('add', '.')
            git('commit', '-m', 'fixture')
            self.assertTrue(workbench.implementation_identity(root)['clean'])
            contract.write_text('{"changed":true}', encoding='utf-8')
            self.assertFalse(workbench.implementation_identity(root)['clean'])
            git('checkout', '--', 'contracts/runtime.json')
            (root / 'viewer').mkdir()
            (root / 'viewer' / 'new.js').write_text('export {};', encoding='utf-8')
            self.assertFalse(workbench.implementation_identity(root)['clean'])
            (root / 'viewer' / 'new.js').unlink()
            (root / 'notes.md').write_text('notes', encoding='utf-8')
            self.assertTrue(workbench.implementation_identity(root)['clean'])

    def test_acceptance_candidates_preserve_unexpanded_ranges(self):
        context = dict(projectId='P', snapshotId='S', profileId='F')
        result = workbench.action(Path('.'), context, 'acceptance-candidates')
        rows = {row['id']: row for row in result['candidates']}
        self.assertEqual(len(rows), 983)
        self.assertEqual(rows['SC-T20']['issue'], 644)
        self.assertEqual(rows['WF-T01〜08']['state'], 'UNEXPANDED')
        self.assertEqual(rows['DS-T68']['issue'], 669)
        self.assertEqual(rows['PF-T65']['issue'], 668)
        self.assertEqual(rows['UE-T56']['issue'], 670)
        self.assertEqual(rows['OE-T01〜20']['state'], 'UNEXPANDED')
        self.assertEqual(rows['AT-T01〜24']['state'], 'UNEXPANDED')
        self.assertEqual(rows['MG-T60']['state'], 'PROPOSED')
        self.assertTrue(all(row['expected'] is None for row in rows.values()))
        self.assertFalse(result['approved'])

    def test_usability_report_returns_aggregates_only(self):
        fixture = Path(__file__).resolve().parents[1] / 'contracts/gui-usability-study-synthetic.json'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'study.json').write_bytes(fixture.read_bytes())
            result = workbench.usability_report(root, 'study.json')
            self.assertEqual(result['report']['measurementType'], 'synthetic')
            self.assertFalse(result['approved'])
            self.assertNotIn('participantId', json.dumps(result))
            with self.assertRaises(ValueError):
                workbench.usability_report(root, '../study.json')

    def test_gate_requires_matching_clean_running_build(self):
        context = dict(projectId='P', snapshotId='S', profileId='F')
        manifest = dict(**context, commitSha='a'*40, obligations=[], runs=[],
                        guiGatePolicy={'G0': {}}, guiGateBaseline={'commitSha': 'a'*40},
                        migration={}, mappingGroups=[], behaviorInventories={'before': [], 'after': []},
                        featureFlags=[], flagsNotRequiredReason='No staged switches in this fixture',
                        dataPreview={'before': [dict(id='R', sourceDigest='a'*64, references=[],
                            approvalHistory=[], evidence=[], expectedSet=[])], 'after': []},
                        rollbackPlans=[dict(layers=['ui-flag', 'frontend', 'api', 'schema-data'],
                            targetCanReadCurrentSchema=True, preservationTestDigest='a'*64,
                            backupDigest='b'*64, restoreTestDigest='c'*64,
                            stopConditions=['corruption'], recoveryProcedure='restore backup')])
        manifest['dataPreview']['after'] = manifest['dataPreview']['before']
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
            with patch.object(workbench.gate, 'evaluate_gui_gates', return_value={'status': 'PASS'}), \
                 patch.object(workbench.migration, 'summarize', return_value={'complete': True}), \
                 patch.object(workbench.migration, 'validate_mapping_groups'), \
                 patch.object(workbench, 'verify_migration_backups', return_value=[{'verified': True}]), \
                 patch.object(workbench.migration, 'compare_behavior_contracts', return_value={'complete': True}):
                for build, status in ((dict(commitSha='a'*40, clean=True), 'REQUIRES_INDEPENDENT_REVIEW'),
                                      (dict(commitSha='a'*40, clean=False), 'BLOCKED'),
                                      (dict(commitSha='b'*40, clean=True), 'BLOCKED')):
                    with patch.object(workbench, 'implementation_identity', return_value=build):
                        self.assertEqual(workbench.evaluate(root, context, 'manifest.json')['status'], status)

    def test_backup_restore_is_scoped_non_destructive_and_detects_tampering(self):
        context = dict(projectId='P', snapshotId='S', profileId='F', instanceId='one')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / '.sael/coverage/source.sqlite3'
            path.parent.mkdir(parents=True)
            db = sqlite3.connect(path)
            try:
                with db:
                    db.execute('CREATE TABLE items(value TEXT)')
                    db.execute("INSERT INTO items VALUES ('original')")
            finally:
                db.close()
            names = ['.sael/coverage/source.sqlite3']
            preview = workbench.backup_preview(root, context, names)
            saved = workbench.create_backup(root, context, names, preview['previewDigest'])
            restarted = dict(context, instanceId='two')
            restore = workbench.stage_restore(root, restarted, saved['backupId'])
            staged = workbench.stage_restore(root, restarted, saved['backupId'], restore['previewDigest'], True)
            plan = dict(layers=['schema-data'], backupId=saved['backupId'], backupDigest=restore['previewDigest'],
                        restoreId=staged['restoreId'], restoreTestDigest=staged['restoreDigest'])
            self.assertTrue(workbench.verify_migration_backups(root, restarted, [plan])[0]['verified'])
            db = sqlite3.connect(path)
            try:
                with db:
                    db.execute("INSERT INTO items VALUES ('new decision')")
            finally:
                db.close()
            stale = workbench.verify_migration_backups(root, restarted, [plan])[0]
            self.assertFalse(stale['verified'])
            self.assertEqual(stale['changedSources'], names)
            self.assertFalse(workbench.verify_migration_backups(root, restarted, [dict(plan, backupDigest='wrong')])[0]['verified'])
            self.assertFalse(workbench.verify_migration_backups(root, dict(restarted, profileId='other'), [plan])[0]['verified'])
            restored_file = root / '.sael-workbench/gui-release-restores' / staged['restoreId'] / 'source.sqlite3'
            restored_file.write_bytes(b'corrupt')
            self.assertFalse(workbench.verify_migration_backups(root, restarted, [plan])[0]['verified'])
            self.assertFalse(staged['canonicalChanged'])
            self.assertTrue(path.exists())
            with self.assertRaises(ValueError):
                workbench.stage_restore(root, dict(context, profileId='other'), saved['backupId'])
            backup = root / '.sael-workbench/gui-release-backups' / saved['backupId'] / '0.sqlite3'
            backup.write_bytes(b'corrupt')
            with self.assertRaisesRegex(ValueError, 'digest'):
                workbench.stage_restore(root, context, saved['backupId'])

    def test_history_does_not_create_storage_and_paths_are_restricted(self):
        context = dict(projectId='P', snapshotId='S', profileId='F')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(workbench.action(root, context, 'history')['reports'], [])
            self.assertFalse((root / '.sael').exists())
            with self.assertRaises(ValueError):
                workbench.backup_preview(root, context, ['../outside.sqlite3'])
