"""docs/88 §5/§7.4 acceptance (AI-88-01..04, QA-D01..D08): normal/fault pairs.

Expected values are fixed by docs/88 and tests/contracts/ai-harness-cases.json, not copied from
implementation output. QA-D01..D08 run through the acceptance entry `ai_quality_regression`.
"""
import importlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import semantic_trace_metrics as stm
from ai_verification_generation import GenerationRun, GenerationError, target_key, validate_candidate

CASES = {c['id']: c for c in json.loads((ROOT / 'tests/contracts/ai-harness-cases.json').read_text(encoding='utf-8'))['cases']}
OK_CHECK = lambda c: dict(sideEffect=True, retention=True, conditionInversion=True)


def qa():
    return importlib.import_module('ai_quality_regression')


def key(i, profile='P'):
    return target_key(f'OB-{i}', profile, 'v1')


def cand(ob, anchor='A1'):
    return {'preconditions': ['p'], 'stimulus': ['s'], 'expected': ['e'], 'observables': ['o'],
            'obligationRefs': [ob], 'profiles': ['P'], 'sourceAnchorRefs': [anchor], 'method': 'm',
            'limitations': [], 'detectionRationale': 'r', 'expectedOrigin': 'approved_spec'}


def span(role, scope='top', s=0, e=10):
    return dict(profileId='P', role=role, artifact='rtl', scope=scope, kind='code', byteStart=s, byteEnd=e)


def run_with(n):
    keys = [key(i) for i in range(n)]
    r = GenerationRun('S1', 'P', keys, anchors={k: {'A1'} for k in keys})
    r.enumerate_targets()
    return r, keys


def to_review(r, k, ok=True):
    r.next_batch()
    r.submit('S1', {k: [cand(json.loads(k)[0])]})
    r.independent_review(k, 'rev', 'gen', lambda c: dict(sideEffect=True, retention=True, conditionInversion=ok))


class AI8801(unittest.TestCase):
    def test_condition_inversion_pair(self):
        r, ks = run_with(1)
        to_review(r, ks[0], ok=True)
        self.assertEqual(r.targets[ks[0]]['state'], 'needs_review')
        r, ks = run_with(1)
        to_review(r, ks[0], ok=False)
        self.assertNotEqual(r.targets[ks[0]]['state'], 'needs_review')

    def test_priority_omission_pair(self):
        gold = [[span('high'), span('low', s=20, e=30)]]
        self.assertTrue(stm.score_case(gold, [span('high'), span('low', s=20, e=30)])['atK'][5]['complete'])
        missed = stm.score_case(gold, [span('low', s=20, e=30)])['atK'][5]
        self.assertFalse(missed['complete'])
        self.assertEqual(missed['recall'], 0.5)

    def test_same_name_other_scope_pair(self):
        gold = [[span('hold', scope='fifo_a')]]
        self.assertEqual(stm.score_case(gold, [span('hold', scope='fifo_a')])['wrongScope'], 0)
        bad = stm.score_case(gold, [span('hold', scope='fifo_b')])
        self.assertEqual(bad['wrongScope'], 1)
        self.assertEqual(bad['atK'][5]['recall'], 0)

    def test_unexecuted_and_truncated_not_pass_pair(self):
        ok = stm.summarize([dict(status='resolved', alternatives=[[span('a')]], candidates=[span('a')])])
        self.assertEqual(ok['atK'][5]['recall'], 1.0)
        for status in ('unknown', 'truncated', 'error'):
            s = stm.summarize([dict(status=status)])
            self.assertEqual(s['statusCounts'], {status: 1})
            self.assertIsNone(s['atK'][5]['recall'])

    def test_unfinished_run_is_partial_pair(self):
        r, ks = run_with(120)
        self.assertTrue(r.counts()['partial'])
        r, ks = run_with(1)
        to_review(r, ks[0])
        self.assertFalse(r.counts()['partial'])


class AI8802(unittest.TestCase):
    def test_resume_keeps_all_targets(self):
        r, ks = run_with(7)
        r.next_batch()
        self.assertEqual(sorted(json.loads(r.to_json())['targets']), sorted(ks))
        restored = GenerationRun.from_json(r.to_json())
        self.assertEqual(sorted(restored.targets), sorted(ks))
        self.assertEqual(restored.counts()['unprocessed'], 7)

    def test_resume_fault_lost_target_is_detected(self):
        r, ks = run_with(3)
        data = json.loads(r.to_json())
        del data['targets'][ks[0]]
        with self.assertRaises(GenerationError):
            GenerationRun.from_json(json.dumps(data), expected_keys=ks)

    def test_stale_snapshot_requeues_without_loss(self):
        r, ks = run_with(3)
        r.next_batch()
        r.mark_stale('S2')
        self.assertEqual(sorted(r.targets), sorted(ks))
        self.assertTrue(all(t['state'] == 'queued' for t in r.targets.values()))


class AI8803(unittest.TestCase):
    def test_missing_evidence_rejected_pair(self):
        k = key(1)
        self.assertEqual(validate_candidate(cand('OB-1'), k, {'A1'}), [])
        bad = validate_candidate(cand('OB-1', anchor='NOPE'), k, {'A1'})
        self.assertTrue(any('not found' in b for b in bad))

    def test_version_mismatch_rejected_pair(self):
        r, ks = run_with(1)
        r.next_batch()
        with self.assertRaises(GenerationError):
            r.submit('S0', {ks[0]: [cand('OB-0')]})
        r.submit('S1', {ks[0]: [cand('OB-0')]})
        self.assertEqual(r.targets[ks[0]]['state'], 'awaiting_independent')


class AI8804(unittest.TestCase):
    def test_no_auto_approval(self):
        r, ks = run_with(1)
        to_review(r, ks[0])
        c = r.counts()
        self.assertEqual(r.targets[ks[0]]['state'], 'needs_review')
        self.assertEqual(c['humanApproved'], 0)
        self.assertIsNone(c['obligationsSatisfied'])

    def test_same_reviewer_as_generator_refused(self):
        r, ks = run_with(1)
        r.next_batch()
        r.submit('S1', {ks[0]: [cand('OB-0')]})
        with self.assertRaises(GenerationError):
            r.independent_review(ks[0], 'gen', 'gen', lambda c: {})
        self.assertNotEqual(r.targets[ks[0]]['state'], 'needs_review')


class QAD(unittest.TestCase):
    def _expect(self, cid):
        return CASES[cid]['input'], CASES[cid]['expected']

    def test_d01_partial_role_recall(self):
        i, e = self._expect('QA-D01')
        r = qa().role_recall(i['requiredRoles'], i['detectedRoles'])
        self.assertEqual((r['numerator'], r['denominator']), (e['numerator'], e['denominator']))
        full = qa().role_recall(i['requiredRoles'], i['requiredRoles'])
        self.assertEqual((full['numerator'], full['denominator']), (3, 3))

    def test_d02_duplicates_do_not_raise_recall(self):
        i, e = self._expect('QA-D02')
        r = qa().role_recall(i['requiredRoles'], i['detectedRoles'])
        self.assertEqual((r['numerator'], r['denominator']), (e['numerator'], e['denominator']))
        self.assertEqual(r['duplicates'], 1)

    def test_d03_empty_gold_is_na(self):
        self.assertIsNone(qa().role_recall([], [])['recall'])
        self.assertIsNone(qa().role_recall([], ['x'])['recall'])
        self.assertEqual(qa().role_recall(['a'], ['a'])['recall'], 1.0)

    def test_d04_control_false_alarm_measured(self):
        m = qa().false_alarm_rate(controls=['c1', 'c2', 'c3', 'c4'], flagged=['c2'])
        self.assertEqual((m['numerator'], m['denominator']), (1, 4))
        self.assertEqual(qa().false_alarm_rate(['c1'], [])['numerator'], 0)

    def test_d05_gold_leak_detected(self):
        gold = {'goldIds': ['G-1'], 'goldDigest': 'dg'}
        self.assertFalse(qa().gold_leaks({'units': [{'unitId': 'u1', 'text': 'spec'}]}, gold)['leaked'])
        self.assertTrue(qa().gold_leaks({'units': [{'unitId': 'u1', 'text': 'see G-1'}]}, gold)['leaked'])

    def test_d06_stop_at_50_keeps_remaining(self):
        i, e = self._expect('GEN-D01')
        keys = [key(n) for n in range(i['targets'])]
        r = GenerationRun('S1', 'P', iter(keys), anchors={k: {'A1'} for k in keys})
        done = 0
        while done < i['returnedUniqueTargets']:
            b = r.next_batch(budget=min(5, i['returnedUniqueTargets'] - done))
            r.submit('S1', {k: [cand(json.loads(k)[0])] for k in b['targets']})
            for k in b['targets']:
                r.independent_review(k, 'rev', 'gen', OK_CHECK)
            done += len(b['targets'])
        r.enumerate_targets()
        c = r.counts()
        self.assertEqual(c['targetsProcessed'], 50)
        self.assertTrue(c['partial'])
        self.assertEqual(c['targetsTotal'] - c['targetsProcessed'], e['remaining'])

    def test_d07_unexecuted_not_pass(self):
        q = qa()
        self.assertNotEqual(q.verdict({'executed': False, 'failures': 0}), 'PASS')
        self.assertEqual(q.verdict({'executed': True, 'failures': 0}), 'PASS')
        self.assertNotEqual(q.verdict({'executed': True, 'failures': 1}), 'PASS')

    def test_d08_baseline_same_input(self):
        q = qa()
        a = {'inputDigest': 'x', 'model': 'm1', 'recall': 0.5}
        b = {'inputDigest': 'x', 'model': 'm2', 'recall': 0.75}
        self.assertEqual(q.compare_baseline(a, b)['recallDelta'], 0.25)
        with self.assertRaises(ValueError):
            q.compare_baseline(a, dict(b, inputDigest='y'))


class QAIntegration(unittest.TestCase):
    def test_resume_without_loss_passes_expected_keys(self):
        r, ks = run_with(3)
        self.assertEqual(sorted(GenerationRun.from_json(r.to_json(), expected_keys=ks).targets), sorted(ks))

    def test_counts_total_unknown_until_enumeration_done(self):
        keys = [key(n) for n in range(10)]
        r = GenerationRun('S1', 'P', iter(keys))
        r.next_batch(budget=3)
        self.assertIsNone(r.counts()['targetsTotal'])
        r.enumerate_targets()
        self.assertEqual(r.counts()['targetsTotal'], 10)

    def test_gold_leak_by_digest_and_unit_id(self):
        out = qa().gold_leaks({'units': [{'unitId': 'u9', 'text': 'x dg y'}]}, {'goldIds': [], 'goldDigest': 'dg'})
        self.assertEqual(out['hits'], [{'unitId': 'u9', 'needle': 'dg'}])

    def test_verdict_unknown_failures_not_pass(self):
        self.assertEqual(qa().verdict({'executed': True}), 'UNKNOWN')
        self.assertEqual(qa().verdict({}), 'NOT_RUN')

    def test_baseline_missing_digest_rejected(self):
        with self.assertRaises(ValueError):
            qa().compare_baseline({'recall': 1}, {'recall': 1})

    def test_measure_candidates_separates_and_never_passes_unexecuted(self):
        prov = dict(anchorExists=True, digestMatch=True)
        ok = dict(id='c1', status='ok', required=['a'], control=False,
                  candidates=[dict(key='a', provenance=prov), dict(key='z', provenance=dict(anchorExists=False, digestMatch=True))])
        m = qa().measure_candidates([ok])
        self.assertEqual(m['summary']['provenanceFailures'], 1)
        self.assertEqual(m['summary']['falsePositives'], 0)
        self.assertEqual(m['verdict'], 'FAIL')
        clean = dict(ok, candidates=[dict(key='a', provenance=prov)])
        self.assertEqual(qa().measure_candidates([clean])['verdict'], 'PASS')
        nr = dict(id='c2', status='not_run', required=['a'])
        m = qa().measure_candidates([clean, nr])
        self.assertEqual(m['summary']['undetermined'], 1)
        self.assertEqual(m['verdict'], 'NOT_RUN')
        self.assertEqual(qa().measure_candidates([])['verdict'], 'NOT_RUN')


if __name__ == '__main__':
    unittest.main()
