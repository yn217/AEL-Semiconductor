import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
EX = ROOT / 'examples/l2_mshr'


def load(folder):
    return {p.stem: json.loads(p.read_text(encoding='utf8')) for p in (EX / '.sael' / folder).glob('*.json')}


class L2MshrFixtureTest(unittest.TestCase):
    def test_draft_fixture_resolves_without_claiming_approval(self):
        result = subprocess.run([sys.executable, 'sael.py', '--project', 'examples/l2_mshr',
                                 '--format', 'json', 'check'], cwd=ROOT,
                                capture_output=True, text=True, encoding='utf8', timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['summary']['blocking'], 0)
        self.assertEqual(report['summary']['errors'], 0)
        self.assertFalse(report['complete'])

    def test_anchors_match_current_source_and_stay_draft(self):
        from hashlib import sha256
        artifacts, anchors = load('artifacts'), load('anchors')
        for record in artifacts.values():
            self.assertEqual(record['contentHash'], sha256((EX / record['path']).read_bytes()).hexdigest())
            self.assertEqual(record['lifecycle'], 'draft')
        for record in anchors.values():
            path = EX / artifacts[record['artifact']]['path']
            lines = path.read_text(encoding='utf8').split('\n')
            span = record['snapshot']['span']
            if span['startLine'] == span['endLine']:
                fragment = lines[span['startLine'] - 1][span['startColumn'] - 1:span['endColumn'] - 1]
            else:
                fragment = '\n'.join([lines[span['startLine'] - 1][span['startColumn'] - 1:]]
                                     + lines[span['startLine']:span['endLine'] - 1]
                                     + [lines[span['endLine'] - 1][:span['endColumn'] - 1]])
            self.assertEqual(sha256(fragment.encode()).hexdigest(), record['locator']['textHash'], record['id'])

    def test_merge_with_full_table_and_waiter_full_stall_are_distinct(self):
        # FX-06: REQ-MSHR-003 merge is independent of FREE entries; its RTL
        # anchor is the can_merge range, not the allocation range.
        anchors, traces = load('anchors'), load('traces')
        merge = traces['TR-RTL-003-REQ']
        alloc = traces['TR-RTL-002-REQ']
        merge_ids = {a['anchorId'] for a in merge['anchors']}
        alloc_ids = {a['anchorId'] for a in alloc['anchors']}
        self.assertFalse(merge_ids & alloc_ids)
        text = (EX / 'rtl/l2_mshr_req_ctrl.sv').read_text(encoding='utf8').split('\n')
        covered = ''
        for aid in merge_ids:
            s = anchors[aid]['snapshot']['span']
            covered += text[s['startLine'] - 1]
        self.assertIn('can_merge', covered)
        self.assertNotIn('free_any', covered)

    def test_fx05_requirements_span_multiple_modules(self):
        traces = load('traces')
        for req in ('REQ-MSHR-002', 'REQ-MSHR-005', 'REQ-MSHR-006'):
            targets = {t['to']['id'] for t in traces.values()
                       if t['from']['id'] == req and t['relation'] == 'implemented_by'}
            self.assertGreaterEqual(len(targets), 2, req)

    def test_sva_assertions_are_traced_to_their_requirements(self):
        anchors, traces = load('anchors'), load('traces')
        sva = (EX / 'verif/l2_mshr_sva.sv').read_text(encoding='utf8').split('\n')
        claimed = {t['from']['id']: [a['anchorId'] for a in t['anchors']]
                   for t in traces.values() if t['relation'] == 'verified_by' and t['to']['id'] == 'ART-SVA'}
        self.assertEqual(set(claimed), {'REQ-MSHR-004', 'REQ-MSHR-005', 'REQ-MSHR-007'})
        labels = {'REQ-MSHR-004': 'a_mem_hold:', 'REQ-MSHR-005': 'a_resp_hold:', 'REQ-MSHR-007': 'a_reset_quiet:'}
        for req, (aid,) in claimed.items():
            self.assertIn(labels[req], sva[anchors[aid]['snapshot']['span']['startLine'] - 1], req)

    def test_no_execution_evidence_is_registered(self):
        self.assertFalse((EX / '.sael/evidence').exists())
        self.assertFalse((EX / '.sael/runs').exists())


class L2MshrVersionedEvidence(unittest.TestCase):
    """REQ-MSHR-003 / VP-MSHR-02 (merge with full table) / CP-01 in an isolated copy."""
    REQ, VP = 'REQ-MSHR-003', 'VP-MSHR-02'
    # REQ-MSHR-003 is covered by merge-with-full-table (02), waiter-full stall (03) and the concurrent case (09)
    PATTERNS = ('VP-MSHR-02', 'VP-MSHR-03', 'VP-MSHR-09')

    def setUp(self):
        import shutil
        import tempfile
        from hashlib import sha256
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(EX, Path(temp.name) / 'l2_mshr')
        config = self.root / 'sael.project.yaml'
        data = json.loads(config.read_text('utf8'))
        data['profiles'].append(dict(data['profiles'][0], id='alt'))
        config.write_text(json.dumps(data), encoding='utf8')
        content = b'VP-MSHR-02 CP-01: fixture log only\n'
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
                   results=[dict(patternId=vp, checkpointId='CP-01', artifactId='ART-LOG',
                                 reason='fixture', status=status) for vp in self.PATTERNS],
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
                                text=True, encoding='utf8', timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        model = self.load()
        self.assertEqual(model.runs['EV-CUR'], 'current')
        self.assertEqual(model.execution[self.REQ], 'pass')
        relations = {(t['relation'], t['to']['id']) for t in model.by_kind['Trace'] if t['from']['id'] == self.REQ}
        self.assertIn(('verified_by', self.VP), relations)
        self.assertIn(('implemented_by', 'ART-RTL-REQ'), relations)
        self.assertIn(('implemented_by', 'ART-RTL-TBL'), relations)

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

    def test_single_pattern_run_leaves_requirement_incomplete(self):
        self.place(self.run_record('CUR', results=[dict(patternId=self.VP, checkpointId='CP-01',
                                                         artifactId='ART-LOG', reason='fixture', status='pass')]))
        self.assertEqual(self.load().execution[self.REQ], 'incomplete')

    def test_excluded_failing_runs_alone_are_not_fail(self):
        self.place(self.run_record('ALT', 'fail', profileId='alt'))
        self.place(self.run_record('DEMO', 'fail', provenance='synthetic'))
        self.assertNotIn(self.load().execution.get(self.REQ, 'not_run'), ('fail', 'pass'))

    def test_stale_rtl_edit_reports_source_hash_changed(self):
        rtl = self.root / 'rtl/l2_mshr_req_ctrl.sv'
        rtl.write_text('// shifted\n' + rtl.read_text('utf8'), encoding='utf8', newline='\n')
        result = subprocess.run([sys.executable, 'sael.py', '--project', str(self.root), '--format', 'json',
                                 'check'], cwd=ROOT, capture_output=True, text=True, encoding='utf8', timeout=120)
        report = json.loads(result.stdout)
        self.assertFalse(report['complete'])
        self.assertTrue(any('Source hash changed' in d['message'] for d in report['diagnostics']), result.stdout[:1500])


if __name__ == '__main__':
    unittest.main()
