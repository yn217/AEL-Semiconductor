"""Record 30 cold and 30 warm Core-only loads of the sync_fifo fixture (docs/96 SCALE-D01/D02, SYS-96-04).

Browser endpoints of the three P0 goals are not measured here; they stay not_measured.
Reproduce: python -B tools/p0_core_evidence.py evidence/core/performance-scale-p0.json
"""
import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import sael  # initializes checkout compatibility imports
import model_loader
import performance_summary as ps
import serve

FINGERPRINTED = ("tools/p0_core_evidence.py", "performance_summary.py", "model_loader.py", "serve.py",
                 "src/sael/analysis/performance_summary.py", "src/sael/source/model_loader.py")
REPRODUCE = "python -B tools/p0_core_evidence.py <new-output.json>"


def provenance():
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    dirty = subprocess.run(["git", "status", "--porcelain", "--", *FINGERPRINTED], cwd=ROOT,
                           capture_output=True, text=True)
    return dict(commit=head.stdout.strip() if head.returncode == 0 else None,
                uncommittedSources=bool(dirty.stdout.strip()) if dirty.returncode == 0 else None,
                sourceSha256={p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in FINGERPRINTED},
                reproduce=REPRODUCE)


def fixture_digest(project):
    digest = hashlib.sha256()
    for path in sorted(p for p in project.rglob('*') if p.is_file()):
        digest.update(path.relative_to(project).as_posix().encode() + b'\0' + path.read_bytes() + b'\0')
    return 'sha256:' + digest.hexdigest()


def trial(call, expected_snapshot):
    start = perf_counter()
    model = call()
    elapsed = (perf_counter() - start) * 1000
    ok = not model.fatal and model.snapshot_id == expected_snapshot
    return dict(state='success', elapsedMs=round(elapsed, 3), correctness=ok), model


def run(report, count=ps.P0_REPEAT_COUNT):
    with TemporaryDirectory() as tmp:
        project = shutil.copytree(serve.PROJECT, Path(tmp) / 'project')
        digest = fixture_digest(project)
        reference = model_loader.load(project, full=True).snapshot_id
        cold, warm = [], []
        for _ in range(count):
            t, _ = trial(lambda: model_loader.load(project, full=True), reference)
            cold.append(dict(t, cacheMode='cold'))
        previous = model_loader.load(project, full=True)
        for _ in range(count):
            t, previous = trial(lambda: model_loader.load(project, previous=previous), reference)
            warm.append(dict(t, cacheMode='warm'))
    summary = ps.summarize_by_cache_mode(cold + warm, required_count=count)
    plan = ps.p0_measurement_plan(fixture_digest=digest)
    data = dict(
        schemaVersion=1, scope='core_only_no_browser', fixtureDigest=digest, plan=plan,
        environment=dict(python=platform.python_version(), platform=platform.platform()),
        provenance=provenance(),
        coreLoad=dict(summary=summary, rawTrials=cold + warm),
        p0Goals=[dict(operationId=o['operationId'], goalMs=o['goalMs'], verdict='not_measured',
                      reason='browser endpoints not measured; Core load is not the P0 operation')
                 for o in plan['operations']],
        reproduce='python -B tools/p0_core_evidence.py evidence/core/performance-scale-p0.json')
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', 'utf-8')
    return data


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('report', type=Path)
    args = parser.parse_args()
    result = run(args.report)
    print({m: s['verdict'] for m, s in result['coreLoad']['summary'].items()})
