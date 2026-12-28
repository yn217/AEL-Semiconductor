"""Run the L2 directed RTL checks and emit a portable, source-bound test bundle.

Use stdout as the bundle file for viewer_l2_mshr_evidence.py. No project
records are modified by this command.
"""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from rtl.test_l2_mshr_rtl import MODULES, ROOT, RTL_DIR, run_smoke

TB = RTL_DIR.parent / "verif/l2_mshr_merge_boundaries_tb.sv"
ALLOC_TB = ROOT / "tests/l2_mshr_alloc_release_tb.sv"
SUITES = ((TB, "l2_mshr_merge_boundaries_tb", ("02", "03", "09")),
          (ALLOC_TB, "l2_mshr_alloc_release_tb", ("01", "07")))
EXPECTED = [(f"VP-MSHR-{n}", "CP-01", "PASS") for _, _, numbers in SUITES for n in numbers]


def source_hashes(root):
    paths = [*(f"rtl/{name}" for name in MODULES)]
    return {name: sha256((root / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for name in paths}


def testbench_hash(merge_tb):
    return sha256(b"".join(path.read_bytes().replace(b"\r\n", b"\n")
                           for path in (merge_tb, ALLOC_TB))).hexdigest()


def run_directed():
    now = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    hashes = source_hashes(RTL_DIR.parent)
    tb_hash = testbench_hash(TB)
    started = now()
    outputs, checks = [], []
    for tb, top, numbers in SUITES:
        with TemporaryDirectory() as workdir:
            code, output = run_smoke(workdir, tb=tb, top=top)
        found = re.findall(r"^CHECK (VP-MSHR-\d+) (CP-\d+) (PASS)$", output, re.M)
        if code or found != [(f"VP-MSHR-{n}", "CP-01", "PASS") for n in numbers]:
            raise RuntimeError("Directed RTL checks failed:\n" + output)
        outputs.append(output)
        checks += found
    ended = now()
    if hashes != source_hashes(RTL_DIR.parent) or tb_hash != testbench_hash(TB):
        raise RuntimeError("RTL or testbench sources changed during simulation")
    return dict(sourceHashes=hashes, testbenchHash=tb_hash,
                startedAt=started, endedAt=ended, checks=checks, output="\n".join(outputs),
                toolVersion=subprocess.check_output(["verilator", "--version"], text=True).strip())


if __name__ == "__main__":
    print(json.dumps(run_directed(), ensure_ascii=False))
