import random
import os
import sys
import tempfile
import threading
import unittest
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import LIMIT, LINE_BLOCK_CACHE_COUNT, Source, version
import source_index


class SourceLineBlockTests(unittest.TestCase):
    def test_concurrent_block_builds_share_work_and_retry_after_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'shared.sv'
            path.write_bytes(b'wire x;\n' * 600)
            source = Source(path, version(path.stat()))
            entered, release = threading.Event(), threading.Event()
            original = Source._build_line_block
            calls = []

            def gated(instance, stream, block):
                calls.append(block)
                entered.set()
                if not release.wait(5):
                    raise TimeoutError('block build gate')
                return original(instance, stream, block)

            def read_block():
                with path.open('rb') as stream:
                    return source._cached_line_block(stream, 0, build=True)

            with patch.object(Source, '_build_line_block', gated), ThreadPoolExecutor(8) as pool:
                futures = [pool.submit(read_block) for _ in range(8)]
                try:
                    self.assertTrue(entered.wait(5))
                finally:
                    release.set()
                results = [future.result(timeout=5) for future in futures]
            self.assertEqual(calls, [0])
            self.assertTrue(all(result is results[0] for result in results))

            with patch.object(Source, '_build_line_block', side_effect=OSError('read failed')):
                with path.open('rb') as stream, self.assertRaises(OSError):
                    source._cached_line_block(stream, 1, build=True)
            with path.open('rb') as stream:
                self.assertIsNotNone(source._cached_line_block(stream, 1, build=True))

    def test_offset_only_blocks_count_against_cache_budget(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'wide-block.sv'
            path.write_bytes((b'x' * 300 + b'\n') * 600)
            source = Source(path, version(path.stat()))
            with patch.object(source_index, '_line_blocks', OrderedDict()), \
                 patch.object(source_index, '_line_block_bytes', 0), \
                 patch.object(source_index, 'LINE_BLOCK_CACHE_BYTES', 1000):
                with path.open('rb') as stream:
                    positions = source._cached_line_block(stream, 0, build=True)
                self.assertEqual(len(positions), 257)
                self.assertEqual(source_index._line_block_bytes, 0)
                self.assertEqual(len(source_index._line_blocks), 0)

    def test_optional_caches_are_allocated_once_on_demand(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'small.sv'
            path.write_bytes(b'wire x;\n')
            source = Source(path, version(path.stat()))
            names = tuple(source._lazy_cache_factories)
            self.assertTrue(all(name not in vars(source) for name in names))
            with ThreadPoolExecutor(max_workers=8) as pool:
                caches = list(pool.map(lambda _: source._search_pages, range(64)))
            self.assertTrue(all(cache is caches[0] for cache in caches))
            self.assertTrue(all(name not in vars(source) for name in names if name != '_search_pages'))

    def test_lexer_checkpoints_are_lazy_and_shared(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'generated.sv'
            path.write_bytes(b'/* comment\n' + b' text\n' * 600 + b'*/\n')
            source = Source(path, version(path.stat()))
            for name in ('_sv_states', '_fence_states', '_markdown_block_states'):
                self.assertNotIn(name, vars(source))
            def read_context(_):
                state = source.sv_context(500)
                return state, id(source._sv_states)
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(read_context, range(32)))
            self.assertTrue(all(state['block'] for state, _ in results))
            self.assertEqual(len({identity for _, identity in results}), 1)
            self.assertNotIn('_fence_states', vars(source))
            self.assertNotIn('_markdown_block_states', vars(source))

    def test_random_jumps_and_version_checks(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'sample.sv'
            rows = [f'信号😀 {i}' for i in range(2000)]
            path.write_bytes(('\r\n'.join(rows) + '\r\n').encode())
            source = Source(path, version(path.stat()))
            order = random.Random(17).sample(range(len(rows)), 200)
            for i in order:
                self.assertEqual(source.read(i + 1, 1), [rows[i]])
            for first in (17, 250, 256, 511, 1800, 1999):
                self.assertEqual(source.read(first, 5), rows[first - 1:first + 4] +
                                 ([''] if first + 4 > len(rows) else []))
            for first in (1, 100, 255, 256, 257, 500, 1800, 1999):
                expected = (rows + [''])[first - 1:first - 1 + 192]
                self.assertEqual(source.read(first, 192), expected)
                self.assertEqual(source.read(first, 192), expected)
            self.assertTrue(any(key[0] == path for key in source_index._line_blocks))
            self.assertLessEqual(len(source_index._line_blocks), LINE_BLOCK_CACHE_COUNT)
            path.write_bytes(b'changed\n')
            from source_index import Changed
            with self.assertRaises(Changed):
                source.read(100, 1)

    def test_large_block_uses_sparse_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'wide.sv'
            path.write_bytes(b'x' * (LIMIT + 10) + b'\n' + b'row\n' * 300)
            source = Source(path, version(path.stat()))
            self.assertEqual(source.read(100, 1), ['row'])
            self.assertNotIn((path, source.stamp, source.hash, 0), source_index._line_blocks)

    def test_verified_rebuild_does_not_reuse_same_stamp_content(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'same.sv'
            path.write_bytes(b'old\n' * 300)
            original = Source(path, version(path.stat()))
            self.assertEqual(original.read(50, 1), ['old'])
            self.assertEqual(original.read(50, 1), ['old'])
            stat = path.stat()
            path.write_bytes(b'new\n' * 300)
            os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
            self.assertEqual(version(path.stat()), original.stamp)
            rebuilt = source_index._verified_source(path, original.stamp, original, threading.Event())
            self.assertNotEqual(rebuilt.hash, original.hash)
            self.assertEqual(rebuilt.read(50, 1), ['new'])


if __name__ == '__main__':
    unittest.main()
