"""REM-036 / FX-01, FX-02: async_fifo requirement -> RTL / SVA spans through the real `sael.py inspect` entry."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / 'examples/async_fifo'
FILES = {'ART-RTL': PROJECT / 'rtl/async_fifo.sv', 'ART-SVA': PROJECT / 'verif/async_fifo_sva.sv'}
GOLD = ROOT / 'tests/fixtures/async_fifo_range_gold.json'


def inspect(entity, project=PROJECT):
    result = subprocess.run([sys.executable, 'sael.py', '--project', str(project), '--format', 'json',
                             'inspect', entity], cwd=ROOT, capture_output=True, text=True,
                            encoding='utf8', timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout)['data']


def span_text(lines, span):
    chunk = lines[span['startLine'] - 1:span['endLine']]
    chunk[-1] = chunk[-1][:span['endColumn'] - 1]
    chunk[0] = chunk[0][span['startColumn'] - 1:]
    return '\n'.join(chunk)


def link_texts(entity, relation, project=PROJECT, files=FILES):
    out = []
    for link in inspect(entity, project)['links']:
        if link['relation'] != relation:
            continue
        for s in link['spans']:
            lines = files[s['artifactId']].read_text(encoding='utf-8').split('\n')
            out.append(span_text(lines, s['span']))
    return out


def linked_ranges(entity, relation, project=PROJECT):
    out = set()
    for link in inspect(entity, project)['links']:
        if link['relation'] != relation:
            continue
        for s in link['spans']:
            out.add((s['artifactId'], s['span']['startLine'], s['span']['endLine']))
    return out


class AsyncFifoWorkbenchTrace(unittest.TestCase):
    def test_fx01_sync_stage_spans_cover_both_directions(self):
        data = inspect('REQ-AF-003')
        self.assertIn('2段同期', data['record']['statement'])
        impl = '\n'.join(link_texts('REQ-AF-003', 'implemented_by'))
        for needle in ('wq2_rgray <= wq1_rgray', 'rq2_wgray <= rq1_wgray'):
            self.assertIn(needle, impl)
        self.assertTrue(link_texts('REQ-AF-003', 'verified_by'))
        for link in data['links']:
            self.assertEqual(link['resolutionState'], 'resolved')
            self.assertEqual(link['reviewState'], 'proposed')

    def test_fx02_full_is_write_domain_and_empty_is_read_domain(self):
        impl = link_texts('REQ-AF-004', 'implemented_by')
        full = [t for t in impl if 'full' in t]
        empty = [t for t in impl if 'empty' in t]
        self.assertEqual(len(full), 1)
        self.assertEqual(len(empty), 1)
        self.assertIn('wq2_rgray', full[0])
        self.assertNotIn('rq2_wgray', full[0])
        self.assertIn('rq2_wgray', empty[0])
        self.assertNotIn('wq2_rgray', empty[0])

    def test_no_run_evidence_is_claimed(self):
        # A structural inspection may be registered without simulation.
        evidence = [json.loads(p.read_text(encoding='utf8'))
                    for p in (PROJECT / '.sael/evidence').glob('*.json')]
        self.assertTrue(evidence)
        for record in evidence:
            self.assertEqual(record['tool']['name'], 'async-fifo-structural')
            self.assertTrue(all(r['status'] == 'inconclusive' for r in record['results']
                                if r['patternId'] in ('VP-AF-01', 'VP-AF-02')))
        self.assertFalse((PROJECT / '.sael/runs').exists())
        self.assertFalse(inspect('REQ-AF-003')['record']['lifecycle'] == 'approved')

    def test_linked_ranges_match_independent_gold(self):
        gold = json.loads(GOLD.read_text(encoding='utf-8'))
        for req, relations in gold['ranges'].items():
            for relation, artifacts in relations.items():
                expected = {(art, a, b) for art, pairs in artifacts.items() for a, b in pairs}
                with self.subTest(req=req, relation=relation):
                    self.assertEqual(linked_ranges(req, relation), expected)

    def test_distractor_lines_are_not_linked(self):
        gold = json.loads(GOLD.read_text(encoding='utf-8'))
        for req, lines in gold['distractors'].items():
            linked = [span for relation in ('implemented_by', 'verified_by') for span in linked_ranges(req, relation)]
            for art, line in lines:
                with self.subTest(req=req, artifact=art, line=line):
                    self.assertFalse(any(a == art and s <= line <= e for a, s, e in linked))

    def test_vp_af_01_to_08_are_registered_with_requirement(self):
        expected = {'VP-AF-01': 'REQ-AF-004', 'VP-AF-02': 'REQ-AF-004', 'VP-AF-03': 'REQ-AF-002',
                    'VP-AF-04': 'REQ-AF-007', 'VP-AF-05': 'REQ-AF-007', 'VP-AF-06': 'REQ-AF-006',
                    'VP-AF-07': 'REQ-AF-003', 'VP-AF-08': 'REQ-AF-003'}
        for pattern, req in expected.items():
            with self.subTest(pattern=pattern):
                self.assertEqual(inspect(pattern)['record']['requirements'], [req])

    def test_vp_af_01_to_03_realized_by_smoke_stimulus(self):
        files = {'ART-TEST': PROJECT / 'verif/async_fifo_smoke_tb.sv'}
        stimuli = {'VP-AF-01': 'write_pct = 100; read_pct = 20;',
                   'VP-AF-02': 'write_pct = 15; read_pct = 100;',
                   'VP-AF-03': 'write_pct = 60; read_pct = 60;'}
        for pattern, needle in stimuli.items():
            with self.subTest(pattern=pattern):
                self.assertEqual(link_texts(pattern, 'realized_by', files=files), [needle])

    def test_vp_af_08_reports_missing_cdc_evidence_as_unconfirmed(self):
        record = inspect('VP-AF-08')['record']
        self.assertIn('未確認', record['expected'][0]['expected'])

    def test_modified_rtl_is_not_counted_as_current_trace(self):
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / 'async_fifo'
            shutil.copytree(PROJECT, copy)
            rtl = copy / 'rtl/async_fifo.sv'
            rtl.write_text('// shifted\n' + rtl.read_text(encoding='utf-8'), encoding='utf-8', newline='\n')
            result = subprocess.run([sys.executable, 'sael.py', '--project', str(copy), '--format', 'json',
                                     'check'], cwd=ROOT, capture_output=True, text=True,
                                    encoding='utf8', timeout=60)
            report = json.loads(result.stdout)
            self.assertFalse(report['complete'])
            self.assertTrue(report['summary']['blocking'] or report['summary']['errors']
                            or any('stale' in d['message'].lower() or 'hash' in d['message'].lower()
                                   for d in report['diagnostics']), result.stdout[:1500])


class AsyncFifoVersionedEvidence(unittest.TestCase):
    """REQ-AF-006 (VP-AF-06/CP-01) in an isolated copy; the committed fixture stays evidence-free."""

    def setUp(self):
        import hashlib
        import shutil
        import tempfile
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.root = shutil.copytree(PROJECT, self.tmp / 'async_fifo')
        config = self.root / 'sael.project.yaml'
        data = json.loads(config.read_text(encoding='utf-8'))
        data['profiles'].append(dict(data['profiles'][0], id='alt'))
        config.write_text(json.dumps(data), encoding='utf-8')
        content = b'VP-AF-06 CP-01: fixture log only\n'
        (self.root / 'verif/result.log').write_bytes(content)
        log = dict(schemaVersion=1, kind='Artifact', id='ART-LOG', title='Fixture log', revision=1,
                   lifecycle='draft', owner='fixture', artifactKind='log', path='verif/result.log',
                   contentHash=hashlib.sha256(content).hexdigest(), profiles=['default'])
        (self.root / '.sael/artifacts/ART-LOG.json').write_text(json.dumps(log), encoding='utf-8')
        import evidence
        import model_loader
        self.evidence, self.loader = evidence, model_loader
        self.digests = evidence.input_digests(model_loader.load(self.root))

    def run_record(self, name, **over):
        run = dict(kind='EvidenceRun', schemaVersion=1, id='EV-' + name, revision=1, runId='run-' + name,
                   title=name, owner='fixture', lifecycle='draft', profileId='default',
                   tool=dict(name='fixture', version='1.0'), seed=1,
                   startedAt='2026-01-01T00:00:00Z', endedAt='2026-01-01T00:01:00Z',
                   provenance='imported', artifacts=['ART-LOG'],
                   results=[dict(patternId='VP-AF-06', checkpointId='CP-01', artifactId='ART-LOG',
                                 reason='fixture', status='pass')],
                   inputs=dict(self.digests, commandDigest='0' * 64))
        run.update(over)
        return run

    def place(self, run):
        folder = self.root / '.sael/evidence'
        folder.mkdir(exist_ok=True)
        (folder / (run['id'] + '.json')).write_text(json.dumps(run), encoding='utf-8')

    def load(self):
        return self.loader.load(self.root)

    def test_chain_requirement_to_pattern_to_current_run(self):
        self.assertEqual(self.load().execution.get('REQ-AF-006', 'not_run'), 'not_run')
        manifest = self.tmp / 'm.json'
        manifest.write_text(json.dumps(self.run_record('CUR')), encoding='utf-8')
        result = subprocess.run([sys.executable, 'sael.py', '--project', str(self.root), '--format', 'json',
                                 'evidence', 'import', str(manifest)], cwd=ROOT, capture_output=True,
                                text=True, encoding='utf8', timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        model = self.load()
        self.assertEqual(model.runs['EV-CUR'], 'current')
        self.assertEqual(model.execution['REQ-AF-006'], 'pass')
        trace = {t['relation']: t['to']['id'] for t in model.by_kind['Trace']
                 if t['from']['id'] in ('REQ-AF-006', 'VP-AF-06')}
        self.assertEqual(trace['implemented_by'], 'ART-RTL')
        self.assertEqual(trace['verified_by'], 'VP-AF-06')
        self.assertEqual(trace['realized_by'], 'ART-TEST')

    def test_old_other_profile_and_demo_runs_are_not_counted(self):
        excluded = {
            'OLD': self.run_record('OLD', inputs=dict(self.digests, rtlDigest='f' * 64, commandDigest='0' * 64)),
            'ALT': self.run_record('ALT', profileId='alt'),
            'DEMO': self.run_record('DEMO', provenance='synthetic'),
        }
        for run in excluded.values():
            self.place(run)
        model = self.load()
        self.assertEqual(model.runs['EV-OLD'], 'stale')
        self.assertEqual(model.runs['EV-ALT'], 'other_profile')
        self.assertEqual(model.runs['EV-DEMO'], 'demo')
        self.assertEqual(model.execution['REQ-AF-006'], 'stale')
        for name in ('ALT', 'DEMO'):
            self.assertNotEqual(model.runs['EV-' + name], 'current')

        self.place(self.run_record('ALT', profileId='alt', results=[dict(
            patternId='VP-AF-06', checkpointId='CP-01', artifactId='ART-LOG', reason='fixture', status='fail')]))
        self.place(self.run_record('DEMO', provenance='synthetic', results=[dict(
            patternId='VP-AF-06', checkpointId='CP-01', artifactId='ART-LOG', reason='fixture', status='fail')]))
        self.assertNotEqual(self.load().execution['REQ-AF-006'], 'fail')

    def test_excluded_runs_do_not_alter_a_current_run(self):
        self.place(self.run_record('CUR'))
        self.assertEqual(self.load().execution['REQ-AF-006'], 'pass')
        fail = [dict(patternId='VP-AF-06', checkpointId='CP-01', artifactId='ART-LOG', reason='x', status='fail')]
        self.place(self.run_record('ALT', profileId='alt', results=fail))
        self.place(self.run_record('DEMO', provenance='synthetic', results=fail))
        self.place(self.run_record('OLD', results=fail,
                                   inputs=dict(self.digests, rtlDigest='f' * 64, commandDigest='0' * 64)))
        model = self.load()
        self.assertEqual(model.runs['EV-CUR'], 'current')
        self.assertEqual(model.execution['REQ-AF-006'], 'pass')

    def test_fixture_stays_evidence_free_and_sva_asserts_both_sync_directions(self):
        sva = link_texts('REQ-AF-003', 'verified_by')
        joined = '\n'.join(sva)
        self.assertIn('a_read_sync', joined)
        self.assertIn('a_write_sync', joined)
        self.assertIn('wq2_rgray == $past(wq1_rgray)', joined)
        self.assertIn('rq2_wgray == $past(rq1_wgray)', joined)
        full = '\n'.join(link_texts('REQ-AF-004', 'verified_by'))
        self.assertIn('@(posedge wclk)', full.split('a_empty_flag')[0])
        self.assertIn('a_full_flag', full)
        self.assertIn('a_empty_flag', full)


if __name__ == '__main__':
    unittest.main()
