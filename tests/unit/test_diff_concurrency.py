import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import source_diff


class DiffConcurrencyTest(unittest.TestCase):
    def test_blob_materialization_does_not_block_unrelated_readers(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def git(*args):
                return subprocess.run(['git', '-C', folder, *args], check=True,
                    capture_output=True, text=True).stdout.strip()
            git('init')
            (root / 'slow.sv').write_text('module slow; endmodule\n', encoding='utf8')
            (root / 'fast.sv').write_text('module fast; endmodule\n', encoding='utf8')
            git('add', '.')
            git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-m', 'base')
            slow_oid = git('rev-parse', 'HEAD:slow.sv')
            entered, release = threading.Event(), threading.Event()
            materialize = source_diff._materialize_blob
            calls = []
            def build(project, oid):
                calls.append(oid)
                if oid == slow_oid:
                    entered.set()
                    if not release.wait(5):
                        raise TimeoutError()
                return materialize(project, oid)
            def read(path):
                with source_diff.open_old_source(root, 'HEAD', path) as (_, source):
                    return source.read(1, 1)[0]
            with patch.object(source_diff, '_materialize_blob', side_effect=build), ThreadPoolExecutor(3) as pool:
                first = pool.submit(read, 'slow.sv')
                self.assertTrue(entered.wait(5))
                second = pool.submit(read, 'slow.sv')
                try:
                    self.assertIn('fast', pool.submit(read, 'fast.sv').result(3))
                finally:
                    release.set()
                self.assertEqual(first.result(5), second.result(5))
            self.assertEqual(calls.count(slow_oid), 1)

    def test_evicted_blob_remains_available_to_active_reader(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def git(*args):
                return subprocess.run(['git', '-C', folder, *args], check=True,
                                      capture_output=True).stdout.decode().strip()
            git('init')
            for n in range(3):
                (root / f'{n}.sv').write_text(f'module m{n}; endmodule\n', encoding='utf8')
            git('add', '.')
            git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-m', 'fixture')
            commit = git('rev-parse', 'HEAD')
            with source_diff.open_old_source(root, commit, '0.sv') as (_, first):
                with source_diff.open_old_source(root, commit, '1.sv'):
                    pass
                with source_diff.open_old_source(root, commit, '2.sv'):
                    pass
                self.assertTrue(first.path.exists())
                self.assertIn('m0', first.read(1, 1)[0])
            self.assertFalse(first.path.exists())

    def test_unrelated_alignment_does_not_wait_and_same_key_is_shared(self):
        class FixtureSource:
            def __init__(self, path, hash):
                self.path, self.hash = path, hash
                path.write_text('fixture\n', encoding='utf8')
            def check(self, stream):
                pass
        entered, release = threading.Event(), threading.Event()
        calls = []
        def compute(project, before, after):
            calls.append(before.path.name)
            if before.path.name == 'slow-fixture':
                entered.set()
                if not release.wait(5):
                    raise RuntimeError('test timeout')
            return ([before.path.name], 1)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            slow = FixtureSource(root / 'slow-fixture', 'before')
            fast = FixtureSource(root / 'fast-fixture', 'before')
            after = FixtureSource(root / 'after-fixture', 'concurrency-fixture')
            with patch.object(source_diff, '_compute_alignment', side_effect=compute), ThreadPoolExecutor(3) as pool:
                first = pool.submit(source_diff.alignment, '.', slow, after)
                self.assertTrue(entered.wait(5))
                second = pool.submit(source_diff.alignment, '.', slow, after)
                try:
                    self.assertEqual(pool.submit(source_diff.alignment, '.', fast, after).result(2)[0], ['fast-fixture'])
                finally:
                    release.set()
                self.assertEqual(first.result(5), second.result(5))
                self.assertEqual(calls.count('slow-fixture'), 1)


if __name__ == '__main__':
    unittest.main()
