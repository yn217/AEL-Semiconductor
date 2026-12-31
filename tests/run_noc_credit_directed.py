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


def source_hashes(root):
    paths = [*(f'rtl/{name}' for name in MODULES), 'verif/noc_credit_smoke_tb.sv']
    return {p: sha256((root / p).read_bytes().replace(b'\r\n', b'\n')).hexdigest() for p in paths}


def run_directed():
    now = lambda: datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
    before = source_hashes(RTL_DIR.parent)
    started = now()
    with TemporaryDirectory() as workdir:
        code, output = run_smoke(workdir)
    checks = smoke_checks(output, code)
    if before != source_hashes(RTL_DIR.parent):
        raise ValueError('NoC sources changed during execution')
    version = subprocess.check_output(['verilator', '--version'], text=True).strip()
    return dict(sourceHashes=before, checks=checks, output=output, returncode=code,
                startedAt=started, endedAt=now(), toolVersion=version)


if __name__ == '__main__':
    print(json.dumps(run_directed(), ensure_ascii=False))
