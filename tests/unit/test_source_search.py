import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor, Future
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_index import Changed, IndexCancelled, Source, version


class SourceSearchTest(unittest.TestCase):
    def test_concurrent_block_reads_share_one_read(self):
        from io import BytesIO
        from sael.source.search_blocks import SearchBlocks
        entered, waiting = threading.Event(), threading.Event()
        class SharedFuture(Future):
            def result(self, timeout=None):
                waiting.set()
                return super().result(timeout)
        class SlowStream(BytesIO):
            def read(self, size=-1):
                entered.set()
                if not waiting.wait(5):
                    raise TimeoutError()
                return super().read(size)
        class NoReadStream(BytesIO):
            def read(self, size=-1):
                raise AssertionError('duplicate read')
        cache = SearchBlocks(block_size=4)
        first, second = SlowStream(b'abcd'), NoReadStream(b'abcd')
        with patch('sael.source.search_blocks.Future', SharedFuture), ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(cache.read, first, 'version', 3)
            self.assertTrue(entered.wait(5))
            b = pool.submit(cache.read, second, 'version', 2)
            self.assertEqual(a.result(5), b'abc')
            self.assertEqual(b.result(5), b'ab')
        self.assertEqual((first.tell(), second.tell(), cache.bytes), (3, 2, 4))

    def test_search_blocks_reuse_versioned_reads_and_bound_memory(self):
        from io import BytesIO
        from sael.source.search_blocks import SearchBlocks
        class CountingStream(BytesIO):
            reads = 0
            def read(self, size=-1):
                self.reads += 1
                return super().read(size)
        stream = CountingStream(b'abcdefghijklmnop')
        cache = SearchBlocks(block_size=4, max_bytes=8)
        stream.seek(2)
        self.assertEqual(cache.read(stream, 'v1', 5), b'cdefg')
        self.assertEqual(stream.tell(), 7)
        stream.seek(1)
        self.assertEqual(cache.read(stream, 'v1', 6), b'bcdefg')
        self.assertEqual(stream.reads, 2)
        stream.seek(0)
        self.assertEqual(cache.read(stream, 'v2', 4), b'abcd')
        self.assertEqual(stream.reads, 3)
        self.assertLessEqual(cache.bytes, 8)

    def test_ascii_crlf_skip_preserves_byte_and_column_at_split(self):
        from source_index import LIMIT
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'windows.sv'
            # The literal overlap leaves six bytes at the end of this page.
            prefix = b'a' * (LIMIT - 6) + b'\r\n'
            path.write_bytes(prefix + b'wire needle;\r\n')
            source = Source(path, version(path.stat()))
            page = source._search_absent_page('needle', 1, 1, None)
            self.assertEqual(page['next'], dict(line=1, column=LIMIT - 5))
            self.assertEqual(source.byte_offset(**page['next']), LIMIT - 6)
            hits = source.search_page('needle', **page['next'])['items']
            self.assertEqual([(hit['line'], hit['column']) for hit in hits], [(2, 6)])

    def test_ascii_crlf_skip_tracks_lines_and_columns(self):
        from source_index import LIMIT
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'windows.sv'
            path.write_bytes(b'abc\r\n' * (LIMIT // 5 + 20) + b'needle\r\n')
            source = Source(path, version(path.stat()))
            page = source._search_absent_page('missing', 1, 1, None)
            offset = source.byte_offset(**page['next'])
            self.assertEqual(offset, LIMIT - len('missing') + 1)
            self.assertEqual(page['next'], dict(line=offset // 5 + 1, column=offset % 5 + 1))

    def test_large_japanese_crlf_absent_page_keeps_exact_cursor(self):
        from source_index import LIMIT
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'unicode.sv'
            line = '信号😀\r\n'
            repetitions = LIMIT // 4 + 100
            path.write_bytes((line * repetitions + 'needle\r\n').encode('utf8'))
            source = Source(path, version(path.stat()))
            page = source._search_absent_page('missing', 1, 1, None)
            # Each line contains three Unicode characters and one normalized LF.
            self.assertEqual(page['next'], dict(line=LIMIT // 4 + 1, column=1))
            self.assertEqual(source.byte_offset(**page['next']), len((line * (LIMIT // 4)).encode('utf8')))
            hits = source.search_page('needle', **page['next'])['items']
            self.assertEqual([(hit['line'], hit['column']) for hit in hits], [(repetitions + 1, 1)])

    def test_dense_long_line_pages_preserve_unicode_and_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'dense.sv'
            text = '😀' * 4095 + 'あああ' * 80 + '\r\n次ああ'
            path.write_bytes(text.encode('utf8'))
            source = Source(path, version(path.stat()))
            cursor, found = dict(line=1, column=1), []
            while cursor:
                page = source.search_page('ああ', **cursor)
                found.extend((item['line'], item['column']) for item in page['items'])
                cursor = page['next']
            lines = text.replace('\r\n', '\n').split('\n')
            expected = [(line, col + 1) for line, value in enumerate(lines, 1)
                        for col in range(len(value)) if value.startswith('ああ', col)]
            self.assertEqual(found, expected)

    def test_ascii_lf_skip_preserves_cursor_and_distant_hit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'generated.sv'
            prefix = b'wire abc;\n' * 220000 + b'assign '
            path.write_bytes(prefix + b'needle = 1;\n')
            source = Source(path, version(path.stat()))
            cursor = dict(line=1, column=1)
            for _ in range(3):
                page = source._search_absent_page('needle', **cursor, cancel=None)
                self.assertIsNotNone(page)
                cursor = page['next']
            offset = source.byte_offset(**cursor)
            self.assertLess(offset, len(prefix))
            self.assertGreater(offset, len(prefix) - 512)
            self.assertEqual(cursor['line'], prefix[:offset].count(b'\n') + 1)
            self.assertEqual(cursor['column'], offset - prefix.rfind(b'\n', 0, offset))
            found = source.search_page('needle', **cursor)['items']
            self.assertEqual([(hit['line'], hit['column']) for hit in found], [(220001, 8)])

    def test_concurrent_searches_share_scan_and_retry_canceled_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'source.sv'
            path.write_text('wire needle;\n', encoding='utf8')
            source = Source(path, version(path.stat()))
            started, waiting, release, cancel = (threading.Event() for _ in range(4))
            original_scan, original_result = source._search_page, Future.result
            calls = []
            def scan(*args):
                calls.append(1)
                if len(calls) == 1:
                    started.set()
                    self.assertTrue(release.wait(5))
                return original_scan(*args)
            def wait_result(future, *args, **kwargs):
                if future is source._search_builds.get(('needle', 1, 1)):
                    waiting.set()
                return original_result(future, *args, **kwargs)
            with patch.object(source, '_search_page', side_effect=scan), \
                    patch.object(Future, 'result', wait_result), ThreadPoolExecutor(2) as pool:
                owner = pool.submit(source.search_page, 'needle', cancel=cancel)
                self.assertTrue(started.wait(5))
                follower = pool.submit(source.search_page, 'needle')
                try:
                    self.assertTrue(waiting.wait(5))
                finally:
                    cancel.set()
                    release.set()
                with self.assertRaises(IndexCancelled):
                    owner.result(5)
                self.assertEqual(follower.result(5)['items'][0]['column'], 6)
            self.assertEqual(len(calls), 2)
            self.assertFalse(source._search_builds)

    def test_concurrent_searches_share_successful_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'source.sv'
            path.write_text('wire needle;\n', encoding='utf8')
            source = Source(path, version(path.stat()))
            started, waiting, release = (threading.Event() for _ in range(3))
            original_scan, original_result = source._search_page, Future.result
            def scan(*args):
                started.set()
                self.assertTrue(release.wait(5))
                return original_scan(*args)
            def wait_result(future, *args, **kwargs):
                if future is source._search_builds.get(('needle', 1, 1)):
                    waiting.set()
                return original_result(future, *args, **kwargs)
            with patch.object(source, '_search_page', side_effect=scan) as mocked, \
                    patch.object(Future, 'result', wait_result), ThreadPoolExecutor(2) as pool:
                owner = pool.submit(source.search_page, 'needle')
                self.assertTrue(started.wait(5))
                follower = pool.submit(source.search_page, 'needle')
                try:
                    self.assertTrue(waiting.wait(5))
                finally:
                    release.set()
                self.assertEqual(owner.result(5), follower.result(5))
                self.assertEqual(mocked.call_count, 1)

    def test_distant_hit_retains_preview_across_utf8_chunk_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            # The match begins in the retained tail of a 64 KiB read.
            prefix = "x" * (2 * 65536 - 3) + "😀" * 70
            path.write_bytes((prefix + "検索検索\r\n").encode("utf8"))
            fast = Source(path, version(path.stat()))
            slow = Source(path, version(path.stat()))
            slow._search_absent_page = lambda *args: None
            def collect(source):
                cursor, items = dict(line=1, column=1), []
                while cursor:
                    page = source.search_page("検索", **cursor)
                    items.extend(page["items"])
                    cursor = page["next"]
                return items
            self.assertEqual(collect(fast), collect(slow))

    def test_utf8_absent_window_resumes_at_character_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_bytes(("信" * 1400000 + "前後検索\r\n次の検索\r\n").encode("utf8"))
            source = Source(path, version(path.stat()))
            first = source.search_page("検索")
            self.assertEqual(first["items"], [])
            self.assertIsNotNone(first["next"])
            cursor, items = first["next"], []
            while cursor:
                page = source.search_page("検索", **cursor)
                items.extend(page["items"])
                cursor = page["next"]
            self.assertEqual([(x["line"], x["column"]) for x in items],
                             [(1, 1400003), (2, 3)])

    def test_utf8_absent_window_matches_slow_search_coordinates(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_bytes(("日本語の行\r\n" * 60000 + "終端の信号\r\n").encode("utf8"))
            fast = Source(path, version(path.stat()))
            slow = Source(path, version(path.stat()))
            slow._search_absent_page = lambda *args: None
            def collect(source):
                cursor, hits = dict(line=1, column=1), []
                while cursor:
                    page = source.search_page("信号", **cursor)
                    hits.extend((item["line"], item["column"]) for item in page["items"])
                    cursor = page["next"]
                return hits
            self.assertEqual(collect(fast), collect(slow))

    def test_ascii_skip_matches_text_reader_at_crlf_and_window_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_bytes((b"header\r\n" + b"wire a;\r\n" * 130000 + b"needle\r\n"))
            source = Source(path, version(path.stat()))
            fast = source.search_page("needle")
            with patch.object(source, "_search_absent_page", return_value=None):
                slow = source.search_page("needle", line=2)
            found = []
            for page in (fast,):
                found.extend(page["items"])
                cursor = page["next"]
            while cursor:
                page = source.search_page("needle", **cursor)
                found.extend(page["items"])
                cursor = page["next"]
            self.assertEqual([(x["line"], x["column"]) for x in found],
                             [(x["line"], x["column"]) for x in slow["items"]])

    def test_skip_keeps_match_crossing_byte_window_and_mixed_utf8(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_bytes(b"x" * (1024 * 1024 - 2) + "needle日本\r\n".encode())
            source = Source(path, version(path.stat()))
            page = source.search_page("needle")
            if not page["items"]:
                page = source.search_page("needle", **page["next"])
            self.assertEqual(page["items"][0]["column"], 1024 * 1024 - 1)

    def test_long_line_after_crlf_resumes_without_rescanning(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_bytes(("header\r\n" + "日本xy" * 30000 + "\r\n").encode("utf8"))
            source = Source(path, version(path.stat()))
            first = source.search_page("xy")
            cursor = first["next"]
            key = cursor["line"], cursor["column"]
            expected = len(("header\r\n" + ("日本xy" * 30000)[:key[1] - 1]).encode("utf8"))
            self.assertEqual(source._column_offsets[key], expected)
            with patch.object(source, "_seek_line", side_effect=AssertionError("rescanned")):
                second = source.search_page("xy", **cursor)
            self.assertEqual(second["items"][0]["column"], key[1] + 3)

    def test_cancelled_search_never_returns_cached_or_stores_partial_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_text("x" * 500_000 + "end", encoding="utf8")
            source = Source(path, version(path.stat()))
            source.search_page("end")
            cancel = threading.Event()
            cancel.set()
            with self.assertRaises(IndexCancelled):
                source.search_page("end", cancel=cancel)
            class CancelDuringScan:
                checks = 0
                def is_set(self):
                    self.checks += 1
                    return self.checks >= 4
            with self.assertRaises(IndexCancelled):
                source.search_page("absent", cancel=CancelDuringScan())
            self.assertFalse(any(key[0] == "absent" for key in source._search_pages))

    def test_cached_pages_are_bounded_isolated_and_version_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_text("a" * 150, encoding="utf8")
            source = Source(path, version(path.stat()))
            first = source.search_page("aa")
            first["items"][0]["column"] = -1
            first["next"]["column"] = -1
            with patch.object(source, "_search_page", side_effect=AssertionError("rescanned")):
                cached = source.search_page("aa")
            self.assertEqual(cached["items"][0]["column"], 1)
            self.assertGreater(cached["next"]["column"], 1)
            for i in range(40):
                source.search_page("missing-" + str(i))
            self.assertLessEqual(len(source._search_pages), 32)
            path.write_text("changed", encoding="utf8")
            with self.assertRaises(Changed):
                source.search_page("missing-39")

    def test_cached_long_line_restores_resume_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_text("信" * 1_048_580 + "終点", encoding="utf8")
            source = Source(path, version(path.stat()))
            first = source.search_page("終点")
            source._column_offsets.clear()
            cached = source.search_page("終点")
            self.assertEqual(first, cached)
            cursor = cached["next"]
            self.assertIn((cursor["line"], cursor["column"]), source._column_offsets)
            self.assertEqual(source.search_page("終点", **cursor)["items"][0]["column"], 1_048_581)

    def test_unicode_overlap_and_chunk_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_bytes(("x" * 65535 + "信号信号\r\n" + "aaaa\n").encode())
            source = Source(path, version(path.stat()))
            page = source.search_page("信号")
            self.assertEqual([(x["line"], x["column"]) for x in page["items"]], [(1, 65536), (1, 65538)])
            page = source.search_page("aa")
            items = page["items"][:]
            while page["next"]:
                page = source.search_page("aa", **page["next"])
                items.extend(page["items"])
            self.assertEqual([(x["line"], x["column"]) for x in items], [(2, 1), (2, 2), (2, 3)])

    def test_resume_without_losing_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_text("a" * 130, encoding="utf8")
            source = Source(path, version(path.stat()))
            cursor, found = dict(line=1, column=1), []
            while cursor:
                page = source.search_page("aa", **cursor)
                found.extend(x["column"] for x in page["items"])
                cursor = page["next"]
            self.assertEqual(found, list(range(1, 130)))

    def test_large_line_resumes_from_byte_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.sv"
            path.write_text("信" * 1_048_580 + "終点", encoding="utf8")
            source = Source(path, version(path.stat()))
            first = source.search_page("終点")
            self.assertFalse(first["items"])
            self.assertIsNotNone(first["next"])
            second = source.search_page("終点", **first["next"])
            self.assertEqual(second["items"][0]["column"], 1_048_581)
            self.assertIsNone(second["next"])
