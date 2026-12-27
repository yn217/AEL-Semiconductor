"""Read-only CSR candidate CLI with real source-anchor resolution."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import sael


class CsrInterruptCliTest(unittest.TestCase):
    def test_candidate_trace_resolves_source_and_distinguishes_bad_access(self):
        with TemporaryDirectory() as tmp:
            project = Path(tmp) / 'fifo'
            shutil.copytree(ROOT / 'examples/sync_fifo', project)
            model = model_loader.load(project)
            refs = ['ANC-SPEC-003-A', 'ANC-SPEC-003-B']
            fields = [dict(name='EN', lsb=0, msb=0, access='RW', reset=0, anchorRef=refs[0]),
                      dict(name='PEND', lsb=1, msb=1, access='W1C', reset=0, anchorRef=refs[1])]
            candidate = dict(snapshotId=model.snapshot_id, profileId=model.profile, width=8, fields=fields,
                             enable=dict(field='EN', expectedAccess='RW', anchorRef=refs[0]),
                             pending=dict(field='PEND', expectedAccess='W1C', anchorRef=refs[1]),
                             steps=[dict(hwEvent=True), dict(write=dict(data=1)), dict(write=dict(data=3))])
            path = project / 'candidate.json'
            def run():
                path.write_text(json.dumps(candidate), encoding='utf8')
                return sael.execute(sael.parse(['--project', str(project), 'csr-interrupt-trace', 'candidate.json']))
            result, code = run()
            self.assertEqual(code, 0)
            self.assertEqual([row['irq'] for row in result['rows']], [0, 1, 0])
            self.assertEqual(result['sources'][refs[0]]['span'], model.anchor_spans[refs[0]])
            self.assertFalse(result['verified'])
            fields[0]['access'] = 'RO'
            bad, _ = run()
            self.assertTrue(any(f['code'] == 'ACCESS_MISMATCH' for f in bad['findings']))
            candidate['pending'] = dict(field='NOPE', expectedAccess='W1C', anchorRef=refs[1])
            missing, _ = run()
            self.assertIsNone(missing['rows'])
            role = next(f for f in missing['findings'] if f['code'] == 'ROLE_FIELD_MISSING')
            self.assertEqual((role['anchorRef'], role['span']), (refs[1], model.anchor_spans[refs[1]]))
            candidate['snapshotId'] = 'old'
            with self.assertRaisesRegex(ValueError, 'snapshot or profile'):
                run()
            self.assertFalse((project / '.sael-workbench').exists())

    def test_rtl_span_resolves_from_setting_and_rejects_spec_anchor(self):
        with TemporaryDirectory() as tmp:
            project = Path(tmp) / 'fifo'
            shutil.copytree(ROOT / 'examples/sync_fifo', project)
            model = model_loader.load(project)
            spec_ref, rtl_ref = 'ANC-SPEC-003-A', 'ANC-RTL-OCC'
            fields = [dict(name='EN', lsb=0, msb=0, access='RW', reset=0, anchorRef=spec_ref, rtlAnchorRef=rtl_ref),
                      dict(name='PEND', lsb=1, msb=1, access='W1C', reset=0, anchorRef='ANC-SPEC-003-B')]
            candidate = dict(snapshotId=model.snapshot_id, profileId=model.profile, width=8, fields=fields,
                             enable=dict(field='EN', expectedAccess='RW', anchorRef=spec_ref),
                             pending=dict(field='PEND', expectedAccess='W1C', anchorRef='ANC-SPEC-003-B'),
                             steps=[dict(hwEvent=True), dict(write=dict(data=1))])
            path = project / 'candidate.json'
            path.write_text(json.dumps(candidate), encoding='utf8')
            result, code = sael.execute(sael.parse(['--project', str(project), 'csr-interrupt-trace', 'candidate.json']))
            self.assertEqual(code, 0)
            self.assertEqual(result['rows'][0]['enableRef']['rtlSpan'], model.anchor_spans[rtl_ref])
            self.assertEqual(result['sources'][rtl_ref]['span'], model.anchor_spans[rtl_ref])
            self.assertNotIn('rtlSpan', result['rows'][0]['pendingRef'])
            fields[0]['rtlAnchorRef'] = spec_ref
            path.write_text(json.dumps(candidate), encoding='utf8')
            with self.assertRaisesRegex(ValueError, 'Resolved rtl anchor required'):
                sael.execute(sael.parse(['--project', str(project), 'csr-interrupt-trace', 'candidate.json']))


if __name__ == '__main__':
    unittest.main()
