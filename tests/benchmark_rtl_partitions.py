"""Measure cold and persisted RTL planning on an isolated generated source."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import source_index
import task_router


def run(modules, assignments, comments=False, expressions=False, verify=False):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        cache = root / 'cache'
        cache.mkdir()
        path = root / 'generated.sv'
        with path.open('wb') as stream:
            for module in range(modules):
                stream.write(f'module m{module}(input logic clk);\n'.encode())
                for index in range(assignments):
                    suffix = ' // generated connection' if comments else ''
                    expression = '(clk / 2) & fn(enable)' if expressions else 'clk & enable'
                    stream.write(f'  assign signal_{index:04d} = {expression};{suffix}\n'.encode())
                stream.write(b'endmodule\n')
        timings, results = {}, []
        with patch.object(source_index, 'cache_dir', return_value=cache):
            for label in ('cold', 'persisted'):
                start = perf_counter()
                source = source_index.Source(path, source_index.version(path.stat()))
                timings[label + 'SourceSeconds'] = perf_counter() - start
                model = SimpleNamespace(root=root, config={'projectId':'IP-BENCH'}, snapshot_id='bench',
                    profile='default', sources={'ART-RTL':source}, sv_indexes={}, sv_unit_ranges={}, records={
                    'ART-RTL':dict(id='ART-RTL', kind='Artifact', artifactKind='rtl'),
                    'REQ-ONE':dict(kind='Requirement', title='Check', statement='Check behavior',
                                   applicability=dict(profiles=['default']))})
                start = perf_counter()
                task, _ = task_router.prepare_rtl_task(model, 'ART-RTL', 'TASK-BENCH', ['REQ-ONE'])
                timings[label + 'PlanSeconds'] = perf_counter() - start
                providers = [task_router.ProviderSpec(name, name, frozenset({task.kind}), budget,
                    frozenset({'internal'}), is_local=True) for name, budget in
                    (('ASTRA', 850000), ('MODEL-B', 524288))]
                router = task_router.TaskRouter()
                start = perf_counter()
                plan = router.plan(task, providers)
                timings[label + 'RouteSeconds'] = perf_counter() - start
                assert plan.status == 'queued'
                assert tuple(ref for batch in plan.assignments for ref in batch.slices) == task.slices
                if source.stamp[2] + len(task.preamble) > router.large_context_threshold:
                    assert all(batch.provider_id == 'ASTRA' for batch in plan.assignments)
                if verify:
                    start = perf_counter()
                    with path.open('rb') as stream:
                        def read_range(ref):
                            source.check(stream)
                            stream.seek(ref.start_byte)
                            payload = stream.read(ref.size_bytes)
                            source.check(stream)
                            return payload
                        for batch in plan.assignments:
                            router.materialize(task, plan, batch, read_range)
                    timings[label + 'VerifySeconds'] = perf_counter() - start
                timings[label + 'Assignments'] = len(plan.assignments)
                timings[label + 'Providers'] = sorted({batch.provider_id for batch in plan.assignments})
                results.append(task.slices)
        assert results[0] == results[1]
        return dict(sourceBytes=path.stat().st_size, modules=modules, slices=len(results[0]), **timings)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--modules', type=int, default=3000)
    parser.add_argument('--assignments', type=int, default=80)
    parser.add_argument('--comments', action='store_true')
    parser.add_argument('--expressions', action='store_true')
    parser.add_argument('--verify', action='store_true', help='also read and verify every assigned range')
    args = parser.parse_args()
    if args.modules < 1 or args.assignments < 1:
        parser.error('modules and assignments must be positive')
    print(json.dumps(run(args.modules, args.assignments, args.comments, args.expressions, args.verify), indent=2))
