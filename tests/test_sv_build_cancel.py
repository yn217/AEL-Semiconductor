"""Cancellation during SV syntax traversal must escape without publishing an index."""
from pathlib import Path
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import IndexCancelled, Source, version
from sv_adapter import Index
from model_loader import Model
from module_index_cache import ModuleIndexCache


class CountingCancel:
    def __init__(self, after):
        self.calls = 0
        self.after = after

    def is_set(self):
        self.calls += 1
        return self.calls >= self.after


class SvBuildCancellationTests(unittest.TestCase):
    def test_cancel_during_tree_visit(self):
        from pyslang import syntax
        raw = ('module m;\n' + ''.join(f'assign x{i} = y{i};\n' for i in range(1000))
               + 'endmodule\n').encode()
        tree = syntax.SyntaxTree.fromText(raw.decode())
        index = Index(NoneSource())
        token = CountingCancel(2)
        with self.assertRaises(IndexCancelled):
            index._build(tree, syntax, raw, cancel=token)
        self.assertEqual(index.nodes, [])
        self.assertGreaterEqual(token.calls, 2)

    def test_canceled_full_index_is_not_cached(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'many.sv'
            path.write_text('module m;\n' + ''.join(f'assign x{i} = y{i};\n' for i in range(1000))
                            + 'endmodule\n', encoding='utf8')
            model = Model.__new__(Model)
            model.sources = {'RTL': Source(path, version(path.stat()))}
            model.sv_indexes = {}
            with self.assertRaises(IndexCancelled):
                model.sv_index('RTL', CountingCancel(5))
            self.assertFalse(model.sv_indexes)
            self.assertEqual(model.sv_index('RTL').parseLevel, 'L1')

    def test_full_index_requests_share_one_build(self):
        model = Model.__new__(Model)
        model.sources = {'RTL': object()}
        model.sv_indexes = ModuleIndexCache(max_entries=2, max_nodes=4)
        entered, release = Event(), Event()
        result = SimpleNamespace(nodes=[1])

        def build(source, *, cancel=None):
            entered.set()
            release.wait(5)
            return result

        with patch('sv_adapter.parse', side_effect=build) as parse:
            with ThreadPoolExecutor(max_workers=3) as pool:
                owner = pool.submit(model.sv_index, 'RTL')
                self.assertTrue(entered.wait(2))
                waiters = [pool.submit(model.sv_index, 'RTL') for _ in range(2)]
                release.set()
                self.assertTrue(all(f.result(timeout=3) is result for f in [owner, *waiters]))
            self.assertEqual(parse.call_count, 1)


class NoneSource:
    hash = 'test'


if __name__ == '__main__':
    unittest.main()
