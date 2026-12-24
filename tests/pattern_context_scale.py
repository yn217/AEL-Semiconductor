"""Measure snapshot lookup reuse for independent verification-pattern tasks."""
import argparse
import json
from pathlib import Path
import platform
import sys
from time import perf_counter
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from task_router import prepare_pattern_task
from workbench_scale import summarize


def run(count, samples):
    if not 1 <= samples <= count:
        raise ValueError('samples must be between 1 and count')
    requirements = {f'REQ-{i}': dict(kind='Requirement', title='Requirement', statement='Check',
        applicability={'profiles': ['default']}, acceptance=[{'id': 'AC'}], sourceAnchors=[])
        for i in range(count)}
    obligations = [dict(id=f'OB-{i}', requirementId=f'REQ-{i}', acceptanceId='AC',
        profileId='default', applicability='applicable', viewpoint='FUNC', condition='Check')
        for i in range(count)]
    patterns = [dict(id=f'VP-{i}', title='Pattern', profiles=['default'], requirements=[f'REQ-{i}'])
                for i in range(count)]
    model = SimpleNamespace(config={'projectId': 'BENCH'}, snapshot_id='snapshot', profile='default',
        records=requirements, by_kind={'VerificationObligation': obligations, 'VerificationPattern': patterns})
    times = []
    for i in range(samples):
        start = perf_counter()
        _, ranges = prepare_pattern_task(model, f'TASK-{i}', [f'REQ-{i}'])
        times.append((perf_counter() - start) * 1000)
        context = json.loads(next(iter(ranges.values())))
        assert context['existingPatterns'][0]['id'] == f'VP-{i}'
        assert context['requirements'][0]['obligations'][0]['obligationId'] == f'OB-{i}'
    return dict(platform=platform.platform(), python=platform.python_version(), recordsPerKind=count,
                firstPlanMs=times[0], subsequentPlansMs=summarize(times[1:]) if samples > 1 else None,
                scope='Synthetic planning only; excludes model loading, HTTP and provider execution')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--count', type=int, default=10000)
    parser.add_argument('--samples', type=int, default=30)
    args = parser.parse_args()
    print(json.dumps(run(args.count, args.samples), indent=2))
