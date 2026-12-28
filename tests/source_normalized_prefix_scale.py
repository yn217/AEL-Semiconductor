"""Measure CRLF search-window boundary selection on a deterministic fixture."""
import hashlib
import json
import platform
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import LIMIT, normalized_prefix_end


def previous_prefix(text, limit):
    if len(text.replace('\r\n', '\n')) <= limit:
        return len(text)
    lo, hi = 0, min(len(text), limit + text.count('\r\n'))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if mid - text.count('\r\n', 0, mid) <= limit:
            lo = mid
        else:
            hi = mid - 1
    return lo - int(text[lo-1:lo+1] == '\r\n')


def main():
    fixture = '日本語\r\n' * 600000
    expected = previous_prefix(fixture, LIMIT)
    results = {}
    for name, fn in [('previous', previous_prefix), ('bounded', normalized_prefix_end)]:
        samples = []
        for _ in range(30):
            start = time.perf_counter()
            actual = fn(fixture, LIMIT)
            samples.append((time.perf_counter() - start) * 1000)
            assert actual == expected
        samples.sort()
        results[name] = dict(p50=statistics.median(samples), p95=samples[28], maximum=samples[-1])
    print(json.dumps(dict(platform=platform.platform(), python=platform.python_version(),
                          fixtureSha256=hashlib.sha256(fixture.encode()).hexdigest(),
                          samples=30, milliseconds=results), indent=2))


if __name__ == '__main__':
    main()
