import sqlite3
import tempfile
import unittest
from pathlib import Path
from sael.core import gui_release_workbench as workbench


class GuiReleaseWorkbenchTest(unittest.TestCase):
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
