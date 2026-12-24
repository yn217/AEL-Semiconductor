import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from source_index import IndexCancelled, open_source


class SourceSearchSlotTests(unittest.TestCase):
    def test_distinct_scans_are_bounded_and_waiters_can_cancel(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'source.sv'
            path.write_text('wire a;\n', encoding='utf8')
            source = open_source(path)
            entered = threading.Event()
            release = threading.Event()
            canceled = threading.Event()
            lock = threading.Lock()
            calls = []

            def scan(term, line, column, cancel):
                with lock:
                    calls.append(term)
                    if len(calls) == 2:
                        entered.set()
                if not release.wait(5):
                    raise TimeoutError('test scan timed out')
                return {'items': [], 'next': None}

            with patch.object(source, '_search_page', side_effect=scan), ThreadPoolExecutor(4) as pool:
                first = pool.submit(source.search_page, 'one')
                second = pool.submit(source.search_page, 'two')
                try:
                    self.assertTrue(entered.wait(5))
                    third = pool.submit(source.search_page, 'three', cancel=canceled)
                    duplicate = pool.submit(source.search_page, 'one')
                    canceled.set()
                    with self.assertRaises(IndexCancelled):
                        third.result(timeout=5)
                    self.assertCountEqual(calls, ['one', 'two'])
                finally:
                    release.set()
                self.assertEqual(first.result(timeout=5), duplicate.result(timeout=5))
                second.result(timeout=5)
                self.assertCountEqual(calls, ['one', 'two'])

    def test_failed_scan_releases_slot(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'source.sv'
            path.write_text('wire a;\n', encoding='utf8')
            source = open_source(path)
            with patch.object(source, '_search_page', side_effect=ValueError('failure')):
                with self.assertRaises(ValueError):
                    source.search_page('one')
            self.assertTrue(source._search_slots.acquire(blocking=False))
            self.assertTrue(source._search_slots.acquire(blocking=False))
            source._search_slots.release()
            source._search_slots.release()
