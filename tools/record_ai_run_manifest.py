"""Record the AI quality run manifest (REM-045, docs/88 7.3). Writes tests/contracts/ai-run-manifest.json."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import sael  # initializes checkout compatibility imports
import ai_quality_regression as q

REPRO = 'python tools/record_ai_run_manifest.py'
OUT = ROOT / 'tests' / 'contracts' / 'ai-run-manifest.json'


def head_commit():
    out = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=str(ROOT), capture_output=True, text=True, check=True)
    return out.stdout.strip()


def main():
    cases = []
    digest = hashlib.sha256(json.dumps(cases, sort_keys=True).encode('utf-8')).hexdigest()
    run = dict(
        id='REM-045-scorer-no-gold-run',
        targetVersion='commit ' + head_commit(),
        inputDigest=digest,
        modelVersion='none: deterministic scorer, no AI model invoked',
        promptVersion='none: no prompt used',
        reproCommand=REPRO,
        unsupportedScope=['no AI model run', 'no fixed gold set with independent labels',
                          'no measured miss or false-positive rate', 'no independent acceptance'],
        artifactKind='reference_implementation',
        metrics=q.measure_candidates(cases),
    )
    q.save_measurement_manifest(OUT, [run])
    print('wrote', OUT)


if __name__ == '__main__':
    main()
