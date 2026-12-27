import sys
import os
import tempfile
import unittest
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Event
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_preview import path_page, _directory_listing


class PreviewPathPages(unittest.TestCase):
    def test_preview_uses_cached_config_without_initializing_full_model(self):
        import json
        import source_preview
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            config = json.loads((Path(__file__).resolve().parents[1] /
                                 'examples/sync_fifo/sael.project.yaml').read_text(encoding='utf8'))
            path = root / 'sael.project.yaml'
            path.write_text(json.dumps(config), encoding='utf8')
            with patch('model_loader.Model.__init__', side_effect=AssertionError('full model initialized')), \
                    patch('model_loader.validators', side_effect=AssertionError('record schemas initialized')), \
                    patch.object(source_preview, 'read_object', wraps=source_preview.read_object) as read:
                first = source_preview.PreviewProject(root)
                self.assertEqual(source_preview.PreviewProject(root).profile, first.profile)
                self.assertEqual(read.call_count, 1)
                with self.assertRaises(ValueError):
                    source_preview.PreviewProject(root, 'unknown-profile')
                config['defaultProfile'] = 'unknown-profile'
                path.write_text(json.dumps(config), encoding='utf8')
                with self.assertRaises(ValueError):
                    source_preview.PreviewProject(root)
                self.assertEqual(read.call_count, 2)

    def test_concurrent_directory_listing_shares_build_and_retries_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp).resolve()
            (directory / 'a.md').touch()
            started, waiting, release = Event(), Event(), Event()
            class ObservedFuture(Future):
                def result(self, timeout=None):
                    waiting.set()
                    return super().result(timeout)
            def fail_build(path):
                started.set()
                if not release.wait(5):
                    raise TimeoutError('test synchronization')
                raise PermissionError('directory unavailable')
            with patch('source_preview.Future', ObservedFuture), patch(
                    'source_preview._build_directory_listing', side_effect=fail_build) as build:
                with ThreadPoolExecutor(max_workers=2) as pool:
                    first = pool.submit(_directory_listing, directory)
                    self.assertTrue(started.wait(5))
                    second = pool.submit(_directory_listing, directory)
                    try:
                        self.assertTrue(waiting.wait(5))
                    finally:
                        release.set()
                    for result in (first, second):
                        with self.assertRaises(PermissionError):
                            result.result(timeout=5)
                self.assertEqual(build.call_count, 1)
            self.assertEqual(_directory_listing(directory), (('a.md', False),))

    def test_directory_listing_reused_and_invalidated(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp).resolve()
            (directory / 'a.md').touch()
            with patch('source_preview.os.scandir', wraps=os.scandir) as scan:
                first = _directory_listing(directory)
                self.assertIs(_directory_listing(directory), first)
                self.assertEqual(scan.call_count, 1)
                (directory / 'b.md').touch()
                stat = directory.stat()
                os.utime(directory, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2_000_000_000))
                self.assertEqual(_directory_listing(directory), (('a.md', False), ('b.md', False)))
                self.assertEqual(scan.call_count, 2)

    def test_oversized_directory_uses_bounded_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            directory = root / 'specs'
            directory.mkdir()
            for name in ('a.md', 'b.md', 'c.md'):
                (directory / name).touch()
            model = SimpleNamespace(root=root, profile='default', config={'roots': {'specs': ['specs']}, 'ignore': []},
                                    ignored=lambda path: False)
            with patch('source_preview._directory_name_limit', 2), patch('source_preview.PreviewProject', return_value=model):
                first = path_page(root, limit=2)
                second = path_page(root, limit=2, cursor=first['nextCursor'])
                self.assertEqual(first['items'] + second['items'], ['specs/a.md', 'specs/b.md', 'specs/c.md'])

    def test_large_directory_batches_reach_last_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            directory = root / 'specs'
            directory.mkdir()
            for i in range(2050):
                (directory / f'{i:05}.txt').touch()
            (directory / 'zz.md').touch()
            model = SimpleNamespace(root=root, profile='default', config={'roots': {'specs': ['specs']}, 'ignore': []},
                                    ignored=lambda path: False)
            with patch('source_preview.PreviewProject', return_value=model):
                result = path_page(root, query='zz', budget=20000)
                self.assertEqual(result['items'], ['specs/zz.md'])
                self.assertIsNone(result['nextCursor'])

    def test_resume_bounded_scan_and_bind_cursor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for name in ('a/one.md', 'a/two.md', 'b/three.md', 'b/four.sv', 'z/five.md'):
                path = root / 'specs' / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('text', encoding='utf8')
            model = SimpleNamespace(root=root, profile='default',
                                    config={'roots': {'specs': ['specs', 'specs/a'], 'rtl': ['specs']}, 'ignore': []},
                                    ignored=lambda path: False)
            with patch('source_preview.PreviewProject', return_value=model):
                cursor, found, pages = None, [], 0
                while True:
                    page = path_page(root, query='md', cursor=cursor, limit=2, budget=2)
                    found.extend(page['items'])
                    pages += 1
                    cursor = page['nextCursor']
                    if cursor is None:
                        break
                    with self.assertRaises(ValueError):
                        path_page(root, query='different', cursor=cursor)
                    with self.assertRaises(ValueError):
                        path_page(root, kind='rtl', query='md', cursor=cursor)
                    self.assertLess(pages, 20)
                self.assertEqual(found, ['specs/a/one.md', 'specs/a/two.md', 'specs/b/three.md', 'specs/z/five.md'])
                self.assertGreater(pages, 2)
                with self.assertRaises(ValueError):
                    path_page(root, cursor='not-a-cursor')


if __name__ == '__main__':
    unittest.main()
