"""NoC Workbench evidence freshness on an isolated project copy."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import evidence
import model_loader


class NocVersionedEvidence(unittest.TestCase):
    def test_current_and_excluded_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / 'noc'
            shutil.copytree(ROOT / 'examples/noc_credit', project)
            config = project / 'sael.project.yaml'
            settings = json.loads(config.read_text(encoding='utf8'))
            settings['profiles'].append(dict(settings['profiles'][0], id='alt'))
            config.write_text(json.dumps(settings), encoding='utf8')
            raw = b'isolated fixture checkpoint observation\n'
            (project / 'verif/fixture.log').write_bytes(raw)
            artifact = dict(schemaVersion=1, kind='Artifact', id='ART-FIXTURE-LOG', title='fixture log',
                            revision=1, lifecycle='draft', owner='fixture', artifactKind='log',
                            path='verif/fixture.log', contentHash=hashlib.sha256(raw).hexdigest(), profiles=['default'])
            (project / '.sael/artifacts/ART-FIXTURE-LOG.json').write_text(json.dumps(artifact), encoding='utf8')
            digests = evidence.input_digests(model_loader.load(project))
            folder = project / '.sael/evidence'
            folder.mkdir(exist_ok=True)
            def put(name, **overrides):
                record = dict(kind='EvidenceRun', schemaVersion=1, id='EV-' + name, revision=1,
                              runId='run-' + name, title=name, owner='fixture', lifecycle='draft',
                              profileId='default', tool=dict(name='fixture', version='1'), seed=1,
                              startedAt='2026-01-01T00:00:00Z', endedAt='2026-01-01T00:01:00Z',
                              provenance='imported', artifacts=['ART-FIXTURE-LOG'],
                              results=[dict(patternId='VP-NOC-04', checkpointId='CP-01', artifactId='ART-FIXTURE-LOG',
                                            reason='isolated fixture', status='pass')],
                              inputs=dict(digests, commandDigest='0' * 64))
                record.update(overrides)
                (folder / (record['id'] + '.json')).write_text(json.dumps(record), encoding='utf8')
            put('CURRENT')
            put('OLD', inputs=dict(digests, rtlDigest='f' * 64, commandDigest='0' * 64))
            put('OTHER', profileId='alt')
            put('DEMO', provenance='synthetic')
            model = model_loader.load(project)
            self.assertEqual([model.runs['EV-' + n] for n in ('CURRENT', 'OLD', 'OTHER', 'DEMO')],
                             ['current', 'stale', 'other_profile', 'demo'])
            # Other checkpoints for this requirement remain unexecuted.
            self.assertEqual(model.execution['REQ-NOC-002'], 'incomplete')
