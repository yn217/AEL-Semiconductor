"""Opt-in cold lexer-context benchmark on synthetic RTL sources."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import platform
import re
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import Source, version


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--workload', choices=('comments', 'rtl'), default='comments')
    args = parser.parse_args()
    samples = {'lineScan': [], 'strideSkip': [], 'blockSkip': []}
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'comments.sv'
        with path.open('wb') as out:
            for _ in range(100):
                row = b'// padding\n' if args.workload == 'comments' else b'assign x = a / b; // example\n'
                out.write(row * 10000)
            out.write(b'/* open\nend */\nnext\n')
        stamp = version(path.stat())
        for _ in range(3):
            for mode in samples:
                source = Source(path, stamp)
                # Disable neutral-code skipping for the previous implementation.
                with ExitStack() as stack:
                    if mode != 'blockSkip':
                        stack.enter_context(patch('sv_lex_context.state_change_offset', return_value=0))
                    if mode == 'lineScan':
                        stack.enter_context(patch('sv_lex_context.COMMENT_ONLY_BLOCK', re.compile(rb'(?!)')))
                    if mode == 'strideSkip':
                        stack.enter_context(patch('source_index.SV_CONTEXT_LOOKAHEAD_BLOCKS', 1))
                    start = perf_counter()
                    result = source.sv_context(1_000_003)
                    samples[mode].append((perf_counter() - start) * 1000)
                if result != {'block': False, 'string': False}:
                    raise AssertionError(result)
    report = dict(scope='synthetic cold context lookup; source indexing excluded', workload=args.workload,
                  lines=1_000_003, platform=platform.platform(), python=platform.python_version(), rawMs=samples)
    output = json.dumps(report, indent=2)
    print(output)
    if args.report:
        args.report.write_text(output + '\n', encoding='utf8')


if __name__ == '__main__':
    main()
