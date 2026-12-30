"""Compare bounded relocation on nested suffixes with an optional Git baseline."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
import statistics
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import sael  # initializes checkout compatibility imports
from resolver import relocate_batch_from_baseline
from source_index import open_source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline-ref')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    implementations = {'current': relocate_batch_from_baseline}
    if args.baseline_ref:
        args.baseline_ref = subprocess.check_output(
            ['git', 'rev-parse', '--verify', args.baseline_ref + '^{commit}'], cwd=ROOT, text=True).strip()
        raw = subprocess.check_output(['git', 'show', args.baseline_ref + ':resolver.py'], cwd=ROOT)
        namespace = {'__name__': 'baseline_resolver'}
        exec(compile(raw, 'baseline_resolver.py', 'exec'), namespace)
        implementations['baseline'] = namespace['relocate_batch_from_baseline']
    with TemporaryDirectory() as folder:
        old, new = Path(folder) / 'old.md', Path(folder) / 'new.md'
        needles = ['a' * n for n in range(1, 257)] + ['absent']
        old.write_text('\n'.join(needles), encoding='utf8')
        new.write_text('a' * 50000 + '\nend', encoding='utf8')
        baseline, source = open_source(old), open_source(new)
        anchors = [(str(i), dict(locator=dict(type='range', textHash=sha256(s.encode()).hexdigest()),
                    snapshot=dict(contentHash=baseline.hash, span=dict(startLine=i+1, startColumn=1,
                                  endLine=i+1, endColumn=len(s)+1)))) for i, s in enumerate(needles)]
        times = {name: [] for name in implementations}
        expected = None
        for trial in range(3):
            order = list(implementations)
            if trial % 2:
                order.reverse()
            for name in order:
                start = perf_counter()
                result = implementations[name](source, anchors, baseline)
                times[name].append(round((perf_counter() - start) * 1000, 3))
                if expected is None:
                    expected = result
                assert result == expected and result['256']['status'] == 'missing'
                assert all(len(result[str(i)]['candidates']) == 16 for i in range(256))
    report = dict(scope='Synthetic nested suffix relocation; source indexing excluded',
                  python=platform.python_version(), os=platform.platform(), baselineRef=args.baseline_ref,
                  patterns=257, sourceCharacters=50004, milliseconds=times,
                  medianMs={name: statistics.median(values) for name, values in times.items()},
                  correctness='matched across implementations and bounded candidate counts')
    output = json.dumps(report, indent=2) + '\n'
    if args.report:
        args.report.write_text(output, encoding='utf8')
    print(output, end='')


if __name__ == '__main__':
    main()
