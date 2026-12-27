"""Compare two actual elaboration.py CLI results for ELAB-D10.

Usage: python tests/compare_elaboration_runs.py windows.json linux.json --width-fixture
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import elaboration


def width_fixture(result):
    rows = result.get('items') or []
    by_path = {row.get('path'): row for row in rows}
    if len(by_path) != len(rows) or set(by_path) != {'top', 'top.u8', 'top.u16'}:
        return False
    leaves = [by_path['top.u8'], by_path['top.u16']]
    if not leaves[0].get('definitionRef') or leaves[0]['definitionRef'] != leaves[1].get('definitionRef'):
        return False
    return all(row.get('module') == 'width_leaf' and row.get('parent') == 'top'
               and row.get('parameters', {}).get('WIDTH') == str(width)
               and {p.get('name'): (p.get('width') or {}).get('resolved') for p in row.get('ports', [])}
               == {'a': width, 'y': width} for row, width in zip(leaves, (8, 16)))


def compare(left, right, check_width_fixture=False):
    runs = [left, right]
    platforms = [str(r.get('platform') or '') for r in runs]
    families = {p.split('-', 1)[0] for p in platforms}
    versions = [r.get('parserVersion') for r in runs]
    inputs = [(r.get('executionEvidence') or {}).get('inputDigest') for r in runs]
    digests = [elaboration.normalized_digest(r) for r in runs]
    checks = dict(
        supportedPlatforms=families == {'Windows', 'Linux'},
        successful=all(r.get('status') == 'elaborated' and not r.get('truncated') for r in runs),
        sameParser=bool(versions[0]) and versions[0] == versions[1],
        sameInput=bool(inputs[0]) and inputs[0] == inputs[1],
        verifiedDigests=all(r.get('normalizedDigest') == d for r, d in zip(runs, digests)),
        sameResult=digests[0] == digests[1],
    )
    if check_width_fixture:
        checks['widthFixture'] = all(width_fixture(r) for r in runs)
    return dict(passed=all(checks.values()), checks=checks, platforms=platforms,
                parserVersions=versions, inputDigests=inputs, normalizedDigests=digests)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('left', type=Path)
    parser.add_argument('right', type=Path)
    parser.add_argument('--width-fixture', action='store_true', help='verify the width_instances.sv instance contract')
    args = parser.parse_args()
    result = compare(*(json.loads(p.read_text(encoding='utf-8-sig')) for p in (args.left, args.right)),
                     check_width_fixture=args.width_fixture)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
