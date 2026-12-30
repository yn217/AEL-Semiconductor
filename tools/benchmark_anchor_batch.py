"""Measure candidate-only batch relocation on generated local files."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import sael  # initializes checkout compatibility imports
from resolver import relocate_batch_from_baseline, relocate_from_baseline
from source_index import open_source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mib', type=int, default=8)
    parser.add_argument('--anchors', type=int, default=128)
    args = parser.parse_args()
    if not 1 <= args.mib <= 1024 or not 1 <= args.anchors <= 4096:
        parser.error('Expected 1–1024 MiB and 1–4096 anchors')
    with TemporaryDirectory() as folder:
        old, current = Path(folder) / 'old.sv', Path(folder) / 'current.sv'
        needles = [f'REQ_{i:04d}' for i in range(args.anchors)]
        old.write_text('\n'.join(needles) + '\n', encoding='utf8')
        with current.open('wb') as out:
            out.write(b'// inserted\n')
            block = b'x' * 1023 + b'\n'
            for _ in range(args.mib * 1024):
                out.write(block)
            out.write(old.read_bytes())
        baseline, source = open_source(old), open_source(current)
        anchors = [(str(i), dict(locator=dict(type='range', textHash=sha256(s.encode()).hexdigest()),
                    snapshot=dict(contentHash=baseline.hash, span=dict(startLine=i+1, startColumn=1,
                    endLine=i+1, endColumn=len(s)+1)))) for i, s in enumerate(needles)]
        start = perf_counter()
        result = relocate_batch_from_baseline(source, anchors, baseline)
        elapsed = perf_counter() - start
        assert all(item['status'] == 'candidate' for item in result.values())
        for key, anchor in anchors[:3]:
            assert result[key]['candidates'] == relocate_from_baseline(source, anchor, baseline)['candidates']
        print(f'{args.mib} MiB, {args.anchors} anchors: {elapsed:.3f}s (batch search only)')


if __name__ == '__main__':
    main()
