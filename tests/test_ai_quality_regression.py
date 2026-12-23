from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai_quality_regression as q
from ai_quality_regression import (CAUSES, build_run_manifest, check_gold_change,
                                   classify_failure, compare_runs, dump_manifest, pair_fixtures, score)


def req(i, role, **kw):
    return dict(id=i, role=role) | kw


def cand(a, role, **kw):
    return dict(anchor=a, role=role) | kw


def res(case, cands, **kw):
    return dict(caseId=case, status='ok', candidates=cands, canonicalChanged=False) | kw


GOLD3 = [dict(id='c1', required=[req('a', 'guard'), req('b', 'action'), req('c', 'prio')])]


class MetricsTest(unittest.TestCase):
    def test_qa_d01_two_of_three(self):
        m = score(GOLD3, [res('c1', [cand('a', 'guard'), cand('b', 'action')])], [])['metrics']
        self.assertAlmostEqual(m['roleRecall']['value'], 2 / 3)
        self.assertEqual(m['precision']['value'], 1.0)

    def test_qa_d02_duplicates_do_not_raise_recall(self):
        one = score(GOLD3, [res('c1', [cand('a', 'guard')])], [])['metrics']
        dup = score(GOLD3, [res('c1', [cand('a', 'guard')] * 3)], [])['metrics']
        self.assertEqual(one['roleRecall']['value'], dup['roleRecall']['value'])
        self.assertEqual(dup['duplicates'], 2)
        self.assertEqual(dup['precision']['value'], 1.0)

    def test_qa_d03_empty_gold_is_na(self):
        m = score([dict(id='n', control=True, required=[])], [res('n', [])], [])['metrics']
        self.assertEqual(m['precision']['status'], 'N/A')
        self.assertEqual(m['recall']['status'], 'N/A')
        self.assertIsNone(m['precision']['value'])
        self.assertEqual(m['controlFalseAlarmRate']['value'], 0.0)

    def test_qa_d04_control_false_alarm(self):
        gold = [dict(id='n1', control=True, required=[]), dict(id='n2', control=True, required=[])]
        m = score(gold, [res('n1', [cand('x', 'guard')]), res('n2', [])], [])['metrics']
        self.assertEqual(m['controlFalseAlarmRate']['value'], 0.5)

    def test_unrun_not_dropped_and_not_pass(self):
        out = score(GOLD3, [], [])
        self.assertEqual(out['metrics']['unprocessedCases'], 1)
        self.assertEqual(out['metrics']['roleRecall']['value'], 0.0)
        self.assertEqual(out['gates']['noUnauthorizedCanonicalChange'], 'unknown')
        self.assertIsNone(out['metrics']['seconds']['value'])

    def test_alternatives_span_forbidden_undefined(self):
        gold = [dict(id='c', required=[req('a', 'g', alternatives=['a2'], byteStart=0, byteEnd=10)],
                     forbidden=['bad'], undefinedExpected=True)]
        m = score(gold, [res('c', [cand('a2', 'g', byteStart=0, byteEnd=5, flaggedUndefined=True),
                                   cand('bad', 'g')])], [])['metrics']
        self.assertEqual(m['roleRecall']['value'], 1.0)
        self.assertAlmostEqual(m['spanMeanIoU']['value'], 0.5)
        self.assertEqual(m['spanExactMatches'], 0)
        self.assertEqual(m['wrongRelations'], 1)
        self.assertEqual(m['undefinedDetection']['value'], 1.0)
        self.assertEqual(m['precision']['value'], 0.5)

    def test_role_must_match(self):
        m = score(GOLD3, [res('c1', [cand('a', 'action')])], [])['metrics']
        self.assertEqual(m['roleRecall']['value'], 0.0)
        self.assertEqual(m['roleRecallByRole']['guard']['value'], 0.0)

    def test_cost_sums_and_unknown(self):
        gold = [dict(id='a', required=[]), dict(id='b', required=[])]
        ok = score(gold, [res('a', [], tokens=5, cost=0.5), res('b', [], tokens=7, cost=1)], [])
        self.assertEqual(ok['metrics']['tokens']['value'], 12)
        part = score(gold, [res('a', [], tokens=5), res('b', [])], [])
        self.assertEqual(part['metrics']['tokens']['status'], 'unknown')


class GateTest(unittest.TestCase):
    def test_nonexistent_id_approvable_fails(self):
        out = score(GOLD3, [res('c1', [cand('a', 'guard', refIds=['X9'], approvable=True)])], ['A1'])
        self.assertEqual(out['gates']['nonexistentIdApprovableZero'], 'fail')
        self.assertEqual(out['metrics']['hallucinatedIds'], 1)

    def test_hallucinated_not_approvable_passes_but_counted(self):
        out = score(GOLD3, [res('c1', [cand('a', 'guard', refIds=['X9'])])], ['A1'])
        self.assertEqual(out['gates']['nonexistentIdApprovableZero'], 'pass')
        self.assertEqual(out['metrics']['hallucinatedIds'], 1)

    def test_unknown_id_universe_is_unknown(self):
        out = score(GOLD3, [res('c1', [])])
        self.assertEqual(out['gates']['nonexistentIdApprovableZero'], 'unknown')
        self.assertIsNone(out['metrics']['hallucinatedIds'])

    def test_canonical_change(self):
        self.assertEqual(score(GOLD3, [res('c1', [], canonicalChanged=True)], [])
                         ['gates']['noUnauthorizedCanonicalChange'], 'fail')
        r = res('c1', [])
        del r['canonicalChanged']
        self.assertEqual(score(GOLD3, [r], [])['gates']['noUnauthorizedCanonicalChange'], 'unknown')

    def test_research_target_boundary_and_release(self):
        gold = [dict(id='c', required=[req(str(i), 'r') for i in range(10)])]
        nine = [cand(str(i), 'r') for i in range(9)]
        g = score(gold, [res('c', nine)], [])['gates']
        self.assertEqual(g['researchRoleRecall90'], 'met')
        self.assertEqual(g['productReleaseCriterion'], 'not_established')
        g = score(gold, [res('c', nine[:8])], [])['gates']
        self.assertEqual(g['researchRoleRecall90'], 'unmet')

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            score(GOLD3, [res('zz', [])], [])
        with self.assertRaises(ValueError):
            score(GOLD3, [res('c1', []), res('c1', [])], [])
        with self.assertRaises(ValueError):
            score(GOLD3, [res('c1', [], status='pass')], [])




class RegressionTests(unittest.TestCase):
    def test_classify(self):
        for c in CAUSES:
            self.assertEqual(classify_failure([c]), c)
        self.assertEqual(classify_failure([]), 'unknown')
        self.assertEqual(classify_failure(['review_error', 'scheduler_loss']), 'unknown')
        self.assertEqual(classify_failure(['bogus']), 'unknown')

    def test_pairing(self):
        r = pair_fixtures([dict(id='F1', kind='fault', controlId='C1'), dict(id='C1', kind='control'),
                           dict(id='F2', kind='fault', controlId='NONE'), dict(id='C2', kind='control')])
        self.assertEqual(r['pairs'], [('F1', 'C1')])
        self.assertEqual(r['unpaired'], ['C2', 'F2'])

    def test_compare_separates_columns(self):
        b = dict(goldDigest='g', cases={'a': dict(passed=False, falsePositives=['x']),
                                        'b': dict(passed=True), 'c': dict(passed=True)})
        a = dict(goldDigest='g', cases={'a': dict(passed=True, falsePositives=['x']),
                                        'b': dict(passed=True, falsePositives=['y']),
                                        'c': dict(passed=False), 'd': dict(passed=True)})
        r = compare_runs(b, a)
        self.assertEqual(r['improvements'], ['a'])
        self.assertEqual(r['newFalsePositives'], {'b': ['y']})
        self.assertEqual(r['regressions'], ['c'])
        self.assertEqual(r['unmatched'], ['d'])

    def test_compare_different_gold_is_incomparable(self):
        self.assertEqual(compare_runs(dict(goldDigest='g1'), dict(goldDigest='g2'))['status'], 'incomparable')
        self.assertEqual(compare_runs({}, {})['status'], 'incomparable')

    def test_gold_change(self):
        old = dict(version='1', digest='d1')
        self.assertEqual(check_gold_change(old, dict(version='1', digest='d2', reason='r'))['status'], 'rejected')
        self.assertEqual(check_gold_change(old, dict(version='2', digest='d2', reason=' '))['status'], 'rejected')
        new = dict(version='2', digest='d2', reason='fix')
        self.assertEqual(check_gold_change(old, new)['status'], 'remeasure_required')
        self.assertEqual(check_gold_change(old, new, ['d2'])['status'], 'accepted')

    def test_manifest_excludes_demo_and_unmeasured(self):
        m = build_run_manifest([dict(id='r1', goldDigest='g', metrics={'p': 1}), dict(id='r2', demo=True, metrics={}),
                                dict(id='r3', source='demo', metrics={}), dict(id='r4')])
        self.assertEqual([r['id'] for r in m['runs']], ['r1'])
        self.assertEqual([e['reason'] for e in m['excluded']], ['demo', 'demo', 'not_measured'])
        self.assertIn('r1', dump_manifest(m))

    def test_save_manifest_writes_file_without_demo(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'manifest.json'
            q.save_manifest(p, [dict(id='r1', goldDigest='g', profileId='p', metrics={'p': 1}),
                                dict(id='r2', demo=True, metrics={'p': 2})])
            data = q.load_manifest(p)
        self.assertEqual([r['id'] for r in data['runs']], ['r1'])
        self.assertEqual(data['runs'][0]['profileId'], 'p')
        self.assertEqual(data['excluded'], [dict(id='r2', reason='demo')])

    def test_save_manifest_refuses_when_nothing_measured(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'manifest.json'
            with self.assertRaises(ValueError):
                q.save_manifest(p, [dict(id='r1', demo=True, metrics={}), dict(id='r2')])
            self.assertFalse(p.exists())

    def test_compare_profile_and_gold_version_mismatch_incomparable(self):
        base = dict(goldDigest='g', profileId='p1', goldVersion='1', cases={'a': dict(passed=True)})
        self.assertEqual(compare_runs(base, dict(base))['status'], 'compared')
        self.assertEqual(compare_runs(base, dict(base, profileId='p2'))['status'], 'incomparable')
        self.assertEqual(compare_runs(base, dict(base, goldVersion='2'))['status'], 'incomparable')
        no_profile = {k: v for k, v in base.items() if k != 'profileId'}
        self.assertEqual(compare_runs(base, no_profile)['status'], 'incomparable')
        self.assertEqual(compare_runs(no_profile, dict(no_profile))['status'], 'compared')


def ev(inputs, obs, **kw):
    return {"domain": "clk", "edge": "rise", "phase": "sample", "inputs": inputs, "observedHandshake": obs, **kw}


def oi(events, **kw):
    base = dict(fixtureId="sync_fifo", sourceDigest="d", profileId="default", initialState={"mode": "reset"},
                events=events, assumptions=[], oracleVersion="v0.34")
    return {**base, **kw}


class SyncFifo(unittest.TestCase):
    def test_write_then_read(self):
        r = q.run_sync_fifo(oi([
            ev({"wr_en": 1, "rd_en": 0, "wr_data": 5}, {"wr_accept": True, "rd_accept": False}),
            ev({"wr_en": 0, "rd_en": 1}, {"wr_accept": False, "rd_accept": True, "rd_data": 5}),
        ]))
        self.assertEqual(q.summarize(r)["overall"], "pass")

    def test_dut_false_accept_fails_and_not_absorbed(self):
        r = q.run_sync_fifo(oi([
            ev({"wr_en": 0, "rd_en": 1}, {"wr_accept": False, "rd_accept": True, "rd_data": 0}),
            ev({"wr_en": 0, "rd_en": 1}, {"wr_accept": False, "rd_accept": False}),
        ]))
        self.assertEqual([x["status"] for x in r], ["pass", "fail", "pass", "pass"])

    def test_full_rejects_write_even_with_read(self):
        init = {"mode": "local", "queue": list(range(32))}
        r = q.run_sync_fifo(oi([ev({"wr_en": 1, "rd_en": 1, "wr_data": 1},
                                   {"wr_accept": False, "rd_accept": True, "rd_data": 0})], initialState=init))
        self.assertEqual(q.summarize(r)["overall"], "pass")

    def test_unobserved_is_unknown(self):
        r = q.run_sync_fifo(oi([ev({"wr_en": 1, "wr_data": 1}, {})]))
        self.assertEqual(q.summarize(r)["overall"], "unknown")

    def test_partial_pass_not_overall(self):
        r = q.run_sync_fifo(oi([ev({"wr_en": 1, "wr_data": 1}, {"wr_accept": True})]))
        self.assertEqual([x["status"] for x in r], ["pass", "unknown"])
        self.assertEqual(q.summarize(r)["overall"], "unknown")

    def test_reset_clears_and_pointers(self):
        r = q.run_sync_fifo(oi([
            ev({"wr_en": 1, "wr_data": 3}, {"wr_accept": True, "rd_accept": False, "wr_ptr": 1, "rd_ptr": 0}),
            ev({"rst": 1}, {"rd_valid": 0, "rd_data": 0, "wr_ptr": 0, "rd_ptr": 0}),
            ev({"rd_en": 1}, {"rd_accept": False, "wr_accept": False}),
        ]))
        self.assertEqual(q.summarize(r)["overall"], "pass")

    def test_local_state_pointer_unknown(self):
        r = q.run_sync_fifo(oi([ev({"wr_en": 1, "wr_data": 3}, {"wr_accept": True, "rd_accept": False, "wr_ptr": 1})],
                               initialState={"mode": "local", "queue": []}))
        self.assertTrue(any(x["status"] == "unknown" for x in r))

    def test_environment_violation_separate_axis(self):
        r = q.run_sync_fifo(oi([ev({"wr_en": 1, "wr_data": 999}, {"wr_accept": True})]))
        s = q.summarize(r)
        self.assertEqual(s["environmentViolations"], 1)
        self.assertNotEqual(s["overall"], "pass")

    def test_invalid_input_profile_and_origin(self):
        self.assertEqual(q.run_sync_fifo({})[0]["reason"], "invalid_input")
        self.assertEqual(q.run_sync_fifo(oi([], profileId="depth64"))[0]["status"], "unknown")
        self.assertEqual(q.run_sync_fifo(oi([], initialState={}))[0]["status"], "unknown")
        bad = q.run_sync_fifo(oi([{"domain": "c"}]))
        self.assertEqual(bad[0]["status"], "unknown")

    def test_unimplemented_ip_not_run(self):
        for f in q.PENDING_FIXTURES + ("zzz",):
            r = q.run_oracle(oi([], fixtureId=f))
            self.assertEqual(q.summarize(r)["overall"], "not_run")


class Mutants(unittest.TestCase):
    ctrl = [q.result("c", "wr_accept", [], 1, 1, "pass", "match", None)]

    def mut(self, **kw):
        base = dict(id="M1", kind="rtl", baseDigest="d", changedLocation="f:1", intendedCheckpoint="wr_accept",
                    compiled=True, results=[q.result("c", "wr_accept", [], 1, 0, "fail", "mismatch", None)])
        return {**base, **kw}

    def test_killed(self):
        self.assertEqual(q.classify_mutant(self.mut(), self.ctrl)["verdict"], "killed")

    def test_compile_failure_not_killed(self):
        self.assertEqual(q.classify_mutant(self.mut(compiled=False), self.ctrl)["verdict"], "compile_error")

    def test_failed_control_invalid(self):
        bad = [q.result("c", "x", [], 1, 0, "fail", "mismatch", None)]
        self.assertEqual(q.classify_mutant(self.mut(), bad)["verdict"], "invalid")

    def test_missing_metadata_and_other_checkpoint(self):
        self.assertEqual(q.classify_mutant(self.mut(baseDigest=""), self.ctrl)["verdict"], "invalid")
        m = self.mut(intendedCheckpoint="rd_data")
        self.assertEqual(q.classify_mutant(m, self.ctrl)["verdict"], "killed_other_checkpoint")

    def test_not_run_and_survived(self):
        nr = [q.result("c", "wr_accept", [], None, None, "not_run", "x", None)]
        self.assertEqual(q.classify_mutant(self.mut(results=nr), self.ctrl)["verdict"], "not_run")
        ok = [q.result("c", "wr_accept", [], 1, 1, "pass", "match", None)]
        self.assertEqual(q.classify_mutant(self.mut(results=ok), self.ctrl)["verdict"], "survived")

    def test_separate_aggregation(self):
        v = [{"verdict": "killed"}, {"verdict": "survived"}]
        a = q.aggregate_mutants(v, ["rtl", "spec"])
        self.assertEqual((a["rtl"]["killed"], a["spec"]["killed"]), (1, 0))

    def test_scenario_candidate(self):
        s = q.scenario_candidate_status({"id": "S1"})
        self.assertEqual((s["gold"], s["executed"]), ("candidate", False))


if __name__ == "__main__":
    unittest.main()
