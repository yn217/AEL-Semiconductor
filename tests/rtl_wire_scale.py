"""Opt-in source-to-provider planning benchmark. No network calls."""
import argparse
import json
import platform
import sys
import tempfile
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import Source, version, open_source
from task_router import ProviderSpec, TaskRequest, TaskRouter, source_context_slices, prepare_rtl_task
from providers import _context


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mib', type=int, default=16)
    parser.add_argument('--slice-kib', type=int, default=256)
    parser.add_argument('--workbench-route', action='store_true',
                        help='exercise Workbench task preparation and Astra/Sol routing')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    if not 1 <= args.mib <= 1024 or not 1 <= args.slice_kib <= 1024:
        parser.error('--mib and --slice-kib must be 1..1024')
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'generated.sv'
        block = b'  assign result = value & mask; // "quoted" \\ path\n' * 1024
        with path.open('wb') as stream:
            for index in range(args.mib * 1024 * 1024 // len(block)):
                if args.workbench_route:
                    stream.write(f'module unit_{index}(input logic clk, output logic result);\n'.encode())
                    if index == 0:
                        stream.write(b'  wire rd_accept;\n')
                stream.write(block)
                if args.workbench_route:
                    stream.write(b'endmodule\n')
        start = perf_counter()
        source = open_source(path) if args.workbench_route else Source(path, version(path.stat()))
        indexed = perf_counter()
        if args.workbench_route:
            model = SimpleNamespace(sources={'ART-RTL': source}, sv_indexes={}, sv_unit_ranges={},
                records={'ART-RTL': dict(id='ART-RTL', kind='Artifact', artifactKind='rtl'),
                         'REQ-ONE': dict(kind='Requirement', title='rd_accept', statement='Check rd_accept')},
                config={'projectId': 'PROJECT'}, snapshot_id='snapshot', profile='default')
            from sv_adapter import parse
            model.sv_index = lambda artifact, cancel=None: parse(model.sources[artifact], cancel=cancel)
            task, context = prepare_rtl_task(model, 'ART-RTL', 'TASK-BENCH', ['REQ-ONE'],
                                             max_slice_bytes=args.slice_kib * 1024)
        else:
            context = source_context_slices('ART-RTL', source, max_slice_bytes=args.slice_kib * 1024)
            task = TaskRequest('TASK-BENCH', 'propose_rtl_links', 'PROJECT', 'snapshot',
                               'default', context.slices, preamble=b'{}')
        sliced = perf_counter()
        provider = ProviderSpec('ASTRA', 'benchmark', frozenset({task.kind}), 850000,
                                frozenset({'internal'}), is_local=True)
        providers = [provider]
        if args.workbench_route:
            providers.append(ProviderSpec('MODEL-B', 'benchmark', frozenset({task.kind}), 524288,
                                          frozenset({'internal'}), is_local=True))
        router = TaskRouter()
        plan = router.plan(task, providers)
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
            selected = next(p for p in providers if p.provider_id == assignment.provider_id)
            assert size < selected.max_input_bytes - router.envelope_reserve
        ranges = sorted((ref.start_byte, ref.end_byte) for a in plan.assignments for ref in a.slices)
        assert ranges and ranges[0][0] == 0 and ranges[-1][1] == source.stamp[2]
        assert all(left[1] == right[0] for left, right in zip(ranges, ranges[1:]))
        provider_bytes = {p.provider_id: sum(r.size_bytes for a in plan.assignments
                          if a.provider_id == p.provider_id for r in a.slices) for p in providers}
        verified = perf_counter()
        report = json.dumps(dict(python=platform.python_version(), os=platform.system(),
            sourceBytes=source.stamp[2], sliceKiB=args.slice_kib, slices=len(context.slices), assignments=len(plan.assignments),
            workbenchRoute=args.workbench_route, providerSourceBytes=provider_bytes,
            indexMs=round((indexed-start)*1000, 2), sliceMs=round((sliced-indexed)*1000, 2),
            planMs=round((planned-sliced)*1000, 2), verifyMs=round((verified-planned)*1000, 2),
            largestSerializedContextBytes=largest, scope='Synthetic source; no network or browser'), indent=2)
        if args.report:
            args.report.write_text(report + '\n', encoding='utf8')
        print(report)


if __name__ == '__main__':
    main()
