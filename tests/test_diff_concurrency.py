import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import source_diff


class DiffConcurrencyTest(unittest.TestCase):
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
        entered, release = threading.Event(), threading.Event()
        calls = []
        def compute(project, before, after):
            calls.append(before.path)
            if before.path == 'slow-fixture':
                entered.set()
                if not release.wait(5):
                    raise RuntimeError('test timeout')
            return ([before.path], 1)
        slow = SimpleNamespace(path='slow-fixture', hash='before')
        fast = SimpleNamespace(path='fast-fixture', hash='before')
        after = SimpleNamespace(hash='concurrency-fixture')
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
