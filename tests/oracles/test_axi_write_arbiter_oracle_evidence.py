from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'examples/axi_write_arbiter'
sys.path.insert(0, str(BASE / 'verif'))
import axi_write_arbiter_oracle as oracle

ORACLE_TO_CHECKPOINT = {
    'aw-grant-round-robin': ('VP-AWA-01', 'CP-01'),
    'aw-held-to-target': ('VP-AWA-02', 'CP-01'),
    'w-ready-owner-only': ('VP-AWA-04', 'CP-01'),
    'b-routed-to-owner': ('VP-AWA-07', 'CP-01'),
    'b-response-payload': ('VP-AWA-07', 'CP-01'),
    'w-stall-hold': ('VP-AWA-05', 'CP-01'),
    'b-stall-hold': ('VP-AWA-06', 'CP-01'),
}
COMMANDS = [['python', 'verif/axi_write_arbiter_oracle.py']]
PAYLOAD = dict(id=1, addr=0x1000, len=0)


def gold_events():
    return [oracle.edge(s_awvalid=[1, 0], s_awready=[1, 0], s_aw=[PAYLOAD, None]),
            oracle.edge(m_awvalid=1, m_aw=PAYLOAD),
            oracle.edge(m_awvalid=1, m_aw=PAYLOAD, m_awready=1)]


def fault_events():
    return [oracle.edge(s_awvalid=[1, 0], s_awready=[0, 1], s_aw=[PAYLOAD, None])]


def wlast_stall_events(drop_valid=False):
    beat = {'data': 0xB, 'last': 1}
    stall = oracle.edge(s_wvalid=[1, 0], s_w=[beat, None], m_wvalid=1, m_w=beat)
    accept = oracle.edge(s_wvalid=[1, 0], s_w=[beat, None], m_wvalid=int(not drop_valid), m_w=beat,
                         m_wready=1, s_wready=[1, 0])
    return gold_events() + [stall, accept]


def to_results(checks, artifact_id):
    grouped = {}
    for check in checks:
        key = ORACLE_TO_CHECKPOINT.get(check['checkpointId'])
        if key:
            grouped.setdefault(key, []).append(check)
    results = []
    for (pattern, checkpoint), items in sorted(grouped.items()):
        failed = [c['cycle'] for c in items if c['status'] == 'fail']
        results.append(dict(patternId=pattern, checkpointId=checkpoint, artifactId=artifact_id,
                            reason=f'oracle {len(items)} checks, failed cycles {failed}',
                            status='fail' if failed else 'pass'))
    return results


class AxiWriteArbiterOracleEvidence(unittest.TestCase):
    def test_b_response_mismatch_is_not_lost_in_evidence(self):
        checks = oracle.Oracle()
        beat = {'data': 0xB, 'last': 1}
        checks.run(gold_events() + [
            oracle.edge(s_wvalid=[1, 0], s_wready=[1, 0], s_w=[beat, None],
                        m_wvalid=1, m_wready=1, m_w=beat),
            oracle.edge(m_bvalid=1, m_bready=1, m_bid=1, m_bresp=2,
                        s_bvalid=[1, 0], s_bready=[1, 0], s_bid=1, s_bresp=0),
        ])
        result = to_results(checks.results, 'ART-ORACLE')
        self.assertEqual(next(r for r in result if r['patternId'] == 'VP-AWA-07')['status'], 'fail')

    def setUp(self):
        import evidence
        import model_loader
        self.evidence = evidence
        self.loader = model_loader
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(BASE, Path(temp.name) / 'axi_write_arbiter')
        self.manifest_dir = Path(temp.name)

    def record_oracle(self, name, events):
        checks = oracle.Oracle()
        checks.run(events)
        log = ''.join(json.dumps(c, sort_keys=True) + '\n' for c in checks.results)
        log_bytes = log.encode('utf8')
        (self.root / 'verif/oracle_run.jsonl').write_bytes(log_bytes)
        artifact = dict(schemaVersion=1, kind='Artifact', id='ART-ORACLE', title='Oracle run log', revision=1,
                        lifecycle='draft', owner='fixture', artifactKind='log', path='verif/oracle_run.jsonl',
                        contentHash=sha256(log_bytes).hexdigest(), profiles=['default'])
        (self.root / '.sael/artifacts/ART-ORACLE.json').write_text(json.dumps(artifact), encoding='utf8')
        digests = self.evidence.input_digests(self.loader.load(self.root))
        command = json.dumps(COMMANDS, separators=(',', ':')).encode()
        run = dict(kind='EvidenceRun', schemaVersion=1, id='EV-' + name, revision=1, runId='oracle-' + name,
                   title=name, owner='fixture', lifecycle='draft', profileId='default',
                   tool=dict(name='axi_write_arbiter_oracle', version='1'), seed=0,
                   startedAt='2026-01-01T00:00:00Z', endedAt='2026-01-01T00:01:00Z',
                   provenance='real', artifacts=['ART-ORACLE'],
                   results=to_results(checks.results, 'ART-ORACLE'),
                   inputs=dict(digests, commandDigest=sha256(command).hexdigest()))
        manifest = self.manifest_dir / (name + '.json')
        manifest.write_text(json.dumps(run), encoding='utf8')
        return manifest

    def import_manifest(self, manifest):
        return subprocess.run([sys.executable, 'sael.py', '--project', str(self.root), '--format', 'json',
                               'evidence', 'import', str(manifest)], cwd=ROOT, capture_output=True,
                              text=True, encoding='utf8', timeout=60)

    def test_gold_oracle_run_imports_as_current_and_passes_linked_requirements(self):
        manifest = self.record_oracle('GOLD', gold_events())
        result = self.import_manifest(manifest)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        model = self.loader.load(self.root)
        self.assertEqual(model.runs['EV-GOLD'], 'current')
        self.assertEqual(model.execution['REQ-AWA-001'], 'pass')
        self.assertEqual(model.execution['REQ-AWA-002'], 'pass')

    def test_fault_oracle_run_is_recorded_as_fail_for_its_requirement(self):
        manifest = self.record_oracle('FAULT', fault_events())
        result = self.import_manifest(manifest)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        model = self.loader.load(self.root)
        self.assertEqual(model.runs['EV-FAULT'], 'current')
        self.assertEqual(model.execution['REQ-AWA-001'], 'fail')

    def test_wlast_stall_hold_is_recorded_as_pass_for_vp05(self):
        manifest = self.record_oracle('STALL', wlast_stall_events())
        result = self.import_manifest(manifest)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        run = json.loads(manifest.read_text('utf8'))
        vp05 = [r for r in run['results'] if r['patternId'] == 'VP-AWA-05']
        self.assertEqual([r['status'] for r in vp05], ['pass'])
        self.assertEqual(self.loader.load(self.root).runs['EV-STALL'], 'current')

    def test_dropped_wlast_valid_during_stall_is_recorded_as_fail_for_vp05(self):
        manifest = self.record_oracle('STALLFAULT', wlast_stall_events(drop_valid=True))
        result = self.import_manifest(manifest)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        run = json.loads(manifest.read_text('utf8'))
        vp05 = [r for r in run['results'] if r['patternId'] == 'VP-AWA-05']
        self.assertEqual([r['status'] for r in vp05], ['fail'])

    def test_tampered_oracle_log_is_rejected_and_not_written(self):
        manifest = self.record_oracle('GOLD', gold_events())
        (self.root / 'verif/oracle_run.jsonl').write_text('tampered\n', encoding='utf8')
        result = self.import_manifest(manifest)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse((self.root / '.sael/evidence').exists())

    def test_oracle_run_with_old_rtl_digest_is_stale_not_counted(self):
        manifest = self.record_oracle('OLD', gold_events())
        run = json.loads(manifest.read_text('utf8'))
        run['inputs']['rtlDigest'] = 'f' * 64
        manifest.write_text(json.dumps(run), encoding='utf8')
        folder = self.root / '.sael/evidence'
        folder.mkdir(exist_ok=True)
        (folder / 'EV-OLD.json').write_text(json.dumps(run), encoding='utf8')
        model = self.loader.load(self.root)
        self.assertEqual(model.runs['EV-OLD'], 'stale')
        self.assertEqual(model.execution['REQ-AWA-001'], 'stale')


if __name__ == '__main__':
    unittest.main()
