"""Run NoC smoke RTL and emit source-bound JSON. Requires Verilator."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rtl.test_noc_credit_rtl import MODULES, RTL_DIR, TB, run_smoke
from sael.verification.noc_credit_workbench import smoke_checks

BOUNDARIES = {
    'noc_credit_packet_lock_tb': 'PASS packet lock and credit boundary',
    'noc_credit_counter_boundary_tb': 'PASS counter boundary',
    'noc_credit_reset_boundary_tb': 'PASS reset packet discard and credit restoration',
}


def boundary_hashes():
    return {name: sha256((ROOT / 'tests' / (name + '.sv')).read_bytes().replace(b'\r\n', b'\n')).hexdigest()
            for name in BOUNDARIES}


def validate_boundaries(bundle):
    if bundle.get('boundaryHashes') != boundary_hashes():
        raise ValueError('NoC boundary testbench identity mismatch')
    results = bundle.get('boundaryResults')
    if not isinstance(results, dict) or set(results) != set(BOUNDARIES):
        raise ValueError('Incomplete NoC boundary results')
    for name, marker in BOUNDARIES.items():
        result = results[name]
        if (not isinstance(result, dict) or result.get('returncode') != 0
                or not isinstance(result.get('output'), str) or marker not in result['output'].splitlines()):
            raise ValueError('NoC boundary failed: ' + name)


def source_hashes(root):
    paths = [*(f'rtl/{name}' for name in MODULES), 'verif/noc_credit_smoke_tb.sv']
    return {p: sha256((root / p).read_bytes().replace(b'\r\n', b'\n')).hexdigest() for p in paths}


def run_directed():
    now = lambda: datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
    before = source_hashes(RTL_DIR.parent)
    boundary_before = boundary_hashes()
    started = now()
    with TemporaryDirectory() as workdir:
        code, output = run_smoke(workdir)
    checks = smoke_checks(output, code)
    boundaries = {}
    for name in BOUNDARIES:
        with TemporaryDirectory() as workdir:
            status, log = run_smoke(workdir, tb=ROOT / 'tests' / (name + '.sv'), top=name)
        boundaries[name] = dict(returncode=status, output=log)
    if before != source_hashes(RTL_DIR.parent) or boundary_before != boundary_hashes():
        raise ValueError('NoC sources changed during execution')
    version = subprocess.check_output(['verilator', '--version'], text=True).strip()
    bundle = dict(sourceHashes=before, checks=checks, output=output, returncode=code,
                  boundaryHashes=boundary_before, boundaryResults=boundaries,
                  startedAt=started, endedAt=now(), toolVersion=version)
    validate_boundaries(bundle)
    return bundle


if __name__ == '__main__':
    print(json.dumps(run_directed(), ensure_ascii=False))
