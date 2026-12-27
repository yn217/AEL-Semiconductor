import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from threading import Event, Lock
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_index import open_source, IndexCancelled, Changed
import sv_adapter
from model_loader import Model


class UnitCacheTest(unittest.TestCase):
    def test_reuse_corruption_and_content_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'rtl.sv'
            path.write_bytes(b'module first; endmodule\nmodule second; endmodule\n')
            source = open_source(path)
            with patch('source_index.cache_dir', return_value=root):
                expected = sv_adapter.cached_module_units(root, source)
                with patch('sv_adapter.module_units', side_effect=AssertionError('unexpected scan')):
                    self.assertEqual(sv_adapter.cached_module_units(root, source), expected)
                with closing(sqlite3.connect(root / 'sv-module-units-v1.sqlite')) as db, db:
                    db.execute("UPDATE units SET data=?", (b'corrupt',))
                with patch('sv_adapter.module_units', wraps=sv_adapter.module_units) as scan:
                    self.assertEqual(sv_adapter.cached_module_units(root, source), expected)
                    scan.assert_called_once()
                path.write_bytes(b'module changed; endmodule\n')
                with self.assertRaises(Changed):
                    sv_adapter.cached_module_units(root, source)
                updated = sv_adapter.cached_module_units(root, open_source(path))
                self.assertEqual(set(updated), {'changed'})

    def test_cancellation_never_returns_cached_units(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'rtl.sv'
            path.write_bytes(b'module m; endmodule\n')
            source = open_source(path)
            with patch('source_index.cache_dir', return_value=root):
                sv_adapter.cached_module_units(root, source)
                canceled = Event()
                canceled.set()
                with self.assertRaises(IndexCancelled):
                    sv_adapter.cached_module_units(root, source, canceled)

    def test_model_restart_reuses_large_source_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'rtl.sv'
            path.write_bytes(b'module m;\n' + b'assign x = y;\n' * 40000 + b'endmodule\n')
            source = open_source(path)
            def model():
                result = Model.__new__(Model)
                result.root, result.sources = root, {'RTL': source}
                result.sv_unit_ranges, result._sv_unit_builds = {}, {}
                result._sv_unit_lock = Lock()
                return result
            with patch('source_index.cache_dir', return_value=root):
                first = model().sv_units('RTL')
                with patch('sv_adapter.module_units', side_effect=AssertionError('unexpected scan')):
                    self.assertEqual(model().sv_units('RTL'), first)


if __name__ == '__main__':
    unittest.main()
