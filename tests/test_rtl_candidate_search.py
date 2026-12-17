from importlib.util import find_spec
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import source_index
import sv_adapter
from rtl_candidate_search import RtlCandidateIndex


@unittest.skipUnless(find_spec('pyslang'), 'Install project requirements')
class RtlCandidateSearchTest(unittest.TestCase):
    def test_fifo_selective_index(self):
        root = Path(__file__).resolve().parents[1]
        source = source_index.open_source(root / 'examples/sync_fifo/rtl/sync_fifo.sv')
        parsed = sv_adapter.parse_module(source, 'sync_fifo')
        index = RtlCandidateIndex(parsed, 'ART-RTL', 'S', 'default')
        def search(symbol, mode):
            return index.search([symbol], mode, snapshot_id='S', profile_id='default', scope='sync_fifo')
        write = search('rd_accept', 'write')
        self.assertEqual(write['total'], 1)
        self.assertEqual(write['candidates'][0]['kind'], 'ContinuousAssign')
        self.assertTrue(any(c['symbol'].endswith('.rd_ptr') for c in search('rd_accept', 'control')['candidates']))
        self.assertEqual(write['evidence'], 'syntax_only')

    def test_structural_roles_scope_and_limit(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'sample.sv'
            path.write_text('module fifo; assign ready = valid && enabled; '
                            'always_ff @(posedge clk) if (ready) q <= data; endmodule\n'
                            'module other; assign ready = valid; endmodule\n', encoding='utf8')
            parsed = sv_adapter.parse(source_index.open_source(path))
            index = RtlCandidateIndex(parsed, 'RTL', 'S', 'P')
            def search(symbol, mode, **kw):
                return index.search([symbol], mode, snapshot_id='S', profile_id='P', **kw)
            result = search('ready', 'write', limit=1)
            self.assertEqual(result['total'], 2)
            self.assertTrue(result['truncated'])
            self.assertEqual(search('valid', 'read', scope='fifo')['total'], 1)
            control = search('ready', 'control', scope='fifo')['candidates']
            self.assertEqual(control[0]['symbol'], 'fifo.q')
            self.assertEqual(control[0]['mode'], 'control')
            with self.assertRaises(ValueError):
                index.search(['ready'], 'write', snapshot_id='old', profile_id='P')
