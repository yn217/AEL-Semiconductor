from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'examples/axi_write_arbiter'


def records(folder):
    return {p.stem: json.loads(p.read_text('utf8')) for p in (BASE / '.sael' / folder).glob('*.json')}


class AxiWriteArbiterFixtureTest(unittest.TestCase):
    def test_draft_fixture_resolves_without_claiming_approval(self):
        result = subprocess.run([sys.executable, 'sael.py', '--project', 'examples/axi_write_arbiter',
                                 '--format', 'json', 'check'], cwd=ROOT,
                                capture_output=True, text=True, encoding='utf8', timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['summary']['blocking'], 0)
        self.assertEqual(report['summary']['errors'], 0)
        self.assertFalse(report['complete'])
        warnings = {(d['entityId'], d['message']) for d in report['diagnostics']}
        for number in range(1, 8):
            for relation in ('implemented_by', 'verified_by'):
                self.assertIn((f'REQ-AWA-{number:03d}', 'Only candidates for ' + relation), warnings)

    def test_anchors_match_current_sources(self):
        arts = records('artifacts')
        for anchor in records('anchors').values():
            art = arts[anchor['artifact']]
            data = (BASE / art['path']).read_bytes()
            self.assertEqual(anchor['snapshot']['contentHash'], sha256(data).hexdigest(), anchor['id'])
            span = anchor['snapshot']['span']
            lines = (BASE / art['path']).read_text('utf8').split('\n')
            if span['startLine'] == span['endLine']:
                text = lines[span['startLine'] - 1][span['startColumn'] - 1:span['endColumn'] - 1]
            else:
                text = '\n'.join([lines[span['startLine'] - 1][span['startColumn'] - 1:]]
                                 + lines[span['startLine']:span['endLine'] - 1]
                                 + [lines[span['endLine'] - 1][:span['endColumn'] - 1]])
            self.assertEqual(sha256(text.encode()).hexdigest(), anchor['locator']['textHash'], anchor['id'])

    def test_requirement_rtl_sva_pattern_chain(self):
        traces = records('traces').values()
        patterns = records('patterns')
        self.assertEqual(sorted(patterns), [f'VP-AWA-{n:02d}' for n in range(1, 11)])
        for n in range(1, 8):
            req = f'REQ-AWA-{n:03d}'
            kinds = {(t['relation'], t['to']['id'][:3]) for t in traces if t['from']['id'] == req}
            self.assertIn(('implemented_by', 'ART'), kinds)
            self.assertIn(('verified_by', 'ART'), kinds)
            self.assertIn(('verified_by', 'VP-'), kinds)
        for pattern in patterns.values():
            for cp in pattern['expected']:
                for ob in cp['obligationRefs']:
                    self.assertIn(ob, records('obligations'))

    def test_stall_hold_patterns_reach_sva(self):
        traces = {t['id']: t for t in records('traces').values()}
        # FX-04: READY-low hold conditions map to the hold assertions.
        aw_hold = {a['anchorId'] for a in traces['TR-SVA-002']['anchors']}
        w_hold = {a['anchorId'] for a in traces['TR-SVA-004']['anchors']}
        anchors = records('anchors')
        sva = (BASE / 'verif/axi_write_arbiter_sva.sv').read_text('utf8').split('\n')
        def starts_with_label(ids, label):
            for aid in ids:
                span = anchors[aid]['snapshot']['span']
                if sva[span['startLine'] - 1][span['startColumn'] - 1:].startswith(label + ':'):
                    return True
            return False
        self.assertTrue(starts_with_label(aw_hold, 'a_aw_hold'))
        self.assertTrue(starts_with_label(w_hold, 'a_w_hold'))
        self.assertTrue(starts_with_label(aw_hold, 'a_aw_payload'))
        self.assertEqual(records('patterns')['VP-AWA-02']['requirements'], ['REQ-AWA-002'])
        self.assertEqual(records('patterns')['VP-AWA-05']['requirements'], ['REQ-AWA-004'])

    def test_fx04_hold_patterns_link_stimulus_and_checkpoint_to_test_source(self):
        self.assert_linked({
            ('VP-AWA-02', 'ST-01'): ('stimulus', 'm_awready'),
            ('VP-AWA-02', 'CP-01'): ('check', 'AWVALID or payload changed before AWREADY'),
            ('VP-AWA-05', 'ST-01'): ('stimulus', 'm_wready'),
            ('VP-AWA-05', 'CP-01'): ('check', 'WVALID, data or WLAST changed before WREADY'),
        })

    def test_fx03_patterns_link_stimulus_and_checkpoint_to_test_source(self):
        self.assert_linked({
            ('VP-AWA-01', 'ST-01'): ('stimulus', 's_awvalid[i]'),
            ('VP-AWA-01', 'CP-01'): ('check', 'round robin expects'),
            ('VP-AWA-04', 'ST-01'): ('stimulus', 's_wvalid[i]'),
            ('VP-AWA-04', 'CP-01'): ('check', 'outside its W phase'),
            ('VP-AWA-06', 'ST-01'): ('stimulus', 's_wlast[i]'),
            ('VP-AWA-06', 'CP-01'): ('check', 'WLAST does not match AWLEN'),
            ('VP-AWA-07', 'ST-01'): ('stimulus', 's_bready[i]'),
            ('VP-AWA-07', 'CP-01'): ('check', 'BVALID to initiator'),
        })

    def assert_linked(self, expected):
        anchors = records('anchors')
        lines = (BASE / 'verif/axi_write_arbiter_smoke_tb.sv').read_text('utf8').split('\n')
        linked = {}
        for trace in records('traces').values():
            if trace['relation'] in ('realized_by', 'observed_by') and trace['to']['id'] == 'ART-TEST':
                key = (trace['from']['id'], trace['from'].get('fieldId'))
                if key in expected:
                    linked[key] = trace
        self.assertEqual(set(linked), set(expected))
        for key, (role, needle) in expected.items():
            trace = linked[key]
            self.assertEqual(trace['role'], role, key)
            self.assertEqual(len(trace['anchors']), 1, key)
            span = anchors[trace['anchors'][0]['anchorId']]['snapshot']['span']
            self.assertEqual(span['startLine'], span['endLine'], key)
            text = lines[span['startLine'] - 1][span['startColumn'] - 1:span['endColumn'] - 1]
            self.assertIn(needle, text, key)


class AxiWriteArbiterVersionedEvidence(unittest.TestCase):
    """REQ-AWA-002 / VP-AWA-02 / CP-01 in an isolated copy; the committed fixture stays evidence-free."""
    REQ, VP = 'REQ-AWA-002', 'VP-AWA-02'

    def setUp(self):
        import shutil
        import tempfile
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(BASE, Path(temp.name) / 'axi_write_arbiter')
        config = self.root / 'sael.project.yaml'
        data = json.loads(config.read_text('utf8'))
        data['profiles'].append(dict(data['profiles'][0], id='alt'))
        config.write_text(json.dumps(data), encoding='utf8')
        content = b'VP-AWA-02 CP-01: fixture log only\n'
        (self.root / 'verif/result.log').write_bytes(content)
        log = dict(schemaVersion=1, kind='Artifact', id='ART-LOG', title='Fixture log', revision=1,
                   lifecycle='draft', owner='fixture', artifactKind='log', path='verif/result.log',
                   contentHash=sha256(content).hexdigest(), profiles=['default'])
        (self.root / '.sael/artifacts/ART-LOG.json').write_text(json.dumps(log), encoding='utf8')
        import evidence
        import model_loader
        self.loader = model_loader
        self.digests = evidence.input_digests(model_loader.load(self.root))

    def run_record(self, name, status='pass', **over):
        run = dict(kind='EvidenceRun', schemaVersion=1, id='EV-' + name, revision=1, runId='run-' + name,
                   title=name, owner='fixture', lifecycle='draft', profileId='default',
                   tool=dict(name='fixture', version='1.0'), seed=1,
                   startedAt='2026-01-01T00:00:00Z', endedAt='2026-01-01T00:01:00Z',
                   provenance='imported', artifacts=['ART-LOG'],
                   results=[dict(patternId=self.VP, checkpointId='CP-01', artifactId='ART-LOG',
                                 reason='fixture', status=status)],
                   inputs=dict(self.digests, commandDigest='0' * 64))
        run.update(over)
        return run

    def place(self, run):
        folder = self.root / '.sael/evidence'
        folder.mkdir(exist_ok=True)
        (folder / (run['id'] + '.json')).write_text(json.dumps(run), encoding='utf8')

    def load(self):
        return self.loader.load(self.root)

    def old(self, name, **kw):
        return self.run_record(name, inputs=dict(self.digests, rtlDigest='f' * 64, commandDigest='0' * 64), **kw)

    def test_chain_to_current_run_via_import_entry(self):
        self.assertEqual(self.load().execution.get(self.REQ, 'not_run'), 'not_run')
        manifest = self.root.parent / 'm.json'
        manifest.write_text(json.dumps(self.run_record('CUR')), encoding='utf8')
        result = subprocess.run([sys.executable, 'sael.py', '--project', str(self.root), '--format', 'json',
                                 'evidence', 'import', str(manifest)], cwd=ROOT, capture_output=True,
                                text=True, encoding='utf8', timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        model = self.load()
        self.assertEqual(model.runs['EV-CUR'], 'current')
        self.assertEqual(model.execution[self.REQ], 'pass')
        relations = {(t['relation'], t['to']['id']) for t in model.by_kind['Trace'] if t['from']['id'] == self.REQ}
        self.assertIn(('verified_by', self.VP), relations)

    def test_old_other_profile_and_demo_runs_are_not_counted(self):
        self.place(self.old('OLD'))
        self.place(self.run_record('ALT', profileId='alt'))
        self.place(self.run_record('DEMO', provenance='synthetic'))
        model = self.load()
        self.assertEqual(model.runs['EV-OLD'], 'stale')
        self.assertEqual(model.runs['EV-ALT'], 'other_profile')
        self.assertEqual(model.runs['EV-DEMO'], 'demo')
        self.assertEqual(model.execution[self.REQ], 'stale')

    def test_excluded_failing_runs_do_not_alter_current_pass(self):
        self.place(self.run_record('CUR'))
        self.place(self.run_record('ALT', 'fail', profileId='alt'))
        self.place(self.run_record('DEMO', 'fail', provenance='synthetic'))
        self.place(self.old('OLD', status='fail'))
        model = self.load()
        self.assertEqual(model.runs['EV-CUR'], 'current')
        self.assertEqual(model.execution[self.REQ], 'pass')

    def test_excluded_failing_runs_alone_are_not_fail(self):
        self.place(self.run_record('ALT', 'fail', profileId='alt'))
        self.place(self.run_record('DEMO', 'fail', provenance='synthetic'))
        self.assertNotIn(self.load().execution.get(self.REQ, 'not_run'), ('fail', 'pass'))

    def test_stale_rtl_edit_reports_source_hash_changed(self):
        rtl = self.root / 'rtl/axi_write_arbiter.sv'
        rtl.write_text('// shifted\n' + rtl.read_text('utf8'), encoding='utf8', newline='\n')
        result = subprocess.run([sys.executable, 'sael.py', '--project', str(self.root), '--format', 'json',
                                 'check'], cwd=ROOT, capture_output=True, text=True, encoding='utf8', timeout=60)
        report = json.loads(result.stdout)
        self.assertFalse(report['complete'])
        self.assertTrue(any('Source hash changed' in d['message'] for d in report['diagnostics']), result.stdout[:1500])

    def test_edited_stimulus_source_makes_fx04_links_stale(self):
        tb = self.root / 'verif/axi_write_arbiter_smoke_tb.sv'
        tb.write_text('// shifted\n' + tb.read_text('utf8'), encoding='utf8', newline='\n')
        result = subprocess.run([sys.executable, 'sael.py', '--project', str(self.root), '--format', 'json',
                                 'check'], cwd=ROOT, capture_output=True, text=True, encoding='utf8', timeout=60)
        report = json.loads(result.stdout)
        self.assertFalse(report['complete'])
        changed = [d for d in report['diagnostics'] if 'Source hash changed' in d['message']]
        self.assertTrue(any(d['entityId'] == 'ART-TEST' for d in changed), result.stdout[:1500])

    def test_committed_fixture_has_no_runs_or_evidence(self):
        self.assertFalse((BASE / '.sael/runs').exists())
        self.assertFalse((BASE / '.sael/evidence').exists())


if __name__ == '__main__':
    unittest.main()
