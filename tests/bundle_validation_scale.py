"""Opt-in comparison of serial and windowed bundle schema validation."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
import json
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader


def run(count, workers):
    if count < 1 or count > 10000 or workers < 1:
        raise ValueError("count must be 1–10000 and workers must be positive")
    template = json.loads((ROOT / "examples/sync_fifo/.sael/anchors/ANC-SPEC-003-A.json")
                          .read_text(encoding="utf8"))
    members = [dict(template, id=f"ANC-BENCH-{i:06d}") for i in range(count)]

    def serial(pool):
        from concurrent.futures.process import BrokenProcessPool
        for position in range(0, len(members), 128):
            chunk = members[position:position + 128]
            try:
                if len(chunk) == 128:
                    pool.submit(model_loader.validate_bundle_chunk, chunk, position).result()
                else:
                    model_loader.validate_bundle_chunk(chunk, position)
            except BrokenProcessPool:
                model_loader.validate_bundle_chunk(chunk, position)

    results = {}
    for name, validate in (("serial", serial), ("windowed", lambda pool:
                            model_loader.validate_bundle_members(members, pool, lambda: None))):
        # Separate pools include startup and avoid cross-run schema caches.
        start = perf_counter()
        with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
            validate(pool)
        results[name + "Ms"] = (perf_counter() - start) * 1000
    return dict(records=count, workers=workers, **results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=int, default=2048)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    print(json.dumps(run(args.records, args.workers), indent=2))
