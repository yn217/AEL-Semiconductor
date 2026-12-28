"""Reconcile a human review of the 24 FIFO decision rows with a recorded RTL/SVA run.

The review file and the run report are inputs; this tool never invents either.
ROW_PASS in a baseline run means the RTL matched the oracle row, so a row is
reconciled only when review == oracle and the run reported ROW_PASS for it.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORACLE = ROOT / 'tests/contracts/fifo-decision-oracle.json'
SPEC = ROOT / 'examples/sync_fifo/specs/fifo.md'
RTL = ROOT / 'examples/sync_fifo/rtl/sync_fifo.sv'
FIELDS = ('wr_accept', 'rd_accept', 'post_occupancy', 'post_rd_valid')


def matches_text_digest(recorded, path):
    """Allow a Git checkout's line endings to differ from the recorded text."""
    data = path.read_bytes()
    lf = data.replace(b'\r\n', b'\n')
    return recorded in {sha256(value).hexdigest() for value in
                        (data, lf, lf.replace(b'\n', b'\r\n'))}


def reconcile(review, report, oracle=None, spec_sha256=None):
    """Return a record per row plus an overall status; raise ValueError on malformed input."""
    check_oracle = oracle is None
    check_spec = spec_sha256 is None
    oracle = oracle or json.loads(ORACLE.read_text(encoding='utf8'))
    spec_sha256 = spec_sha256 or sha256(SPEC.read_bytes()).hexdigest()
    if (not isinstance(review.get('reviewer'), str) or not review['reviewer'].strip()
            or review.get('independentOfOracleAuthor') is not True):
        raise ValueError('Review must name the reviewer and declare independence from the oracle author')
    if (review.get('specSha256') != spec_sha256
            and not (check_spec and matches_text_digest(review.get('specSha256'), SPEC))):
        raise ValueError('Review was made against a different fifo.md')
    if not matches_text_digest(review.get('oracleSha256'), ORACLE):
        raise ValueError('Review was made against a different oracle')
    if check_oracle:
        from fifo_oracle_audit import audit
        if not audit()['passed']:
            raise ValueError('Current oracle differs from the written specification')
    base = [r for r in report.get('results', []) if r.get('mode') == 'baseline']
    if len(base) != 1:
        raise ValueError('Run report needs exactly one baseline result')
    base = base[0]
    if not matches_text_digest(report.get('oracleSha256'), ORACLE):
        raise ValueError('Run report was made against a different oracle')
    if (not matches_text_digest(report.get('rtlSha256'), RTL)
            or not matches_text_digest(base.get('compiledRtlSha256'), RTL)):
        raise ValueError('Baseline was not compiled from the current RTL')
    reviewed = {}
    for row in review.get('rows', []):
        if row.get('id') in reviewed:
            raise ValueError('Duplicate reviewed row: ' + str(row.get('id')))
        reviewed[row.get('id')] = row
    passed_rows = [line.split(' ', 1)[1] for line in base.get('observations', []) if line.startswith('ROW_PASS ')]
    if len(set(passed_rows)) != len(passed_rows) or set(passed_rows) - {r['id'] for r in oracle['rows']}:
        raise ValueError('Duplicate or unknown baseline row result')
    passed = set(passed_rows)
    baseline_ok = (base.get('passed') is True and type(base.get('exitCode')) is int
                   and base['exitCode'] == 0 and bool(report.get('tool')))
    rows, counts = [], {'reconciled': 0, 'review-differs-from-oracle': 0, 'rtl-not-confirmed': 0, 'not-reviewed': 0}
    for ref in oracle['rows']:
        got = reviewed.get(ref['id'])
        if got is None or got.get('reviewState') != 'reviewed':
            state = 'not-reviewed'
        elif (not isinstance(got.get('reviewedExpected'), dict)
              or set(got['reviewedExpected']) != set(FIELDS)
              or any(type(got['reviewedExpected'][f]) is not int
                     or got['reviewedExpected'][f] != ref['expected'][f] for f in FIELDS)):
            state = 'review-differs-from-oracle'
        elif ref['id'] not in passed or not baseline_ok:
            state = 'rtl-not-confirmed'
        else:
            state = 'reconciled'
        counts[state] += 1
        rows.append(dict(id=ref['id'], state=state))
    extra = sorted(set(reviewed) - {r['id'] for r in oracle['rows']})
    if extra:
        raise ValueError('Reviewed rows not in oracle: ' + ', '.join(map(str, extra)))
    return dict(reviewer=review['reviewer'], reviewAuthentication='declaration_only',
                tool=report.get('tool'), svaEnabled=report.get('svaEnabled'),
                counts=counts, rows=rows,
                status='reconciled' if counts['reconciled'] == len(oracle['rows']) else 'discrepancy')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review', type=Path, required=True)
    parser.add_argument('--run-report', type=Path, required=True)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    record = reconcile(json.loads(args.review.read_text(encoding='utf8')),
                       json.loads(args.run_report.read_text(encoding='utf8')))
    payload = json.dumps(record, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(payload + '\n', encoding='utf8')
    print(payload)
    return 0 if record['status'] == 'reconciled' else 1


if __name__ == '__main__':
    raise SystemExit(main())
