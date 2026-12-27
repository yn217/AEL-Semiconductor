import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import source_index
import worktree_identity

SHA = 'a' * 40


def fake_repo(base):
    main = base / 'main'
    git = main / '.git'
    (git / 'refs' / 'heads').mkdir(parents=True)
    (git / 'HEAD').write_text('ref: refs/heads/main\n')
    (git / 'refs' / 'heads' / 'main').write_text(SHA + '\n')
    return main


def fake_worktree(main, path, name, back_ok=True):
    admin = main / '.git' / 'worktrees' / name
    admin.mkdir(parents=True)
    path.mkdir(parents=True)
    (path / '.git').write_text('gitdir: ' + str(admin) + '\n')
    (admin / 'commondir').write_text('../..\n')
    (admin / 'gitdir').write_text(str(path / '.git' if back_ok else main / 'other') + '\n')
    (admin / 'HEAD').write_text('ref: refs/heads/' + name + '\n')
    (main / '.git' / 'refs' / 'heads' / name).write_text('b' * 40 + '\n')
    return path


class WorktreeIdentityTest(unittest.TestCase):
    def test_relative_backpointer_and_invalid_ref(self):
        with TemporaryDirectory() as t:
            base = Path(t).resolve()
            main = fake_repo(base)
            path = fake_worktree(main, base / 'w', 'one')
            admin = main / '.git' / 'worktrees' / 'one'
            (admin / 'gitdir').write_text(os.path.relpath(path / '.git', admin) + '\n')
            self.assertEqual(worktree_identity.identify(path)['kind'], 'linked')
            (admin / 'HEAD').write_text('ref: refs/heads/..\\outside\n')
            self.assertIsNone(worktree_identity.identify(path)['headCommit'])

    def test_non_git_is_none_and_keeps_legacy_key(self):
        import hashlib
        with TemporaryDirectory() as t:
            root = Path(t).resolve()
            self.assertIsNone(worktree_identity.identify(root))
            self.assertEqual(worktree_identity.cache_key(root),
                             hashlib.sha256(os.fsencode(root)).hexdigest())

    def test_main_checkout_keeps_legacy_key(self):
        import hashlib
        with TemporaryDirectory() as t:
            main = fake_repo(Path(t).resolve())
            identity = worktree_identity.identify(main)
            self.assertEqual((identity['kind'], identity['headCommit']), ('main', SHA))
            self.assertEqual(worktree_identity.cache_key(main),
                             hashlib.sha256(os.fsencode(main.resolve())).hexdigest())

    def test_linked_worktrees_are_separate(self):
        with TemporaryDirectory() as t:
            base = Path(t).resolve()
            main = fake_repo(base)
            a = fake_worktree(main, base / 'wa', 'a')
            b = fake_worktree(main, base / 'wb', 'b')
            ia, ib = worktree_identity.identify(a), worktree_identity.identify(b)
            self.assertEqual((ia['kind'], ib['kind']), ('linked', 'linked'))
            self.assertEqual(ia['commonDir'], ib['commonDir'])
            self.assertNotEqual(ia['gitDir'], ib['gitDir'])
            self.assertEqual(ia['headCommit'], 'b' * 40)
            keys = {worktree_identity.cache_key(p) for p in (main, a, b)}
            self.assertEqual(len(keys), 3)

    def test_recreated_path_with_other_admin_dir_changes_key(self):
        with TemporaryDirectory() as t:
            base = Path(t).resolve()
            main = fake_repo(base)
            path = fake_worktree(main, base / 'w', 'one')
            first = worktree_identity.cache_key(path)
            shutil.rmtree(path)
            fake_worktree(main, path, 'two')
            self.assertNotEqual(first, worktree_identity.cache_key(path))

    def test_inconsistent_backpointer_is_unverified(self):
        with TemporaryDirectory() as t:
            base = Path(t).resolve()
            main = fake_repo(base)
            path = fake_worktree(main, base / 'w', 'x', back_ok=False)
            self.assertEqual(worktree_identity.identify(path)['kind'], 'unverified')

    def test_malformed_git_file_and_bad_ref(self):
        with TemporaryDirectory() as t:
            root = Path(t).resolve()
            (root / '.git').write_text('garbage')
            self.assertIsNone(worktree_identity.identify(root))
            main = fake_repo(root / 'r')
            (main / '.git' / 'HEAD').write_text('ref: refs/../../x\n')
            self.assertIsNone(worktree_identity.identify(main)['headCommit'])

    def test_packed_ref_beyond_one_megabyte(self):
        with TemporaryDirectory() as t:
            main = fake_repo(Path(t).resolve())
            git = main / '.git'
            (git / 'refs/heads/main').unlink()
            with (git / 'packed-refs').open('w', encoding='utf8') as stream:
                stream.write(('# padding\n' * 110000) + SHA + ' refs/heads/main\n')
            self.assertEqual(worktree_identity.identify(main)['headCommit'], SHA)

    def test_cache_dir_isolated_per_worktree(self):
        with TemporaryDirectory() as t:
            base = Path(t).resolve()
            main = fake_repo(base)
            a = fake_worktree(main, base / 'wa', 'a')
            b = fake_worktree(main, base / 'wb', 'b')
            old = os.environ.get('LOCALAPPDATA')
            os.environ['LOCALAPPDATA'] = str(base / 'cache')
            try:
                da, db = source_index.cache_dir(a), source_index.cache_dir(b)
            finally:
                if old is None:
                    del os.environ['LOCALAPPDATA']
                else:
                    os.environ['LOCALAPPDATA'] = old
            self.assertNotEqual(da, db)

    @unittest.skipUnless(shutil.which('git'), 'git not installed')
    def test_real_git_worktrees(self):
        with TemporaryDirectory() as t:
            base = Path(t).resolve()
            main = base / 'repo'
            env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)

            def git(*args):
                subprocess.run(['git', '-C', str(main), '-c', 'user.name=t', '-c', 'user.email=t@e', *args],
                               check=True, capture_output=True, env=env)
            main.mkdir()
            git('init', '-q')
            git('commit', '-q', '--allow-empty', '-m', 'x')
            git('worktree', 'add', '-q', '-b', 'w1', str(base / 'w1'))
            git('worktree', 'add', '-q', '-b', 'w2', str(base / 'w2'))
            i1, i2 = worktree_identity.identify(base / 'w1'), worktree_identity.identify(base / 'w2')
            self.assertEqual((i1['kind'], i2['kind']), ('linked', 'linked'))
            self.assertEqual(i1['headCommit'], i2['headCommit'])
            self.assertNotEqual(worktree_identity.cache_key(base / 'w1'), worktree_identity.cache_key(base / 'w2'))


if __name__ == '__main__':
    unittest.main()
