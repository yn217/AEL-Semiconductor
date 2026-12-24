"""Compare full and specialized non-AI Trace schema validation on one JSON file."""
import argparse
import json
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader as loader


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path)
    args = parser.parse_args()
    data = json.loads(args.file.read_text(encoding='utf8'))
    rows = [r for r in data.get('records', [data]) if r.get('kind') == 'Trace'
            and r.get('origin') in ('manual', 'imported')]
    if not rows:
        parser.error('No non-AI traces')
    validators = [loader.validators()['Trace'], loader.non_ai_trace_validator()]
    if validators[1] is None:
        parser.error('Specialization unavailable for current schema')
    times = [[], []]
    for order in ((0, 1), (1, 0), (0, 1)):
        results = {}
        for index in order:
            start = perf_counter()
            results[index] = [validators[index].is_valid(row) for row in rows]
            times[index].append(round((perf_counter() - start) * 1000, 3))
        if results[0] != results[1]:
            raise ValueError('Validation results differ')
    print(json.dumps(dict(records=len(rows), fullMs=times[0], specializedMs=times[1],
                          valid=sum(results[0])), indent=2))


if __name__ == '__main__':
    main()
