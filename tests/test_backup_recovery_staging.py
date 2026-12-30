import tests  # checkout bootstrap
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sael.storage import backup_recovery as backup


class BackupStagingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / 'project'
        self.destination = Path(temp.name) / 'backup'
        self.project.mkdir()
        self.destination.mkdir()
        (self.project / 'source.sv').write_text('module m; endmodule\n')
        self.entries = [dict(path='source.sv', kind='source')]

    def create(self, **kwargs):
        return backup.create_backup(self.project, self.entries, self.destination,
                                    destination_approved=True, **kwargs)

    def test_credentials_are_not_copied_by_default(self):
        for name in ('provider-config.json', 'server.p12', '.netrc'):
            (self.project / name).write_bytes(b'private')
            self.entries.append(dict(path=name, kind='config'))
        manifest = self.create()
        self.assertEqual([f['relativePath'] for f in manifest['files']], ['source.sv'])
        self.assertEqual({e['ref'] for e in manifest['excludedRefs']},
                         {'provider-config.json', 'server.p12', '.netrc'})

    def test_staged_file_corruption_prevents_publication(self):
        replace = backup.os.replace

        def corrupt(src, dst):
            replace(src, dst)
            if Path(dst).name == 'manifest.json':
                (Path(dst).parent / 'files' / 'source.sv').write_bytes(b'corrupt')

        with patch.object(backup.os, 'replace', side_effect=corrupt):
            with self.assertRaisesRegex(backup.BackupError, 'verification failed'):
                self.create()
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_size_change_after_plan_is_not_published(self):
        plan = backup.plan_backup

        def mutate(*args, **kwargs):
            result = plan(*args, **kwargs)
            (self.project / 'source.sv').write_bytes(b'longer source than planned' * 5)
            return result

        with patch.object(backup, 'plan_backup', side_effect=mutate):
            with self.assertRaises(backup.InputChanged):
                self.create()
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_invalid_snapshot_reference_is_not_published(self):
        with self.assertRaisesRegex(backup.BackupError, 'snapshot references'):
            self.create(snapshot_refs=[dict(kind='snapshot', ref='S')])
        self.assertEqual(list(self.destination.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
