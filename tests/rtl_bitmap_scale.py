"""Compare the keyed and streaming RTL posting builders on synthetic input.

On Windows, set PYTHONPATH to . and src, then run this file with Python.
"""
import argparse
import hashlib
import json
import time
import tracemalloc

from sael.analysis.rtl_candidate_search import POSTING_BITS, RtlCandidateIndex


def keyed_reference(entries):
    items = {key: item for _, rows in entries for key, item in rows}
    keys = sorted(items)
    ordered = [items[key] for key in keys]
    ordinal = {key: i for i, key in enumerate(keys)}
    postings, modules = {}, {}
    for symbol, rows in entries:
        blocks = {}
        for key, item in rows:
            block, bit = divmod(ordinal[key], POSTING_BITS)
            blocks[block] = blocks.get(block, 0) | (1 << bit)
            module = item['symbol'].split('.', 1)[0]
            mask = modules.setdefault(module, {})
            mask[block] = mask.get(block, 0) | (1 << bit)
        postings[symbol] = blocks
    return ordered, postings, modules


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--symbols', type=int, default=1500)
    parser.add_argument('--rows', type=int, default=200)
    args = parser.parse_args()
    if args.symbols < 1 or args.rows < 1:
        parser.error('symbols and rows must be positive')
    entries = [(f's{i}', [((j * args.symbols + i, j * args.symbols + i + 1, 'read'),
                           dict(symbol=f'm.q{i}')) for j in range(args.rows)]) for i in range(args.symbols)]
    reports, reference = {}, None
    for name, build in [('keyed', keyed_reference), ('stream', RtlCandidateIndex._build_bitmap_stream)]:
        tracemalloc.start()
        start = time.perf_counter()
        result = build(entries)
        elapsed = time.perf_counter() - start
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        if reference is None:
            reference = result
        elif result != reference:
            raise AssertionError('bitmap results differ')
        reports[name] = dict(seconds=round(elapsed, 3), peakBytes=peak)
        del result
    print(json.dumps(dict(symbols=args.symbols, rows=args.rows, resultsEqual=True, measurements=reports)))


if __name__ == '__main__':
    main()
