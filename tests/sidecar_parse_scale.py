"""Compare JSON sidecar parsing with the previous canonicalization path."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import statistics
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader as model


def previous(raw, path):
    obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=model.unique)
    if not isinstance(obj, dict):
        raise ValueError("expected one object")
    model.digest(obj)
    return obj


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--files", type=int, default=40)
    parser.add_argument("--samples", type=int, default=3)
    args = parser.parse_args()
    if args.files < 1 or args.samples < 1:
        parser.error("files and samples must be positive")
    paths = sorted(args.directory.glob("*.json"))[:args.files]
    if not paths:
        parser.error("no JSON files found")
    data = [(path.read_bytes(), path) for path in paths]
    digest = hashlib.sha256()
    for raw, path in data:
        digest.update(hashlib.sha256(raw).digest())
        if previous(raw, path) != model.parse_object(raw, path):
            raise ValueError("Parser results differ")
    timings = {"previous": [], "current": []}
    methods = [("previous", previous), ("current", model.parse_object)]
    for sample in range(args.samples):
        for name, parse in methods if sample % 2 == 0 else reversed(methods):
            start = perf_counter()
            for raw, path in data:
                parse(raw, path)
            timings[name].append((perf_counter() - start) * 1000)
    print(json.dumps({"scope": "In-memory JSON sidecar parsing only",
                      "python": platform.python_version(), "os": platform.platform(),
                      "files": len(data), "bytes": sum(len(raw) for raw, _ in data),
                      "inputDigest": digest.hexdigest(), "rawMs": timings,
                      "medianMs": {k: statistics.median(v) for k, v in timings.items()}},
                     indent=2))


if __name__ == "__main__":
    main()
