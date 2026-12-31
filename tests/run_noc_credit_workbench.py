"""Publish actual directed NoC RTL results into a disposable Workbench project."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import evidence
import model_loader
from run_noc_credit_directed import source_hashes, RTL_DIR, validate_boundaries
from sael.verification.noc_credit_workbench import smoke_checks


def digest(data):
    return sha256(data).hexdigest()


def validate_bundle(bundle, expected):
    if bundle.get('sourceHashes') != expected:
        raise ValueError('NoC source identity mismatch')
    validate_boundaries(bundle)
    checks = smoke_checks(bundle['output'], bundle['returncode'])
    if [tuple(c) for c in bundle.get('checks', [])] != checks:
        raise ValueError('NoC checkpoint results mismatch')
    if not all(bundle.get(k) for k in ('startedAt', 'endedAt', 'toolVersion')):
        raise ValueError('Missing NoC runner metadata')
    return checks


def run(project):
    project = Path(project).resolve()
    original = RTL_DIR.parent.resolve()
    if project == original or original in project.parents or not (project / 'sael.project.yaml').is_file():
        raise ValueError('Use a disposable NoC project copy')
    model = model_loader.load(project)
    if model.config.get('projectId') != 'NOC-CREDIT-EVAL' or model.profile != 'default' or model.fatal:
        raise ValueError('Expected a valid default NoC project')
    before = source_hashes(project)
    if before != source_hashes(original):
        raise ValueError('Project differs from runner sources')
    inputs = evidence.input_digests(model)
    command = [sys.executable, '-B', str(ROOT / 'tests/run_noc_credit_directed.py')]
    completed = subprocess.run(command, check=True, capture_output=True, text=True, encoding='utf8', timeout=600)
    bundle = json.loads(completed.stdout)
    checks = validate_bundle(bundle, before)
    if source_hashes(project) != before or evidence.input_digests(model_loader.load(project)) != inputs:
        raise ValueError('NoC project changed during execution')
    token, created = uuid4().hex.upper(), []

    def create(path, data):
        with path.open('xb') as stream:
            created.append(path)
            stream.write(data)

    def artifact(aid, relative, data):
        create(project / relative, data)
        record = dict(schemaVersion=1, kind='Artifact', id=aid, title=relative, revision=1,
                      lifecycle='draft', owner='evaluation', artifactKind='log', path=relative,
                      contentHash=digest(data), profiles=['default'])
        create(project / '.sael/artifacts' / (aid + '.json'), json.dumps(record).encode())

    try:
        log_id, command_id = 'ART-LOG-' + token, 'ART-CMD-' + token
        log = (bundle['output'] + '\nBoundary evidence:\n' + json.dumps(
            dict(hashes=bundle['boundaryHashes'], results=bundle['boundaryResults']), ensure_ascii=False, indent=2))
        artifact(log_id, f'verif/directed-{token}.log', log.encode('utf8'))
        command_bytes = json.dumps([command], separators=(',', ':')).encode()
        artifact(command_id, f'verif/command-{token}.json', command_bytes)
        if evidence.input_digests(model_loader.load(project)) != inputs:
            raise ValueError('NoC project changed before publication')
        record = dict(schemaVersion=1, kind='EvidenceRun', id='EV-' + token, runId='noc-' + token,
                      revision=1, title='NoC directed smoke checks', owner='evaluation', lifecycle='draft',
                      profileId='default', tool=dict(name='Verilator', version=bundle['toolVersion']), seed=0,
                      startedAt=bundle['startedAt'], endedAt=bundle['endedAt'], provenance='real',
                      artifacts=[log_id, command_id], commandArtifactId=command_id,
                      inputs=dict(inputs, commandDigest=digest(command_bytes)),
                      results=[dict(patternId=vp, checkpointId=cp, artifactId=log_id,
                                    reason='Directed RTL smoke check', status='pass') for vp, cp, _ in checks])
        with TemporaryDirectory() as tmp:
            manifest = Path(tmp) / 'run.json'
            manifest.write_text(json.dumps(record), encoding='utf8')
            return evidence.import_manifest(model_loader.load(project), manifest, False)
    except Exception:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, required=True)
    print(json.dumps(run(parser.parse_args().project), ensure_ascii=False))
