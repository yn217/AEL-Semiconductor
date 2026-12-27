from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ai_candidate_quality import score_case, summarize, verify_provenance

OK = dict(anchorExists=True, digestMatch=True)


def cand(key, prov=OK):
    return dict(key=key, provenance=prov)


class CandidateQualityTest(unittest.TestCase):
    def test_gold_contract_cases(self):
        data = json.loads((Path(__file__).resolve().parents[1] / 'contracts/ai-harness-cases.json').read_text('utf-8'))
        seen = 0
        for c in data['cases']:
            if c['id'] in ('QA-D01', 'QA-D02'):
                i = c['input']
                r = score_case(dict(id=c['id'], status='ok', required=i['requiredRoles'],
                                    candidates=[cand(k) for k in i['detectedRoles']]))
                self.assertEqual((r['hits'], r['required']),
                                 (c['expected']['numerator'], c['expected']['denominator']))
                seen += 1
        self.assertEqual(seen, 2)

    def test_miss_false_positive_and_provenance_are_separate(self):
        r = summarize([dict(id='a', status='ok', required=['x', 'y'], forbidden=['z'],
                            candidates=[cand('x'), cand('z'),
                                        cand('y', dict(anchorExists=False, digestMatch=True)),
                                        cand('x')])])
        self.assertEqual((r['misses'], r['falsePositives'], r['forbiddenHits'],
                          r['provenanceFailures'], r['duplicates']), (1, 1, 1, 1, 1))
        self.assertEqual(r['recall'], 0.5)
        self.assertEqual(r['precision'], 0.5)

    def test_not_run_is_undetermined_not_pass(self):
        r = summarize([dict(id='a', status='ok', required=['x'], candidates=[cand('x')]),
                       dict(id='b', status='not_run', required=['y']),
                       dict(id='c', status='failed', required=['w'])])
        self.assertEqual(r['undetermined'], 2)
        self.assertEqual(r['recall'], 1.0)
        self.assertAlmostEqual(r['recallCountingUndetermined'], 1 / 3)

    def test_empty_gold_is_na_and_control_false_alarm(self):
        r = summarize([dict(id='a', status='ok', required=[], candidates=[])])
        self.assertIsNone(r['precision'])
        self.assertIsNone(r['recall'])
        r = summarize([dict(id='n', status='ok', control=True, candidates=[cand('q')]),
                       dict(id='m', status='ok', control=True, candidates=[])])
        self.assertEqual(r['controlFalseAlarmRate'], 0.5)
        self.assertIsNone(summarize([])['recall'])

    def test_malformed_provenance_rejected(self):
        r = score_case(dict(id='a', status='ok', required=['x'], candidates=[dict(key='x')]))
        self.assertEqual((r['hits'], r['provenanceFailures']), (0, 1))

    def test_stopped_obligations_are_unprocessed_not_missed(self):
        r = summarize([dict(id='a', status='ok', required=['x', 'y', 'z'], unprocessed=['y', 'z'],
                            candidates=[cand('x')])])
        self.assertEqual((r['misses'], r['unprocessedObligations']), (0, 2))
        self.assertEqual(r['recall'], 1 / 3)

    def test_provenance_is_computed_from_source_not_self_reported(self):
        src, digest = 'alpha beta', 'd1'
        self.assertEqual(verify_provenance(dict(anchor='alpha', sourceDigest='d1'), src, digest),
                         dict(anchorExists=True, digestMatch=True))
        self.assertEqual(verify_provenance(dict(anchor='gamma', sourceDigest='d1'), src, digest),
                         dict(anchorExists=False, digestMatch=True))
        self.assertEqual(verify_provenance(dict(anchor='alpha', sourceDigest='d2'), src, digest),
                         dict(anchorExists=True, digestMatch=False))
        self.assertEqual(verify_provenance(dict(sourceDigest='d1'), src, digest)['anchorExists'], False)


if __name__ == '__main__':
    unittest.main()

class MissingProvenanceTest(unittest.TestCase):
    def test_missing_digest_and_blank_quote_do_not_match(self):
        self.assertEqual(verify_provenance(dict(anchor=" "), "a b", None),
                         dict(anchorExists=False, digestMatch=False))
        self.assertEqual(verify_provenance(dict(anchor="quote", sourceDigest="old"), "quote", "new"),
                         dict(anchorExists=True, digestMatch=False))
