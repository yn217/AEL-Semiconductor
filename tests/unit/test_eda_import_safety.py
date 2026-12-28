"""Import safety and execution boundary regressions for docs/93."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
import eda_adapter as adapter
from unit.test_eda_adapter import make, IMPORT_CAP, CTX


class ImportSafetyTests(unittest.TestCase):
    def test_empty_and_partial_reports_are_not_complete(self):
        for rows, state in (('', 'failed'), ('delay,1,unknown,top.u,REQ-1\n', 'partial')):
            manifest, files = make(rows)
            store = {}
            result = adapter.import_report(manifest, files, IMPORT_CAP, CTX, store)
            self.assertEqual(result['state'], state)
            self.assertFalse(result['complete'])
            if state == 'failed':
                self.assertFalse(store)
            else:
                self.assertEqual(result['rawArtifacts'][0]['artifactRef'], 'A1')
                self.assertEqual(adapter.judgment(result, CTX), 'unknown')

    def test_compile_scope_mismatch_and_tool_failure_preserve_store(self):
        manifest, files = make('delay,1,ns,top.u,REQ-1\n')
        store = {}
        mismatch = adapter.import_report(manifest, files, IMPORT_CAP, dict(CTX, compileDigest='other'), store)
        self.assertEqual(mismatch['diagnostics'][0]['code'], 'compile-digest')
        error = adapter.import_report(manifest, files, IMPORT_CAP, CTX, store,
                                      tool_error='license=private-token')
        self.assertNotIn('private-token', str(error))
        self.assertFalse(store)

    def test_runner_rejects_unrecognized_fields_and_truthy_approval(self):
        with self.assertRaises(PermissionError):
            adapter.authorize_execution(dict(runnerId='r', options=dict(shell='anything')), {'r'})
        with self.assertRaises(PermissionError):
            adapter.run_external(['tool'], approved='false')


if __name__ == '__main__':
    unittest.main()
