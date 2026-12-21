"""Re-derive the 24 FIFO decision rows from fifo.md and compare with the oracle.

This is a mechanical cross-check, not the human independent review that REM-021 requires.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = (ROOT / 'examples/sync_fifo/specs/fifo.md').read_text(encoding='utf-8')
ORACLE = json.loads((ROOT / 'tests/contracts/fifo-decision-oracle.json').read_text(encoding='utf-8'))
DEPTH = 8
STATES = {'empty': 0, 'middle': 4, 'full': DEPTH}


def spec_table():
    """Parse the REQ-FIFO-007 table: (class, wr, rd) -> (wr_acc, rd_acc, post rule)."""
    section = SPEC.split('### REQ-FIFO-007')[1].split('### REQ-FIFO-006')[0]
    table = {}
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if len(cells) != 6 or cells[1] not in ('0', '1'):
            continue
        cls = {'0': 'empty', '1..DEPTH-1': 'middle', 'DEPTH': 'full'}[cells[0]]
        table[(cls, int(cells[1]), int(cells[2]))] = (int(cells[3]), int(cells[4]), cells[5])
    return table


def post_occupancy(rule, pre):
    if rule == 'unchanged':
        return pre
    if rule == 'pre-1':
        return pre - 1
    if rule == 'pre+1':
        return pre + 1
    if rule == 'DEPTH-1':
        return DEPTH - 1
    if rule == 'DEPTH':
        return DEPTH
    return int(rule)


def derive(rst_n, pre, wr, rd):
    if not rst_n:  # REQ-FIFO-005: reset edge clears state, accepts suppressed
        return (0, 0, 0, 0)
    cls = next(k for k, v in STATES.items() if v == pre)
    wa, ra, rule = TABLE[(cls, wr, rd)]
    return (wa, ra, post_occupancy(rule, pre), ra)  # REQ-FIFO-008: rd_valid == rd_accept


TABLE = spec_table()
assert len(TABLE) == 12, len(TABLE)
rows = ORACLE['rows']
assert len(rows) == 24 and len({r['id'] for r in rows}) == 24
seen = set()
for r in rows:
    i, e = r['input'], r['expected']
    key = (i['rst_n'], i['pre_occupancy'], i['wr_en'], i['rd_en'])
    assert key not in seen, key
    seen.add(key)
    got = (e['wr_accept'], e['rd_accept'], e['post_occupancy'], e['post_rd_valid'])
    assert got == derive(*key), (r['id'], got, derive(*key))
    refs = ['REQ-FIFO-005'] if not i['rst_n'] else ['REQ-FIFO-004', 'REQ-FIFO-007', 'REQ-FIFO-008']
    assert r['requirementRefs'] == refs, r['id']
    assert 0 <= e['post_occupancy'] <= DEPTH
    if i['rst_n'] and i['pre_occupancy'] == DEPTH:
        assert e['wr_accept'] == 0
    if i['rst_n'] and i['pre_occupancy'] == 0:
        assert e['rd_accept'] == 0
print('PASS: 24 oracle rows match independent derivation from fifo.md')
