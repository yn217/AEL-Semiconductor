"""REM-015 / MUT-09..12. Static analysis only: no simulator, so no functional FAIL is claimed."""
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import evidence
import model_loader
import resolver
from source_index import open_source

FIXTURE = ROOT / 'examples/sync_fifo'
GUARD = 'rst_n && full && wr_en |->'


def anchor(name):
    return json.loads((FIXTURE / '.sael/anchors' / (name + '.json')).read_text('utf8'))


class AnalysisMutationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(FIXTURE, Path(temp.name) / 'project')

    def mutate(self, relative, edit):
        path = self.root / relative
        path.write_bytes(edit(path.read_bytes().decode('utf8')).encode('utf8'))
        return open_source(path)

    def test_unmodified_fixture_control_is_not_stale_and_anchors_resolve(self):
        model = model_loader.load(self.root)
        self.assertNotIn('ART-SVA', model.stale)
        self.assertNotIn('ART-RTL', model.stale)
        self.assertIn('ANC-SVA-A-FULL-REJECT', model.resolved)
        source = open_source(self.root / 'rtl/sync_fifo.sv')
        for name in ('ANC-RTL-WR-ACCEPT', 'ANC-RTL-RD-ACCEPT', 'ANC-RTL-WRAP'):
            self.assertEqual(resolver.resolve(source, anchor(name))['status'], 'resolved', name)
        self.evidence = dict(artifactStale=sorted(model.stale), svaAnchorResolved='ANC-SVA-A-FULL-REJECT' in model.resolved,
                             rtlAnchorsResolved=['ANC-RTL-WR-ACCEPT', 'ANC-RTL-RD-ACCEPT', 'ANC-RTL-WRAP'])

    def test_mut01_accept_condition_change_is_stale_not_functional_fail(self):
        self.assertNotIn('ART-RTL', model_loader.load(self.root).stale)
        source = self.mutate('rtl/sync_fifo.sv', lambda s: s.replace('wr_en && !full;', 'wr_en && full;', 1))
        model = model_loader.load(self.root)
        self.assertIn('ART-RTL', model.stale)
        self.assertNotEqual(resolver.resolve(source, anchor('ANC-RTL-WR-ACCEPT'))['status'], 'resolved')
        self.assertFalse(any(model.execution.get(r) == 'fail' for r in model.execution))
        self.evidence = dict(artifactStale='ART-RTL' in model.stale,
                             anchorStatus=resolver.resolve(source, anchor('ANC-RTL-WR-ACCEPT'))['status'],
                             functionalFailure=any(model.execution.get(r) == 'fail' for r in model.execution))

    def test_mut09_sva_antecedent_change_is_stale_not_functional_fail(self):
        source = self.mutate('verif/fifo_sva.sv', lambda s: s.replace(GUARD, 'rst_n && !full && wr_en |->', 1))
        model = model_loader.load(self.root)
        self.assertIn('ART-SVA', model.stale)
        self.assertNotIn('ANC-SVA-A-FULL-REJECT', model.resolved)
        diagnostics = [d for d in model.diagnostics if d['entityId'] == 'ANC-SVA-A-FULL-REJECT']
        self.assertTrue(diagnostics and all(d['ruleId'] == 'ANC-001' for d in diagnostics))
        self.assertFalse(any(model.execution.get(r) == 'fail' for r in model.execution))
        self.evidence = dict(artifactStale='ART-SVA' in model.stale,
                             anchorStatus=resolver.resolve(source, anchor('ANC-SVA-A-FULL-REJECT'))['status'],
                             diagnosticRules=sorted({d['ruleId'] for d in diagnostics}),
                             functionalFailure=any(model.execution.get(r) == 'fail' for r in model.execution))

    def test_mut10_leading_comments_move_the_range_only(self):
        source = self.mutate('rtl/sync_fifo.sv', lambda s: '// c\n' * 10 + s)
        spans = []
        for name in ('ANC-RTL-WR-ACCEPT', 'ANC-RTL-RD-ACCEPT', 'ANC-RTL-WRAP'):
            record = anchor(name)
            span = record['snapshot']['span']
            found = resolver.resolve(source, record)
            self.assertEqual(found['status'], 'resolved', name)
            moved = found['candidates'][0]
            self.assertEqual(moved['startLine'], span['startLine'] + 10)
            self.assertEqual(moved['endLine'], span['endLine'] + 10)
            self.assertEqual((moved['startColumn'], moved['endColumn']), (span['startColumn'], span['endColumn']))
            spans.append(dict(anchorId=name, originalLine=span['startLine'], resolvedLine=moved['startLine'],
                              status=found['status']))
        model = model_loader.load(self.root)
        self.assertIn('ART-RTL', model.stale)
        self.evidence = dict(spans=spans, artifactStale='ART-RTL' in model.stale)

    def test_mut11_duplicate_is_ambiguous_and_deleted_is_missing(self):
        record = anchor('ANC-RTL-WR-ACCEPT')
        line = record['snapshot']['span']['startLine']

        def duplicate(text):
            rows = text.split('\n')
            rows.insert(line, rows[line - 1])
            return '\n'.join(rows)

        found = resolver.resolve(self.mutate('rtl/sync_fifo.sv', duplicate), record)
        self.assertEqual(found['status'], 'ambiguous')
        self.assertEqual(len(found['candidates']), 2)
        self.evidence = dict(anchorStatus=found['status'], candidateCount=len(found['candidates']))

    def test_mut11_deleted_range_is_not_relocated(self):
        record = anchor('ANC-RTL-WR-ACCEPT')
        line = record['snapshot']['span']['startLine']
        source = self.mutate('rtl/sync_fifo.sv',
                             lambda s: '\n'.join(r for i, r in enumerate(s.split('\n'), 1) if i != line))
        found = resolver.resolve(source, record)
        self.assertIn(found['status'], ('missing', 'changed'))
        self.assertFalse(found.get('candidates'))
        self.evidence = dict(anchorStatus=found['status'], candidateCount=len(found.get('candidates', [])))


class EvidenceMutationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(FIXTURE, Path(temp.name) / 'project')
        content = b'CP-01: test fixture only\n'
        self.log = self.root / 'verif/result.log'
        self.log.write_bytes(content)
        artifact = dict(schemaVersion=1, kind='Artifact', id='ART-LOG', title='Fixture log', revision=1,
                        lifecycle='draft', owner='fixture', artifactKind='log', path='verif/result.log',
                        contentHash=hashlib.sha256(content).hexdigest(), profiles=['default'])
        (self.root / '.sael/artifacts/ART-LOG.json').write_text(json.dumps(artifact), 'utf8')
        self.model = model_loader.load(self.root)
        self.run = dict(kind='EvidenceRun', schemaVersion=1, id='EV-01', revision=1, runId='run-001',
                        title='Test', owner='fixture', lifecycle='draft', profileId='default',
                        tool=dict(name='fixture', version='1.0'), seed=1, startedAt='2026-01-01T00:00:00Z',
                        endedAt='2026-01-01T00:01:00Z', provenance='imported', artifacts=['ART-LOG'],
                        results=[dict(patternId='VP-FIFO-003-01', checkpointId='CP-01',
                                      artifactId='ART-LOG', reason='Fixture', status='pass')],
                        inputs=dict(evidence.input_digests(self.model), commandDigest='0' * 64))
        self.model.by_kind['EvidenceRun'].append(self.run)

    def state(self):
        evidence.evaluate(self.model)
        return self.model.execution['REQ-FIFO-003-A'], self.model.runs['EV-01']

    def test_mut12_changed_version_is_stale_and_not_counted(self):
        self.assertEqual(self.state()[1], 'current')
        self.assertEqual(self.state()[0], 'incomplete')
        self.run['inputs']['rtlDigest'] = '1' * 64
        requirement, run = self.state()
        self.assertEqual(requirement, 'stale')
        self.assertNotEqual(run, 'current')
        self.evidence = dict(requirementStatus=requirement, runStatus=run)

    def test_mut12_deleted_log_file_is_missing_not_current_success(self):
        self.assertEqual(self.state()[1], 'current')
        self.log.unlink()
        self.model = model_loader.load(self.root)
        self.model.by_kind['EvidenceRun'].append(self.run)
        requirement, run = self.state()
        self.assertNotEqual(run, 'current')
        self.assertNotEqual(requirement, 'pass')
        self.evidence = dict(requirementStatus=requirement, runStatus=run, logPresent=self.log.exists())

    def test_mut12_removed_evidence_is_not_current_success(self):
        self.run['artifacts'] = []
        requirement, run = self.state()
        self.assertNotEqual(run, 'current')
        self.assertNotEqual(requirement, 'pass')
        self.run['results'] = []
        self.assertEqual(self.state()[0], 'not_run')
        requirement, run = self.state()
        self.evidence = dict(requirementStatus=requirement, runStatus=run, artifactRefs=self.run['artifacts'],
                             resultCount=len(self.run['results']))


if __name__ == '__main__':
    unittest.main()
