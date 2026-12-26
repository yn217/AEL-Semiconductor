"""Synthetic offline SEC-029 scoring benchmark."""
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import evaluation_workbench as ev
from benchmark_formal_workbench import rss_bytes


def run(pages):
    n = pages * 17
    gold = dict(atoms=[dict(id=f"g{i}", documentId=f"d{i//17}", features={"action": i}, evidence=[str(i)])
                       for i in range(n)])
    run = dict(predictions=[dict(id=f"p{i}", features={"action": i}, evidence=[str(i)]) for i in range(n)])
    alignment = dict(groups=[dict(goldIds=[f"g{i}"], predictionIds=[f"p{i}"], verdict="FULL",
                                  evidence=[str(i)]) for i in range(n)])
    start = time.perf_counter()
    result = ev.score(gold, run, alignment)
    print(f"{pages} pages / {n} atoms: {time.perf_counter()-start:.3f}s, "
          f"RSS {rss_bytes()/1024**2:.1f} MiB, recall {result['metrics']['EVAL-001']['value']:.3f}")


if __name__ == "__main__":
    for pages in (500, 1000, 2000):
        run(pages)
