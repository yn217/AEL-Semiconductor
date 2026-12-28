"""Reconciliation logic tests. Reviews here are synthetic fixtures derived from the oracle,
NOT a human review; they only exercise the comparison."""
import copy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reconcile_fifo_review as rec

ORACLE = json.loads(rec.ORACLE.read_text(encoding='utf8'))
SPEC_SHA = sha256(rec.SPEC.read_bytes()).hexdigest()
ORACLE_SHA = sha256(rec.ORACLE.read_bytes()).hexdigest()
RTL_SHA = sha256(rec.RTL.read_bytes()).hexdigest()


def review():
    return dict(reviewer='synthetic-test-reviewer', independentOfOracleAuthor=True, specSha256=SPEC_SHA,
                oracleSha256=ORACLE_SHA,
                rows=[dict(id=r['id'], reviewState='reviewed', reviewedExpected=dict(r['expected']))
                      for r in ORACLE['rows']])


def report():
    obs = ['ROW_PASS ' + r['id'] for r in ORACLE['rows']]
    return dict(tool='Verilator test', svaEnabled=False, oracleSha256=ORACLE_SHA, rtlSha256=RTL_SHA,
                results=[dict(mode='baseline', passed=True, exitCode=0, observations=obs,
                              compiledRtlSha256=RTL_SHA)])


def run(rv, rp):
    return rec.reconcile(rv, rp, oracle=ORACLE, spec_sha256=SPEC_SHA)


class ReconcileTest(unittest.TestCase):
    def test_all_rows_reconcile(self):
        out = run(review(), report())
        self.assertEqual(out['status'], 'reconciled')
        self.assertEqual(out['counts']['reconciled'], 24)

    def test_review_differs_from_oracle(self):
        rv = review()
        rv['rows'][5]['reviewedExpected']['post_occupancy'] += 1
        out = run(rv, report())
        self.assertEqual(out['status'], 'discrepancy')
        self.assertEqual(out['rows'][5]['state'], 'review-differs-from-oracle')

    def test_rtl_row_not_confirmed(self):
        rp = report()
        del rp['results'][0]['observations'][3]
        out = run(review(), rp)
        self.assertEqual(out['rows'][3]['state'], 'rtl-not-confirmed')
        self.assertEqual(out['status'], 'discrepancy')

    def test_failed_baseline_confirms_nothing(self):
        rp = report()
        rp['results'][0]['passed'] = False
        self.assertEqual(run(review(), rp)['counts']['reconciled'], 0)
        rp['results'][0].update(passed=True, exitCode=1)
        self.assertEqual(run(review(), rp)['counts']['reconciled'], 0)

    def test_unreviewed_request_cannot_reconcile(self):
        rv = review()
        rv['rows'][0]['reviewState'] = 'unreviewed'
        self.assertEqual(run(rv, report())['rows'][0]['state'], 'not-reviewed')

    def test_generated_request_requires_explicit_row_review(self):
        from run_fifo_decisions import review_packet
        rp = report()
        rp.update(oracleLfSha256=ORACLE_SHA, rtlLfSha256=RTL_SHA)
        packet = review_packet(rp)
        self.assertIsNone(packet['reviewer'])
        self.assertEqual(packet['specSha256'], SPEC_SHA)
        with self.assertRaises(ValueError):
            run(packet, rp)
        packet.update(reviewer='synthetic-test-reviewer', independentOfOracleAuthor=True)
        self.assertEqual(run(packet, rp)['counts']['reconciled'], 0)
        for row in packet['rows']:
            row.update(reviewState='reviewed', reviewedExpected=dict(row['expected']))
        self.assertEqual(run(packet, rp)['counts']['reconciled'], 24)

    def test_stale_or_duplicate_evidence_rejected(self):
        for field in ('oracleSha256', 'rtlSha256'):
            rp = report()
            rp[field] = '0' * 64
            with self.assertRaises(ValueError):
                run(review(), rp)
        rp = report()
        rp['results'][0]['compiledRtlSha256'] = '0' * 64
        with self.assertRaises(ValueError):
            run(review(), rp)
        rp = report()
        rp['results'][0]['observations'].append(rp['results'][0]['observations'][0])
        with self.assertRaises(ValueError):
            run(review(), rp)
        rv = review()
        rv['oracleSha256'] = '0' * 64
        with self.assertRaises(ValueError):
            run(rv, report())

    def test_missing_review_row_is_not_reviewed(self):
        rv = review()
        rv['rows'].pop()
        out = run(rv, report())
        self.assertEqual(out['rows'][-1]['state'], 'not-reviewed')
        self.assertEqual(out['status'], 'discrepancy')

    def test_malformed_inputs_rejected(self):
        for mutate in (lambda r: r.update(reviewer=''),
                       lambda r: r.update(independentOfOracleAuthor=False),
                       lambda r: r.update(specSha256='0' * 64),
                       lambda r: r['rows'].append(copy.deepcopy(r['rows'][0])),
                       lambda r: r['rows'].append(dict(id='FIFO-DT-bogus'))):
            rv = review()
            mutate(rv)
            with self.assertRaises(ValueError):
                run(rv, report())
        rp = report()
        rp['results'] = []
        with self.assertRaises(ValueError):
            run(review(), rp)

    def test_committed_run_report_ids_match_oracle(self):
        committed = json.loads((rec.ROOT / 'evidence/core/fifo-decision-focused.json').read_text(encoding='utf8'))
        out = run(review(), committed)
        self.assertEqual(out['counts']['reconciled'], 24)


if __name__ == '__main__':
    unittest.main()
