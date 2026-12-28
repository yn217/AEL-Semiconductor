"""Derive FIFO decision rows from the written specification without reading RTL.

This mechanical cross-check cannot establish independent human approval.
"""
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / 'examples/sync_fifo/specs/fifo.md'
ORACLE = ROOT / 'tests/contracts/fifo-decision-oracle.json'
LEVELS = {'0': 0, '1..DEPTH-1': 4, 'DEPTH': 8}
INPUT_FIELDS = ('rst_n', 'pre_occupancy', 'wr_en', 'rd_en')
OUTPUT_FIELDS = ('wr_accept', 'rd_accept', 'post_occupancy', 'post_rd_valid')


def specification_cases(text):
    """Read the default-depth decision table and retain its source line numbers."""
    lines = text.splitlines()
    start = [i for i, line in enumerate(lines) if line.startswith('### REQ-FIFO-007 ')]
    if len(start) != 1:
        raise ValueError('Expected one REQ-FIFO-007 section')
    table = {}
    for index in range(start[0] + 1, len(lines)):
        line = lines[index].strip()
        if line.startswith('### ') or line.startswith('<!--'):
            break
        if not line.startswith('|'):
            continue
        cells = [cell.strip() for cell in line.strip('|').split('|')]
        if cells[0] == 'pre occupancy' or all(set(cell) <= {'-', ':'} for cell in cells):
            continue
        if len(cells) != 6 or cells[0] not in LEVELS or any(c not in ('0', '1') for c in cells[1:5]):
            raise ValueError('Unsupported specification table row at line ' + str(index + 1))
        pre = LEVELS[cells[0]]
        post_rules = {'0': 0, '1': 1, 'unchanged': pre, 'pre-1': pre - 1,
                      'pre+1': pre + 1, 'DEPTH': 8, 'DEPTH-1': 7}
        if cells[5] not in post_rules:
            raise ValueError('Unsupported occupancy rule at line ' + str(index + 1))
        key = (1, pre, int(cells[1]), int(cells[2]))
        if key in table:
            raise ValueError('Duplicate specification row at line ' + str(index + 1))
        table[key] = (dict(wr_accept=int(cells[3]), rd_accept=int(cells[4]),
                           post_occupancy=post_rules[cells[5]], post_rd_valid=int(cells[4])), index + 1)
    if len(table) != 12:
        raise ValueError('Expected twelve reset-released specification rows')
    # These rules are stated in prose. Stop for review if their wording changes.
    prose = {'reset': 'reset中wr_accept/rd_accept=0',
             'reset_state': 'rst_n=0のedgeでoccupancy、read/write pointer、rd_valid、rd_dataを0へ初期化',
             'read_valid': 'post[n]でrd_valid=1', 'no_read_valid': 'read非受理時はpost[n]でrd_valid=0'}
    refs = {}
    for name, phrase in prose.items():
        matches = [i + 1 for i, line in enumerate(lines) if phrase in line]
        if len(matches) != 1:
            raise ValueError('Review changed specification prose: ' + name)
        refs[name] = matches[0]
    for pre in (0, 4, 8):
        for wr in (0, 1):
            for rd in (0, 1):
                table[(0, pre, wr, rd)] = (dict(wr_accept=0, rd_accept=0, post_occupancy=0,
                                                post_rd_valid=0), refs['reset_state'])
    return table, refs


def audit(spec=SPEC, oracle=ORACLE):
    """Compare every fixed oracle row with a derivation using only the spec."""
    spec_bytes, oracle_bytes = spec.read_bytes(), oracle.read_bytes()
    cases, prose_refs = specification_cases(spec_bytes.decode('utf8'))
    document = json.loads(oracle_bytes)
    if document['profile'] != 'default':
        raise ValueError('Only the default FIFO profile is covered')
    seen, ids, results = set(), set(), []
    for row in document['rows']:
        if (set(row['input']) != set(INPUT_FIELDS) or set(row['expected']) != set(OUTPUT_FIELDS)
                or any(type(value) is not int for value in (*row['input'].values(), *row['expected'].values()))):
            raise ValueError('Invalid oracle fields: ' + str(row['id']))
        key = tuple(row['input'][field] for field in INPUT_FIELDS)
        if key not in cases or key in seen or row['id'] in ids:
            raise ValueError('Unexpected or duplicate oracle row: ' + str(row['id']))
        seen.add(key)
        ids.add(row['id'])
        derived, line = cases[key]
        refs = ['REQ-FIFO-004', 'REQ-FIFO-007', 'REQ-FIFO-008'] if key[0] else ['REQ-FIFO-005']
        passed = row['expected'] == derived and row.get('requirementRefs') == refs
        results.append(dict(id=row['id'], specLine=line, derived=derived, expected=row['expected'],
                            requirementRefs=refs, passed=passed))
    if seen != cases.keys():
        raise ValueError('Oracle does not cover the complete specification table')
    return dict(method='written_specification_table_and_prose', passed=all(r['passed'] for r in results),
                humanReview='unverified', specSha256=sha256(spec_bytes).hexdigest(),
                oracleSha256=sha256(oracle_bytes).hexdigest(), proseLines=prose_refs, rows=results)


if __name__ == '__main__':
    result = audit()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result['passed'] else 1)
