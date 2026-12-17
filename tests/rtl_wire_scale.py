"""Opt-in source-to-provider planning benchmark. No network calls."""
import argparse
import json
import platform
import sys
import tempfile
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import Source, version
from task_router import ProviderSpec, TaskRequest, TaskRouter, source_context_slices
from providers import _context


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mib', type=int, default=16)
    parser.add_argument('--slice-kib', type=int, default=256)
    args = parser.parse_args()
    if not 1 <= args.mib <= 1024 or not 1 <= args.slice_kib <= 1024:
        parser.error('--mib and --slice-kib must be 1..1024')
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'generated.sv'
        block = b'  assign result = value & mask; // "quoted" \\ path\n' * 1024
        with path.open('wb') as stream:
            for _ in range(args.mib * 1024 * 1024 // len(block)):
                stream.write(block)
        start = perf_counter()
        source = Source(path, version(path.stat()))
        indexed = perf_counter()
        context = source_context_slices('ART-RTL', source, max_slice_bytes=args.slice_kib * 1024)
        sliced = perf_counter()
        task = TaskRequest('TASK-BENCH', 'propose_rtl_links', 'PROJECT', 'snapshot',
                           'default', context.slices, preamble=b'{}')
        provider = ProviderSpec('ASTRA', 'benchmark', frozenset({task.kind}), 850000,
                                frozenset({'internal'}), is_local=True)
        router = TaskRouter()
        plan = router.plan(task, [provider])
        planned = perf_counter()
        assert context.complete and plan.status == 'queued'
        def read_range(ref):
            with path.open('rb') as stream:
                stream.seek(ref.start_byte)
                return stream.read(ref.size_bytes)
        largest = 0
        for assignment in plan.assignments:
            materialized = router.materialize(task, plan, assignment, read_range)
            size = len(json.dumps(_context(task, materialized), ensure_ascii=False).encode('utf8'))
            largest = max(largest, size)
            assert size < provider.max_input_bytes - router.envelope_reserve
        verified = perf_counter()
        print(json.dumps(dict(python=platform.python_version(), os=platform.system(),
            sourceBytes=source.stamp[2], sliceKiB=args.slice_kib, slices=len(context.slices), assignments=len(plan.assignments),
            indexMs=round((indexed-start)*1000, 2), sliceMs=round((sliced-indexed)*1000, 2),
            planMs=round((planned-sliced)*1000, 2), verifyMs=round((verified-planned)*1000, 2),
            largestSerializedContextBytes=largest, scope='Synthetic source; no network or browser'), indent=2))


if __name__ == '__main__':
    main()
