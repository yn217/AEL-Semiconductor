"""Opt-in cold Markdown fence lookup benchmark; source indexing is excluded."""
import json
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import LexStateCache, open_source


def run(lines=1_000_000, repeats=3):
    if lines < 512 or not 1 <= repeats <= 30:
        raise ValueError('invalid benchmark size')
    pattern = re.compile(rb'^ {0,3}(`{3,}|~{3,})([^\r\n]*)')
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'spec.md'
        with path.open('wb') as stream:
            stream.write(b'```sv\n')
            block = b'ordinary specification text\n' * 4096
            for _ in range((lines - 1) // 4096):
                stream.write(block)
            stream.write(b'ordinary specification text\n' * ((lines - 1) % 4096))
        source = open_source(path)

        def line_scan():
            state = None
            with path.open('rb') as stream:
                for _ in range(lines - 1):
                    match = pattern.match(stream.readline())
                    if match:
                        marker, tail = match.groups()
                        char, count = chr(marker[0]), len(marker)
                        if state is None:
                            state = [char, count]
                        elif char == state[0] and count >= state[1] and not tail.strip():
                            state = None
            return state

        timings = {'lineScanMs': [], 'blockScanMs': []}
        for i in range(repeats):
            for name in (list(timings) if i % 2 == 0 else list(reversed(timings))):
                source._fence_states = LexStateCache(None)
                start = perf_counter()
                result = line_scan() if name == 'lineScanMs' else source.markdown_fence(lines)
                timings[name].append(round((perf_counter() - start) * 1000, 2))
                if result != ['`', 3]:
                    raise AssertionError(result)
        return dict(lines=lines, repeats=repeats, scope='cold fence lookup; indexing excluded', **timings)


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
