import random
import re
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import source_index


class FenceBlockTests(unittest.TestCase):
    def test_warm_block_context_does_not_wait_for_cold_scan_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'spec.md'
            path.write_bytes(b'```sv\n' + b'body\n' * 700 + b'```\n')
            source = source_index.open_source(path)
            with ThreadPoolExecutor(2) as pool:
                source._fence_scan_lock.acquire()
                try:
                    cold = pool.submit(source.markdown_blocks, 600)
                    warm = pool.submit(source.markdown_blocks, 2)
                    self.assertEqual(warm.result(timeout=3), dict(fence=['`', 3], comment=False))
                    self.assertFalse(cold.done())
                finally:
                    source._fence_scan_lock.release()
                self.assertEqual(cold.result(timeout=3), dict(fence=['`', 3], comment=False))

    def test_math_context_across_checkpoints_and_literal_markers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'math.md'
            path.write_text('```\n$$\n```\n<!--\n$$\n-->\n$$\n' + 'x\n' * 300 +
                            '```\n<!--\n$$\nend\n', encoding='utf8')
            source = source_index.open_source(path)
            self.assertFalse(source.markdown_blocks(7, include_math=True)['math'])
            self.assertTrue(source.markdown_blocks(300, include_math=True)['math'])
            self.assertTrue(source.markdown_blocks(310, include_math=True)['math'])
            self.assertFalse(source.markdown_blocks(311, include_math=True)['math'])
            self.assertEqual(source.markdown_blocks(311), dict(fence=None, comment=False))

    def test_comment_context_ignores_fences_and_handles_long_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'comments.md'
            path.write_bytes(b'<!-- start\n' + b'ordinary\n' * 300 +
                             b'```\n' + b'x' * 70000 + b'-->\n' +
                             b'```sv\n<!-- literal\n```\nend\n')
            source = source_index.open_source(path)
            self.assertEqual(source.markdown_blocks(301), dict(fence=None, comment=True))
            self.assertEqual(source.markdown_blocks(304), dict(fence=None, comment=False))
            self.assertEqual(source.markdown_blocks(305), dict(fence=['`', 3], comment=False))
            self.assertEqual(source.markdown_blocks(307), dict(fence=None, comment=False))

    def test_concurrent_cold_fence_reads_reuse_checkpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'spec.md'
            path.write_bytes(b'```sv\n' + b'body\n' * 700 + b'```\n')
            source = source_index.open_source(path)
            entered, release, started = Event(), Event(), Event()
            positions = []
            seek = source._seek_line

            def gated_seek(stream, line):
                positions.append(line)
                if len(positions) == 1:
                    entered.set()
                    if not release.wait(5):
                        raise TimeoutError('seek gate')
                return seek(stream, line)

            def second():
                started.set()
                return source.markdown_fence(600)

            with patch.object(source, '_seek_line', side_effect=gated_seek), ThreadPoolExecutor(2) as pool:
                a = pool.submit(source.markdown_fence, 600)
                self.assertTrue(entered.wait(5))
                b = pool.submit(second)
                self.assertTrue(started.wait(5))
                release.set()
                self.assertEqual(a.result(), ['`', 3])
                self.assertEqual(b.result(), ['`', 3])
            self.assertEqual(positions, [1, 513])

    def test_checkpoint_lookup_handles_out_of_order_writes_without_scanning(self):
        class NoIteration(source_index.LexStateCache):
            def __iter__(self):
                raise AssertionError('checkpoint lookup must not scan the cache')

        cache = NoIteration(None)
        for line in (769, 257, 1025, 513):
            cache[line] = line
        cache[257] = 'updated'
        self.assertEqual(cache.checkpoint(1), (1, None))
        self.assertEqual(cache.checkpoint(512), (257, 'updated'))
        self.assertEqual(cache.checkpoint(1026), (1025, 1025))
        self.assertEqual(cache.positions, [1, 257, 513, 769, 1025])

    def test_random_windows_match_independent_line_scan(self):
        rng = random.Random(41)
        choices = [b'plain text', b'```sv', b'````', b'~~~', b'  ```', b'    ```',
                   b'~~~ note', b'```` trailing', '日本語'.encode()]
        lines = [rng.choice(choices) for _ in range(2200)]
        expected, state = [None], None
        for line in lines:
            match = re.match(rb'^ {0,3}(`{3,}|~{3,})([^\r\n]*)', line)
            if match:
                marker, tail = match.groups()
                if state is None:
                    state = [chr(marker[0]), len(marker)]
                elif chr(marker[0]) == state[0] and len(marker) >= state[1] and not tail.strip():
                    state = None
            expected.append(state)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'spec.md'
            path.write_bytes(b'\r\n'.join(lines) + b'\r\n')
            source = source_index.open_source(path)
            matcher = Mock(wraps=source_index.fence_markers)
            with patch.object(source_index, 'fence_markers', matcher):
                for first in [2200, 257, 513, *rng.sample(range(1, 2201), 80)]:
                    self.assertEqual(source.markdown_fence(first), expected[first - 1], first)
            self.assertGreater(matcher.call_count, 0)

    def test_long_block_falls_back_without_losing_position(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'spec.md'
            path.write_bytes(b'x' * (source_index.LIMIT + 1) + b'\n```sv\n' + b'body\n' * 300)
            source = source_index.open_source(path)
            self.assertEqual(source.markdown_fence(300), ['`', 3])

    def test_block_matches_line_prefix_limit_and_cr(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'spec.md'
            path.write_bytes(b'```sv\n' + b'x\n' * 254 + b'```\rignored\n' + b'x\n' * 256)
            with self.assertRaises(source_index.UnsupportedNewline):
                source_index.open_source(path)
            markers = list(source_index.fence_markers(b'```sv\n```\rignored\n'))
            state = None
            for marker, tail in markers:
                state = source_index.advance_fence(state, marker, tail)
            self.assertIsNone(state)

    def test_long_fence_tail_is_checked_in_block_and_line_scans(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'spec.md'
            path.write_bytes(b'```sv\n```' + b' ' * 70000 + b'trailing\n' +
                             b'body\n' * 300 + b'```' + b' ' * 70000 + b'\nend\n')
            source = source_index.open_source(path)
            for line in (3, 257, 303):
                self.assertEqual(source.markdown_fence(line), ['`', 3])
                self.assertEqual(source.markdown_blocks(line)['fence'], ['`', 3])
            self.assertIsNone(source.markdown_fence(304))
            self.assertIsNone(source.markdown_blocks(304)['fence'])


if __name__ == '__main__':
    unittest.main()
