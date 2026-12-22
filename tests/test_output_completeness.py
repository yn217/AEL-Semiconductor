import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from output_completeness import check_output, safe_check_output

S = {'taskId': 'T', 'attemptId': 'A'}
NORMAL = {'finishReason': 'stop'}


def exp(n, p='PER-1', v='v1', pas='P1'):
    return {'sourceOccurrenceId': 'OCC-%d' % n, 'perspectiveId': p, 'version': v, 'passId': pas}


def rec(n, **kw):
    r = dict(exp(n), **S, result='REQUIREMENTS', requirements=['r'], evidence=['loc'])
    r.update(kw)
    return r


def raw(*recs):
    return '\n'.join(json.dumps(r) for r in recs) + '\n'


class OutputCompletenessTest(unittest.TestCase):
    def manifest(self, n):
        return dict(S, expected=[exp(i) for i in range(n)])

    def test_complete(self):
        r = check_output(self.manifest(3), raw(*[rec(i) for i in range(3)]), NORMAL)
        self.assertTrue(r['complete'])
        self.assertEqual(r['remainingKeys'], [])

    def test_count_match_but_duplicates_and_missing(self):
        recs = [rec(i) for i in range(90)] + [rec(0)] * 10
        r = check_output(self.manifest(100), raw(*recs), dict(NORMAL, completionMarker=True))
        self.assertEqual(r['returnedRecordCount'], 100)
        self.assertEqual(len(r['missingKeys']), 10)
        self.assertEqual(len(r['conflictedKeys']), 1)
        self.assertEqual(len(r['remainingKeys']), 11)
        self.assertFalse(r['complete'])
        self.assertIn('TRN-011', {d['kind'] for d in r['diagnostics']})

    def test_truncation_and_broken_record(self):
        text = raw(rec(0)) + json.dumps(rec(1))[:30]
        r = check_output(self.manifest(2), text, {'finishReason': 'length'})
        self.assertEqual(r['termination'], 'TRUNCATED')
        self.assertEqual(r['quarantined'][0]['reason'], 'SYNTAX')
        self.assertEqual(len(r['acceptedKeys']), 1)
        self.assertEqual(len(r['remainingKeys']), 1)

    def test_unknown_finish_not_normal(self):
        r = check_output(self.manifest(1), raw(rec(0)), None)
        self.assertEqual(r['termination'], 'UNKNOWN')
        self.assertFalse(r['complete'])
        self.assertEqual(len(r['acceptedKeys']), 1)

    def test_key_mismatch_version_pass_stale_attempt(self):
        recs = [rec(0, version='v0'), rec(1, passId='P2'), rec(2, attemptId='OLD')]
        r = check_output(self.manifest(3), raw(*recs), NORMAL)
        self.assertEqual(r['acceptedKeys'], [])
        self.assertEqual(len(r['unexpectedKeys']), 2)
        self.assertEqual(r['quarantined'][0]['reason'], 'SCOPE_MISMATCH_attemptId')
        self.assertEqual(len(r['remainingKeys']), 3)

    def test_negative_without_reason_and_empty(self):
        recs = [rec(0, result='NOT_APPLICABLE'), rec(1, requirements=[]),
                rec(2, result='NO_REQUIREMENT', reason='x', scope='s')]
        r = check_output(self.manifest(3), raw(*recs), NORMAL)
        self.assertEqual(len(r['quarantined']), 2)
        self.assertEqual(len(r['acceptedKeys']), 1)

    def test_missing_evidence(self):
        r = check_output(self.manifest(1), raw(rec(0, evidence=[])), NORMAL)
        self.assertEqual(r['quarantined'][0]['reason'], 'MISSING_EVIDENCE')

    def test_idempotent_and_checker_failure_blocked(self):
        m, t = self.manifest(2), raw(rec(0))
        self.assertEqual(check_output(m, t, NORMAL), check_output(m, t, NORMAL))
        r = safe_check_output({'taskId': 'T'}, t, NORMAL)
        self.assertEqual(r['status'], 'BLOCKED')
        self.assertFalse(r['complete'])


if __name__ == '__main__':
    unittest.main()
