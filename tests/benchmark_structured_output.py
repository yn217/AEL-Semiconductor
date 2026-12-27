"""SEC-013 synthetic stream validation with independently injected faults."""
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai_structured_output as contract
from benchmark_task_planner import peak_rss_bytes
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[1] / "tests"))
from unit.test_ai_structured_output import IDENT, manifest, rec


def run(pages):
    n = pages * 5
    expected = manifest(n)
    lines = [json.dumps(dict(type="header", **IDENT))]
    dropped = duplicates = 0
    for i in range(1, n + 1):
        if i % 50 == 0:
            dropped += 1
            continue
        line = json.dumps(rec(i), ensure_ascii=False)
        lines.append(line)
        if i % 70 == 0:
            lines.append(line)
            duplicates += 1
    # Missing trailer and broken final record exercise partial acceptance.
    lines.append('{"type":')
    raw = ("\n".join(lines) + "\n").encode()
    start = time.perf_counter()
    result = contract.ingest(raw, expected)
    seconds = time.perf_counter() - start
    assert len(result["accepted"]) == n - dropped
    assert len(result["missing"]) == dropped
    assert not result["streamComplete"]
    assert sum(d["code"] == "IDEMPOTENT_RESEND" for d in result["diagnostics"]) == duplicates
    rss = peak_rss_bytes()
    print(f"pages={pages} obligations={n} accepted={n-dropped} missing={dropped} "
          f"duplicates={duplicates} quarantined={len(result['quarantined'])} seconds={seconds:.2f} "
          f"peak_rss_MiB={'n/a' if rss is None else f'{rss / 2**20:.1f}'} oracle_match=True", flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        run(int(sys.argv[1]))
    else:
        for n in (500, 1000, 2000):
            subprocess.run([sys.executable, __file__, str(n)], check=True)
