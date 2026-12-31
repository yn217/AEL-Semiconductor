"""EXT-146 fixed SV source, incremental/full comparison and stale fences."""
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
from threading import Event
import tempfile
import unittest
from unittest.mock import patch

from sael.analysis.incremental_rtl_session import IncrementalRtlSession
from sael.source.source_index import open_source
import incremental_rtl as engine

A = b'module a(input logic x, output logic y);\n assign y = x;\nendmodule\n'
B = b'module b(input logic p, output logic q);\n assign q = p;\nendmodule\n'
C = b'module c(input logic r, output logic s);\n assign s = ~r;\nendmodule\n'
CONTEXT = dict(projectId='P', profileId='default', sourceRef='rtl.sv', compileManifestDigest='compile-v1')


@unittest.skipUnless(find_spec('pyslang'), 'pyslang required')
class IncrementalSessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'rtl.sv'
        self.session = IncrementalRtlSession()

    def source(self, data):
        self.path.write_bytes(data)
        return open_source(self.path)

    def test_single_module_reparsed_and_old_generation_rejected(self):
        src = self.source(A + B + C)
        old = self.session.begin(src, 'S1', CONTEXT)
        self.assertEqual(self.session.run(old, src)['status'], 'ready')
        src = self.source(A + B.replace(b'assign q = p;', b'assign q = ~p;\n wire extra;') + C)
        new = self.session.begin(src, 'S2', CONTEXT)
        self.assertIsNone(self.session.current())
        self.assertEqual(self.session.run(old, src)['status'], 'stale')
        result = self.session.run(new, src)
        self.assertEqual(result['fullComparison'], 'equal')
        self.assertEqual((result['analysis']['stats']['recomputed'], result['analysis']['stats']['reused']), (1, 2))
        self.assertEqual(result['previousSnapshot'], 'S1')
        self.assertIn('evidence', result['invalidatedStages'])
        result['analysis']['units'].clear()
        self.assertTrue(self.session.current()['analysis']['units'])

    def test_context_change_and_file_change_invalidate(self):
        src = self.source(A + B)
        ticket = self.session.begin(src, 'S1', CONTEXT)
        self.session.run(ticket, src)
        changed = self.session.begin(src, 'S2', dict(CONTEXT, compileManifestDigest='v2'))
        self.assertEqual(self.session.run(changed, src)['analysis']['stats']['reused'], 0)
        src = self.source(A + C)
        self.assertEqual(self.session.run(changed, src)['status'], 'stale')
        with self.assertRaises(ValueError):
            self.session.begin(src, 'S3', dict(CONTEXT, profileId='other'))

    def test_session_byte_budget_prevents_reuse_of_oversized_entries(self):
        with self.assertRaises(ValueError):
            IncrementalRtlSession(max_bytes=0)
        session = IncrementalRtlSession(max_units=10, max_bytes=1)
        src = self.source(A + B)
        session.run(session.begin(src, 'S1', CONTEXT), src)
        result = session.run(session.begin(src, 'S2', CONTEXT), src)
        self.assertEqual(result['fullComparison'], 'equal')
        self.assertEqual(result['analysis']['stats']['reused'], 0)

    def test_mismatch_disables_cache_and_cancellation_does_not_publish(self):
        src = self.source(A + B)
        ticket = self.session.begin(src, 'S1', CONTEXT)
        original = engine.analyze
        def broken(source, cache=None, cancel=None):
            result = original(source, cache, cancel=cancel)
            if cache is not None:
                result = deepcopy(result)
                result['units'][0]['digest'] = 'bad'
            return result
        with patch.object(engine, 'analyze', side_effect=broken):
            result = self.session.run(ticket, src)
        self.assertEqual((result['status'], result['fullComparison']), ('fallback_full', 'mismatch'))
        ticket = self.session.begin(src, 'S2', CONTEXT)
        result = self.session.run(ticket, src)
        self.assertEqual((result['status'], result['fullComparison']), ('fallback_full', 'not_run_disabled'))
        canceled = Event()
        canceled.set()
        ticket = self.session.begin(src, 'S3', CONTEXT)
        self.assertEqual(self.session.run(ticket, src, cancel=canceled)['status'], 'canceled')
        self.assertIsNone(self.session.current())

    def test_unsupported_preprocessor_never_publishes(self):
        src = self.source(b'`define WIDTH 4\n' + A)
        ticket = self.session.begin(src, 'S1', CONTEXT)
        result = self.session.run(ticket, src)
        self.assertEqual(result['status'], 'unsupported')
        self.assertFalse(result['published'])
        self.assertIsNone(self.session.current())
