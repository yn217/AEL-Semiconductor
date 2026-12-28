import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import unittest

from sael.core.backup_recovery_model import check_manifest


H = 'a' * 64


def manifest():
    return dict(backupId='B1', formatVersion=1, createdAt='2026-12-22T00:00:00Z', projectId='P',
                profileId='default', snapshotRefs=[dict(kind='git-commit', ref='abc', dirty=True)],
                schemaVersions={'record': '1'}, scopeDigest=H,
                files=[dict(relativePath='specs/a.md', kind='source', byteLength=3, sha256=H, required=True)],
                excludedRefs=[])


class BackupScopeTests(unittest.TestCase):
    def test_dirty_commit_cannot_prove_worktree_is_backed_up(self):
        m = manifest()
        result = check_manifest(m)
        self.assertEqual(result['restorability'], 'unknown')
        self.assertIn('dirty_scope_unspecified', [f['code'] for f in result['findings']])
        m['dirtySources'] = ['specs/a.md']
        self.assertEqual(check_manifest(m)['restorability'], 'full')
        m['dirtySources'].append('rtl/new.sv')
        self.assertEqual(check_manifest(m)['restorability'], 'unknown')

    def test_explicit_dirty_exclusion_is_not_a_full_backup(self):
        m = manifest()
        m['dirtySources'] = ['rtl/new.sv']
        m['excludedRefs'] = [dict(ref='rtl/new.sv', reason='dirty-excluded')]
        result = check_manifest(m)
        self.assertEqual(result['restorability'], 'reference_only')
        self.assertIn('dirty_source_excluded', [f['code'] for f in result['findings']])
        m['dirtySources'] = ['specs/a.md']
        m['excludedRefs'][0]['ref'] = 'specs/a.md'
        self.assertEqual(check_manifest(m)['restorability'], 'unknown')

    def test_paths_cannot_alias_or_use_windows_streams(self):
        for path in ('specs/./a.md', 'specs//a.md', 'specs/a.md:stream', 'NUL', '.', '../a.md'):
            with self.subTest(path=path):
                m = manifest(); m['dirtySources'] = []
                m['files'][0]['relativePath'] = path
                self.assertIn('unsafe_path', [f['code'] for f in check_manifest(m)['findings']])

    def test_sensitive_git_and_cache_paths_are_not_bundled(self):
        for path in ('.git/config', '.sael-cache/index.db', 'cfg/provider-config.json'):
            with self.subTest(path=path):
                m = manifest(); m['dirtySources'] = []
                m['files'][0].update(relativePath=path, kind='config')
                self.assertIn('sensitive_file_included', [f['code'] for f in check_manifest(m)['findings']])

    def test_untyped_kind_and_exclusion_reason_are_diagnostics(self):
        m = manifest(); m['dirtySources'] = []
        m['files'][0]['kind'] = []
        m['excludedRefs'] = [dict(ref='x', reason=[])]
        codes = [f['code'] for f in check_manifest(m)['findings']]
        self.assertIn('bad_kind', codes)
        self.assertIn('bad_value', codes)

    def test_empty_snapshot_has_no_restorable_content(self):
        m = manifest(); m['dirtySources'] = []
        m['snapshotRefs'] = [dict(kind='snapshot', ref='S', dirty=False)]
        m['files'] = []
        result = check_manifest(m)
        self.assertEqual(result['restorability'], 'unknown')
        self.assertIn('empty_backup_scope', [f['code'] for f in result['findings']])


if __name__ == '__main__':
    unittest.main()
