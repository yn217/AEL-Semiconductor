"""Boundary checks for read-only EDA imports and replay validation."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import eda_adapter as adapter
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_eda_adapter import make, IMPORT_CAP, CTX


class ImportBoundaries(unittest.TestCase):
    def test_replay_does_not_accept_truncated_artifact(self):
        manifest, files = make('delay,1,ns,top.u,REQ-1\n')
        store = {}
        self.assertTrue(adapter.import_report(manifest, files, IMPORT_CAP, CTX, store)['complete'])
        broken = {'r.csv': files['r.csv'][:-3]}
        result = adapter.import_report(manifest, broken, IMPORT_CAP, CTX, store)
        self.assertFalse(result['complete'])
        self.assertEqual(result['diagnostics'][0]['code'], 'truncated')
        self.assertEqual(len(store), 1)

    def test_undeclared_metric_and_execution_fields(self):
        manifest, files = make('unmeasured,1,ns,top.u,REQ-1\n')
        result = adapter.import_report(manifest, files, IMPORT_CAP, CTX, {})
        self.assertEqual(result['state'], 'partial')
        self.assertEqual(result['outOfScope'][0]['reason'], 'metric')
        with self.assertRaises(PermissionError):
            adapter.authorize_execution(dict(id='approved', Shell='anything'), {'approved'})
