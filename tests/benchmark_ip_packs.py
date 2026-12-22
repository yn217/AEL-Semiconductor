"""Measure SEC-006 generation/aggregation on a synthetic 2000-page composite IP fixture.

Synthetic data only; thresholds are not set until approved. UI response is not measured here.
"""
from pathlib import Path
import sys
import time
import tracemalloc

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ip_perspective_packs as ipp

PAGES, ELEMENTS_PER_PAGE = 2000, 50
COMMON = [f"PER-{i:03d}" for i in range(1, 31)]
packs = ipp.load_packs()
kinds = ["fifo", "dma", "axi", "cdc", "csr", "irq"]
scopes = [{"scopeId": f"S{i}", "ipKinds": kinds[i % 6:i % 6 + 2] or kinds[:1], "profiles": ["sync"], "status": "confirmed",
           "occurrences": [f"S{i}-{j}" for j in range(PAGES * ELEMENTS_PER_PAGE // 20)]} for i in range(20)]
tracemalloc.start()
t = time.perf_counter()
n = sum(1 for _ in ipp.iter_obligations(scopes, packs, COMMON))
gen = time.perf_counter() - t
t = time.perf_counter()
total = ipp.summarize(scopes, packs, COMMON, {})["totalObligations"]
agg = time.perf_counter() - t
peak = tracemalloc.get_traced_memory()[1]
assert n == total
print(f"elements={ipp.requirement_count(scopes)} obligations={n} generate_s={gen:.2f} aggregate_s={agg:.3f} "
      f"tracemalloc_peak_MiB={peak / 2**20:.1f} (python heap only; RSS not measured)")
