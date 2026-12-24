"""Measure cold and warm preview configuration initialization in fresh processes."""
import argparse
import json
from pathlib import Path
import platform
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def worker(mode, project):
    from model_loader import Model
    from source_preview import PreviewProject
    create = (lambda: Model(project, None, False)) if mode == 'full' else (lambda: PreviewProject(project))
    started = time.perf_counter()
    create()
    cold = (time.perf_counter() - started) * 1000
    started = time.perf_counter()
    for _ in range(100):
        create()
    return dict(coldMs=cold, warmMeanMs=(time.perf_counter() - started) * 10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=ROOT / 'examples/sync_fifo')
    parser.add_argument('--runs', type=int, choices=range(1, 11), default=3)
    parser.add_argument('--worker', choices=('full', 'preview'), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(worker(args.worker, args.project)))
        return
    results = {}
    for mode in ('full', 'preview'):
        results[mode] = [json.loads(subprocess.check_output(
            [sys.executable, '-B', __file__, '--project', str(args.project), '--worker', mode], text=True))
            for _ in range(args.runs)]
    print(json.dumps(dict(platform=platform.platform(), python=platform.python_version(),
                          warmIterations=100, results=results), indent=2))


if __name__ == '__main__':
    main()
