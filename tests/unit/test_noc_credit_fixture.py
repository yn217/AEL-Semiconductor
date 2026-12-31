import json
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / 'examples/noc_credit'


def check():
    result = subprocess.run([sys.executable, 'sael.py', '--project', 'examples/noc_credit',
                             '--format', 'json', 'check'], cwd=ROOT,
                            capture_output=True, text=True, encoding='utf8', timeout=60)
    return json.loads(result.stdout)


def span_text(data, span):
    lines = data.decode('utf8').replace('\r\n', '\n').split('\n')
    first, last = span['startLine'] - 1, span['endLine'] - 1
    if first == last:
        return lines[first][span['startColumn'] - 1:span['endColumn'] - 1]
    return '\n'.join([lines[first][span['startColumn'] - 1:]] + lines[first + 1:last]
                     + [lines[last][:span['endColumn'] - 1]])


class NocCreditFixtureTest(unittest.TestCase):
    def test_draft_records_resolve_without_claiming_approval(self):
        report = check()
        self.assertFalse(report['complete'])
        blocking = {(d['entityId'], d['message']) for d in report['diagnostics']
                    if d.get('severity') == 'error' or d['message'].startswith('Missing')}
        self.assertEqual(blocking, {('REQ-NOC-007', 'Missing implemented_by')})
        warnings = {(d['entityId'], d['message']) for d in report['diagnostics']}
        for number in range(1, 7):
            for relation in ('implemented_by', 'verified_by'):
                self.assertIn((f'REQ-NOC-{number:03d}', 'Only candidates for ' + relation), warnings)

    def test_every_pattern_is_traced_and_realized_in_the_bench(self):
        for number in range(1, 12):
            pattern = f'VP-NOC-{number:02d}'
            self.assertTrue((PROJECT / '.sael/patterns' / (pattern + '.json')).exists(), pattern)
            self.assertTrue((PROJECT / '.sael/traces' / f'TR-TEST-{number:02d}.json').exists(), pattern)

    def test_anchors_match_current_source_text(self):
        artifacts = {}
        for path in (PROJECT / '.sael/artifacts').glob('*.json'):
            record = json.loads(path.read_text(encoding='utf8'))
            artifacts[record['id']] = record
        for path in (PROJECT / '.sael/anchors').glob('*.json'):
            anchor = json.loads(path.read_text(encoding='utf8'))
            artifact = artifacts[anchor['artifact']]
            data = (PROJECT / artifact['path']).read_bytes()
            self.assertEqual(sha256(data).hexdigest(), anchor['snapshot']['contentHash'], anchor['id'])
            span = anchor['snapshot']['span']
            lines = data.decode('utf8').replace('\r\n', '\n').split('\n')
            first, last = span['startLine'] - 1, span['endLine'] - 1
            if first == last:
                text = lines[first][span['startColumn'] - 1:span['endColumn'] - 1]
            else:
                text = '\n'.join([lines[first][span['startColumn'] - 1:]] + lines[first + 1:last]
                                 + [lines[last][:span['endColumn'] - 1]])
            self.assertEqual(sha256(text.encode()).hexdigest(), anchor['locator']['textHash'], anchor['id'])

    def test_sva_artifact_is_traced_to_requirements_at_checked_assertions(self):
        import model_loader
        model = model_loader.load(PROJECT)
        data = (PROJECT / 'verif/noc_credit_sva.sv').read_bytes()
        expected = {'REQ-NOC-002': 'a_send_needs_ledger_credit:', 'REQ-NOC-004': 'a_owner_keep:',
                    'REQ-NOC-005': 'a_release:'}
        found = {}
        for trace in model.by_kind['Trace']:
            if trace['relation'] == 'verified_by' and trace['to']['id'] == 'ART-SVA-NOC':
                anchor_id = trace['anchors'][0]['anchorId']
                anchor = json.loads((PROJECT / '.sael/anchors' / (anchor_id + '.json')).read_text(encoding='utf8'))
                found[trace['from']['id']] = span_text(data, anchor['snapshot']['span'])
        self.assertEqual(set(found), set(expected))
        for req, label in expected.items():
            self.assertIn(label, found[req], req)


class NocCreditVersionedEvidence(unittest.TestCase):
    """FX-07 (credit update, VC separation) and FX-08 (packet lock, tail release) in an isolated copy."""
    CASES = {
        'FX-07': ('REQ-NOC-002', ('VP-NOC-02', 'VP-NOC-03', 'VP-NOC-04', 'VP-NOC-05', 'VP-NOC-11'),
                  'ART-RTL-CREDIT'),
        'FX-08': ('REQ-NOC-005', ('VP-NOC-08', 'VP-NOC-09'), 'ART-RTL-OWNER'),
    }

    def setUp(self):
        import shutil
        import tempfile
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        # Synthetic runs must not compete with the committed structural report.
        self.root = shutil.copytree(PROJECT, Path(temp.name) / 'noc_credit',
                                    ignore=shutil.ignore_patterns('evidence'))
        config = self.root / 'sael.project.yaml'
        data = json.loads(config.read_text('utf8'))
        data['profiles'].append(dict(data['profiles'][0], id='alt'))
        config.write_text(json.dumps(data), encoding='utf8')
        content = b'NOC credit fixture log only\n'
        (self.root / 'verif/result.log').write_bytes(content)
        log = dict(schemaVersion=1, kind='Artifact', id='ART-LOG', title='Fixture log', revision=1,
                   lifecycle='draft', owner='fixture', artifactKind='log', path='verif/result.log',
                   contentHash=sha256(content).hexdigest(), profiles=['default'])
        (self.root / '.sael/artifacts/ART-LOG.json').write_text(json.dumps(log), encoding='utf8')
        import evidence
        import model_loader
        self.loader = model_loader
        self.digests = evidence.input_digests(model_loader.load(self.root))

    def run_record(self, patterns, name, status='pass', **over):
        run = dict(kind='EvidenceRun', schemaVersion=1, id='EV-' + name, revision=1, runId='run-' + name,
                   title=name, owner='fixture', lifecycle='draft', profileId='default',
                   tool=dict(name='fixture', version='1.0'), seed=1,
                   startedAt='2026-01-01T00:00:00Z', endedAt='2026-01-01T00:01:00Z',
                   provenance='imported', artifacts=['ART-LOG'],
                   results=[dict(patternId=vp, checkpointId='CP-01', artifactId='ART-LOG',
                                 reason='fixture', status=status) for vp in patterns],
                   inputs=dict(self.digests, commandDigest='0' * 64))
        run.update(over)
        return run

    def place(self, run):
        folder = self.root / '.sael/evidence'
        folder.mkdir(exist_ok=True)
        (folder / (run['id'] + '.json')).write_text(json.dumps(run), encoding='utf8')

    def load(self):
        return self.loader.load(self.root)

    def test_chain_to_current_run_via_import_entry(self):
        for fx, (req, patterns, rtl) in self.CASES.items():
            with self.subTest(fx):
                self.assertEqual(self.load().execution.get(req, 'not_run'), 'not_run')
                manifest = self.root.parent / (fx + '.json')
                manifest.write_text(json.dumps(self.run_record(patterns, fx)), encoding='utf8')
                result = subprocess.run([sys.executable, 'sael.py', '--project', str(self.root), '--format', 'json',
                                         'evidence', 'import', str(manifest)], cwd=ROOT, capture_output=True,
                                        text=True, encoding='utf8', timeout=120)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                model = self.load()
                self.assertEqual(model.runs['EV-' + fx], 'current')
                self.assertEqual(model.execution[req], 'pass')
                relations = {(t['relation'], t['to']['id']) for t in model.by_kind['Trace'] if t['from']['id'] == req}
                self.assertIn(('implemented_by', rtl), relations)
                for vp in patterns:
                    self.assertIn(('verified_by', vp), relations)

    def test_old_other_profile_and_demo_runs_are_not_counted(self):
        for fx, (req, patterns, _) in self.CASES.items():
            with self.subTest(fx):
                self.place(self.run_record(patterns, 'OLD' + fx[-1],
                                           inputs=dict(self.digests, rtlDigest='f' * 64, commandDigest='0' * 64)))
                self.place(self.run_record(patterns, 'ALT' + fx[-1], profileId='alt'))
                self.place(self.run_record(patterns, 'DEMO' + fx[-1], provenance='synthetic'))
                model = self.load()
                self.assertEqual(model.runs['EV-OLD' + fx[-1]], 'stale')
                self.assertEqual(model.runs['EV-ALT' + fx[-1]], 'other_profile')
                self.assertEqual(model.runs['EV-DEMO' + fx[-1]], 'demo')
                self.assertEqual(model.execution[req], 'stale')

    def test_excluded_failing_runs_do_not_alter_current_pass(self):
        req, patterns, _ = self.CASES['FX-07']
        self.place(self.run_record(patterns, 'CUR'))
        self.place(self.run_record(patterns, 'ALT', 'fail', profileId='alt'))
        self.place(self.run_record(patterns, 'DEMO', 'fail', provenance='synthetic'))
        self.place(self.run_record(patterns, 'OLD', 'fail',
                                   inputs=dict(self.digests, rtlDigest='f' * 64, commandDigest='0' * 64)))
        model = self.load()
        self.assertEqual(model.runs['EV-CUR'], 'current')
        self.assertEqual(model.execution[req], 'pass')

    def test_excluded_failing_runs_alone_are_not_fail(self):
        for fx, (req, patterns, _) in self.CASES.items():
            with self.subTest(fx):
                self.place(self.run_record(patterns, 'ALT', 'fail', profileId='alt'))
                self.place(self.run_record(patterns, 'DEMO', 'fail', provenance='synthetic'))
                self.assertNotIn(self.load().execution.get(req, 'not_run'), ('fail', 'pass'))

    def test_partial_pattern_run_leaves_requirement_incomplete(self):
        # the different-VC pattern (VP-NOC-05) must not be implied by the other patterns
        req, patterns, _ = self.CASES['FX-07']
        self.place(self.run_record([p for p in patterns if p != 'VP-NOC-05'], 'CUR'))
        self.assertEqual(self.load().execution[req], 'incomplete')

    def test_failing_current_vc_pattern_fails_requirement(self):
        req, patterns, _ = self.CASES['FX-07']
        self.place(self.run_record([p for p in patterns if p != 'VP-NOC-05'], 'CUR'))
        self.place(self.run_record(['VP-NOC-05'], 'VC', 'fail'))
        self.assertEqual(self.load().execution[req], 'fail')

    def test_stale_rtl_edit_reports_source_hash_changed(self):
        rtl = self.root / 'rtl/noc_credit_counter.sv'
        rtl.write_text('// shifted\n' + rtl.read_text('utf8'), encoding='utf8', newline='\n')
        result = subprocess.run([sys.executable, 'sael.py', '--project', str(self.root), '--format', 'json',
                                 'check'], cwd=ROOT, capture_output=True, text=True, encoding='utf8', timeout=120)
        report = json.loads(result.stdout)
        self.assertFalse(report['complete'])
        self.assertTrue(any('Source hash changed' in d['message'] for d in report['diagnostics']), result.stdout[:1500])

    def test_edited_sva_marks_sva_artifact_stale(self):
        sva = self.root / 'verif/noc_credit_sva.sv'
        sva.write_text('// edited\n' + sva.read_text('utf8'), encoding='utf8', newline='\n')
        result = subprocess.run([sys.executable, 'sael.py', '--project', str(self.root), '--format', 'json',
                                 'check'], cwd=ROOT, capture_output=True, text=True, encoding='utf8', timeout=120)
        report = json.loads(result.stdout)
        self.assertFalse(report['complete'])
        self.assertTrue(any('Source hash changed' in d['message'] and 'ART-SVA-NOC' in json.dumps(d)
                            for d in report['diagnostics']), result.stdout[:1500])

    def test_progress_assumption_is_not_implied_by_fx08(self):
        req, patterns, _ = self.CASES['FX-08']
        self.place(self.run_record(patterns, 'CUR8'))
        model = self.load()
        self.assertEqual(model.execution[req], 'pass')
        self.assertNotEqual(model.execution.get('REQ-NOC-007', 'not_run'), 'pass')
        linked = {t['to']['id'] for t in model.by_kind['Trace'] if t['from']['id'] == 'REQ-NOC-007'}
        self.assertFalse(linked & set(patterns))

    def test_committed_fixture_has_no_execution_evidence(self):
        records = [json.loads(p.read_text(encoding='utf8'))
                   for p in (PROJECT / '.sael/evidence').glob('*.json')]
        self.assertTrue(records)
        for record in records:
            self.assertEqual(record['tool']['name'], 'noc-credit-structural')
            self.assertTrue(all(r['status'] == 'inconclusive' for r in record['results']))
        self.assertFalse((PROJECT / '.sael/runs').exists())


if __name__ == '__main__':
    unittest.main()
