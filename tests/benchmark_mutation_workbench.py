"""Synthetic mutation queue throughput. Repeated patches are marked duplicates."""
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mutation_workbench as wb
from benchmark_formal_workbench import rss_bytes

case = dict(seriesId="synthetic", partition="DEV", objects=[dict(id="R1")])
nodes = [dict(id="n", kind="boundary", fields=dict(value=16),
              spans=dict(value=dict(start=6, end=8, text="16")))]
for count in (100, 1000, 10000):
    with tempfile.TemporaryDirectory() as tmp, patch.object(wb, "source", return_value=(case, "limit 16")):
        call = lambda op, **p: wb.action(Path(tmp), op, "author", "benchmark", p)
        plan = dict(draftId="fixture", caseId="case", operators=["MUT-023"], nodes=nodes, count=count)
        pv = call("mutation-plan", **plan)
        pid = call("mutation-plan", **plan, previewDigest=pv["previewDigest"])["planId"]
        start = time.perf_counter()
        while call("mutation-step", planId=pid)["cursor"] < count:
            pass
        elapsed = time.perf_counter() - start
        print(f"{count} candidates: {elapsed:.3f}s, RSS {rss_bytes()/1024**2:.1f} MiB")
