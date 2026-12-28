import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import source_index as index


class CountingStream:
    def __init__(self, stream, reads):
        self.stream, self.reads = stream, reads

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return self.stream.__exit__(*args)

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def read(self, size=-1):
        self.reads.append(size)
        return self.stream.read(size)


class MarkdownLookaheadTests(unittest.TestCase):
    def test_sparse_prose_uses_fewer_reads_and_preserves_context(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'large.md'
            prose = b'ordinary prose\n' * (index.STRIDE * 24)
            path.write_bytes(prose + b'```sv\ninside\n```\n<!-- comment\nend -->\n')
            original_open = Path.open

            def run(lookahead):
                source = index.Source(path, index.version(path.stat()))
                reads = []

                def counted_open(file, *args, **kwargs):
                    return CountingStream(original_open(file, *args, **kwargs), reads)

                with patch.object(index, 'MARKDOWN_CONTEXT_LOOKAHEAD_BLOCKS', lookahead), \
                     patch.object(Path, 'open', counted_open):
                    states = [source.markdown_blocks(line, include_math=True)
                              for line in (index.STRIDE * 24 + 2, index.STRIDE * 24 + 4,
                                           index.STRIDE * 24 + 5, index.STRIDE * 24 + 6)]
                return states, reads

            baseline, baseline_reads = run(1)
            optimized, optimized_reads = run(8)
            self.assertEqual(optimized, baseline)
            self.assertIsNotNone(optimized[0]['fence'])
            self.assertTrue(optimized[2]['comment'])
            self.assertLess(len(optimized_reads), len(baseline_reads))

    def test_markers_in_lookahead_are_not_skipped(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'markers.md'
            lines = ['prose'] * (index.STRIDE * 12)
            lines[index.STRIDE * 3 + 7:index.STRIDE * 3 + 10] = ['```', 'code', '```']
            lines[index.STRIDE * 6 + 3:index.STRIDE * 6 + 6] = ['<!--', 'comment', '-->']
            lines[index.STRIDE * 9 + 1:index.STRIDE * 9 + 4] = ['$$', 'math', '$$']
            path.write_text('\n'.join(lines), encoding='utf8')
            sources = [index.Source(path, index.version(path.stat())) for _ in range(2)]
            results = []
            for source, lookahead in zip(sources, (1, 8)):
                with patch.object(index, 'MARKDOWN_CONTEXT_LOOKAHEAD_BLOCKS', lookahead):
                    results.append([source.markdown_blocks(n, include_math=True) for n in
                                    (len(lines), index.STRIDE * 3 + 9, index.STRIDE * 6 + 5)])
            self.assertEqual(*results)
