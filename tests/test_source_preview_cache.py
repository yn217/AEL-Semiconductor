import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import Changed, Source, PREVIEW_CACHE_BYTES, PREVIEW_CACHE_PAGES, version


class SourcePreviewCacheTest(unittest.TestCase):
    def test_shared_window_is_copied_and_revalidated(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'source.txt'
            path.write_text('甲\n' + 'x' * 9000 + '\nlast\n', encoding='utf8')
            source = Source(path, version(path.stat()))
            started, release = threading.Event(), threading.Event()
            original = source._preview

            def delayed(*args):
                started.set()
                if not release.wait(5):
                    raise TimeoutError('test synchronization')
                return original(*args)

            with patch.object(source, '_preview', side_effect=delayed) as read:
                with ThreadPoolExecutor(max_workers=4) as pool:
                    jobs = [pool.submit(source.preview, 1, 3) for _ in range(4)]
                    self.assertTrue(started.wait(5))
                    release.set()
                    pages = [job.result(timeout=5) for job in jobs]
                self.assertEqual(read.call_count, 1)
            self.assertEqual(pages[0]['truncated'], [2])
            pages[0]['rows'][0] = 'modified'
            self.assertEqual(source.preview(1, 3)['rows'][0], '甲')
            path.write_text('replacement with different length', encoding='utf8')
            with self.assertRaises(Changed):
                source.preview(1, 3)

    def test_lru_limits_and_failed_build_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'source.txt'
            path.write_text(('x' * 4000 + '\n') * 250, encoding='utf8')
            source = Source(path, version(path.stat()))
            with patch.object(source, '_preview', side_effect=OSError('read failed')):
                with self.assertRaises(OSError):
                    source.preview(1, 1)
            for line in range(1, 251, 3):
                source.preview(line, 3)
            self.assertLessEqual(len(source._preview_pages), PREVIEW_CACHE_PAGES)
            self.assertLessEqual(source._preview_bytes, PREVIEW_CACHE_BYTES)
            self.assertNotIn((1, 3), source._preview_pages)
            self.assertEqual(source.preview(1, 1)['rows'], ['x' * 4000])


if __name__ == '__main__':
    unittest.main()
