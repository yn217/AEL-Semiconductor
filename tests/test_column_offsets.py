from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import ColumnOffsets, open_source


class ColumnOffsetTests(unittest.TestCase):
    def test_predecessors_survive_updates_and_lru_eviction(self):
        cache = ColumnOffsets()
        oracle = {}
        rng = random.Random(42)
        for _ in range(3000):
            key = rng.randrange(12), rng.randrange(1, 30)
            value = rng.randrange(100000)
            cache[key] = value
            cache.move_to_end(key)
            oracle.pop(key, None)
            oracle[key] = value
            if len(oracle) > 128:
                oldest = next(iter(oracle))
                self.assertEqual(cache.popitem(last=False), (oldest, oracle.pop(oldest)))
            line, column = rng.randrange(12), rng.randrange(1, 35)
            candidates = [(c, v) for (ln, c), v in oracle.items() if ln == line and c <= column]
            self.assertEqual(cache.predecessor(line, column), max(candidates, default=None))
            offset = rng.randrange(100000)
            candidates = [(v, ln, col) for (ln, col), v in oracle.items() if v <= offset]
            expected = max(candidates, default=None)
            self.assertEqual(cache.byte_predecessor(offset),
                             (expected[1], expected[2], expected[0]) if expected else None)
        cache.clear()
        self.assertIsNone(cache.predecessor(1, 30))
        self.assertFalse(cache.columns)
        self.assertFalse(cache.byte_positions)

    def test_inverse_coordinates_reuse_long_unicode_prefix(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'long.sv'
            text = '信号🙂' * 12000 + '\r\nend\r\n'
            path.write_bytes(text.encode('utf8'))
            source = open_source(path)
            offset = len(('信号🙂' * 9000).encode('utf8'))
            self.assertEqual(source.coordinate_at_byte(offset), (1, 27001))
            self.assertEqual(source._column_offsets.byte_predecessor(offset), (1, 27001, offset))
            later = offset + len('信号🙂'.encode('utf8'))
            reads = []
            original_open = Path.open

            class CountingStream:
                def __init__(self, stream):
                    self.stream = stream

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return self.stream.__exit__(*args)

                def __getattr__(self, name):
                    return getattr(self.stream, name)

                def read(self, size=-1):
                    reads.append(size)
                    return self.stream.read(size)

            def tracked_open(path, *args, **kwargs):
                return CountingStream(original_open(path, *args, **kwargs))

            with patch.object(Path, 'open', tracked_open):
                self.assertEqual(source.coordinate_at_byte(later), (1, 27004))
            self.assertEqual(reads, [later - offset])
            self.assertEqual(source.byte_offset(1, 27004), later)
            cr = len(('信号🙂' * 12000).encode('utf8'))
            self.assertEqual(source.coordinate_at_byte(cr + 1), (1, 36001))
            self.assertEqual(source.byte_offset(1, 36001), cr)
            self.assertEqual(source.coordinate_at_byte(cr + 2), (2, 1))
            with self.assertRaises(UnicodeDecodeError):
                source.coordinate_at_byte(offset + 1)


if __name__ == "__main__":
    unittest.main()
