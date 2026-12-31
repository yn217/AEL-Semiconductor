from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import ai_quality_regression as q
from ai_quality_regression import (CAUSES, build_run_manifest, check_gold_change,
                                   classify_failure, compare_runs, dump_manifest, pair_fixtures, score)


def complete_run(run_id):
    return dict(id=run_id, targetVersion='v1', inputDigest='d1', modelVersion='model-x',
                promptVersion='p1', reproCommand='python x', unsupportedScope=['scope'],
                artifactKind='reference_implementation', goldDigest='g', metrics={'p': 1})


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
                                        'b': dict(passed=True, falsePositives=[]), 'c': dict(passed=True)})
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

    def test_measurement_manifest_keeps_complete_run(self):
        m = q.build_measurement_manifest([complete_run('r1')])
        self.assertEqual(m['excluded'], [])
        self.assertEqual(m['runs'][0]['modelVersion'], 'model-x')
        self.assertEqual(m['runs'][0]['artifactKind'], 'reference_implementation')
        self.assertEqual(m['runs'][0]['metrics'], {'p': 1})

    def test_measurement_manifest_rejects_incomplete_and_invalid_artifact(self):
        partial = complete_run('r1')
        del partial['reproCommand']
        bad_kind = dict(complete_run('r2'), artifactKind='approved')
        no_scope = dict(complete_run('r3'), unsupportedScope=[])
        m = q.build_measurement_manifest([partial, bad_kind, no_scope])
        self.assertEqual(m['runs'], [])
        self.assertEqual(m['excluded'], [
            dict(id='r1', reason='incomplete_record', missing=['reproCommand']),
            dict(id='r2', reason='incomplete_record', missing=['artifactKind']),
            dict(id='r3', reason='incomplete_record', missing=['unsupportedScope']),
        ])

    def test_measurement_manifest_excludes_demo_and_unmeasured(self):
        m = q.build_measurement_manifest([complete_run('r1'), dict(complete_run('r2'), demo=True),
                                          dict(complete_run('r3'), metrics=None)])
        self.assertEqual([r['id'] for r in m['runs']], ['r1'])
        self.assertEqual(m['excluded'], [dict(id='r2', reason='demo'),
                                         dict(id='r3', reason='not_measured')])

    def test_save_measurement_manifest_refuses_when_nothing_complete(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'manifest.json'
            with self.assertRaises(ValueError):
                q.save_measurement_manifest(p, [dict(complete_run('r1'), demo=True)])
            self.assertFalse(p.exists())

    def test_recorded_manifest_is_reference_run_not_claimed_as_product(self):
        data = q.load_manifest(ROOT / 'tests' / 'contracts' / 'ai-run-manifest.json')
        self.assertEqual(len(data['runs']), 1)
        run = data['runs'][0]
        self.assertEqual(run['artifactKind'], 'reference_implementation')
        self.assertEqual(run['metrics']['verdict'], 'NOT_RUN')
        self.assertIn('no AI model run', run['unsupportedScope'])

    def test_compare_profile_and_gold_version_mismatch_incomparable(self):
        base = dict(goldDigest='g', profileId='p1', goldVersion='1', cases={'a': dict(passed=True, falsePositives=[])})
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
        for f in q.PENDING_FIXTURES + ("zzz",) + tuple(q.ORACLE_RUNNERS):
            r = q.run_oracle(oi([], fixtureId=f))
            self.assertEqual(q.summarize(r)["overall"], "not_run")
        self.assertEqual(q.run_oracle(oi([], fixtureId="zzz"))[0]["reason"], "unknown_fixture")

    def test_oracle_version_mismatch_unknown(self):
        r = q.run_sync_fifo(oi([], oracleVersion="v0.99"))
        self.assertEqual((r[0]["status"], r[0]["reason"]), ("unknown", "oracle_version_mismatch"))

    def test_boundaries_full_and_empty(self):
        full = {"mode": "local", "queue": list(range(31))}
        r = q.run_sync_fifo(oi([ev({"wr_en": 1, "wr_data": 9}, {"wr_accept": True, "rd_accept": False}),
                                ev({"wr_en": 1, "wr_data": 9}, {"wr_accept": False, "rd_accept": False})],
                               initialState=full))
        self.assertEqual(q.summarize(r)["overall"], "pass")
        r = q.run_sync_fifo(oi([ev({"rd_en": 1}, {"wr_accept": False, "rd_accept": False})]))
        self.assertEqual(q.summarize(r)["overall"], "pass")
        over = {"mode": "local", "queue": list(range(33))}
        self.assertEqual(q.summarize(q.run_sync_fifo(oi([], initialState=over)))["environmentViolations"], 1)

    def test_reset_priority_over_requests(self):
        r = q.run_sync_fifo(oi([ev({"rst": 1, "wr_en": 1, "wr_data": 1},
                                   {"rd_valid": 0, "rd_data": 0, "wr_ptr": 0, "rd_ptr": 0})]))
        self.assertEqual(q.summarize(r)["overall"], "pass")

    def test_tbd_assumptions_unknown(self):
        r = q.run_sync_fifo(oi([], assumptions=["memory_non_update", "x_z"]))
        self.assertEqual([x["status"] for x in r], ["unknown", "unknown"])


def aev(dom, inputs, obs, edge=0, phase="sample"):
    return {"domain": dom, "edge": edge, "phase": phase, "inputs": inputs, "observedHandshake": obs}


def aoi(events, fid, **kw):
    return oi(events, fixtureId=fid, **kw)


def statuses(r):
    return [x["status"] for x in r]


class AsyncFifo(unittest.TestCase):
    def run_(self, events, **kw):
        return q.run_async_fifo(aoi(events, "async_fifo", **kw))

    def test_write_then_read_with_gray(self):
        r = self.run_([
            aev("wclk", {"wr_en": 1, "wr_data": 7}, {"wr_accept": True, "full": False, "wr_gray": 1, "sync_stages": 2}, edge=0),
            aev("rclk", {"rd_en": 1}, {"rd_accept": True, "rd_data": 7, "empty": False, "rd_gray": 1}, edge=1),
        ])
        self.assertEqual(q.summarize(r)["overall"], "pass")

    def test_simultaneous_edge_uses_common_pre(self):
        # 空のpreで同時edge: readは未受理writeを受け取れない
        r = self.run_([
            aev("wclk", {"wr_en": 1, "wr_data": 7}, {"wr_accept": True}, edge=0),
            aev("rclk", {"rd_en": 1}, {"rd_accept": True, "rd_data": 7}, edge=0),
        ])
        s = {x["checkpointId"]: x["status"] for x in r}
        self.assertEqual(s["rd_accept"], "fail")

    def test_conservative_suppression_allowed_but_unflagged_reject_fails(self):
        cons = self.run_([aev("wclk", {"wr_en": 1, "wr_data": 1}, {"wr_accept": False, "full": True})])
        self.assertEqual(q.summarize(cons)["overall"], "pass")
        bad = self.run_([aev("wclk", {"wr_en": 1, "wr_data": 1}, {"wr_accept": False, "full": False})])
        self.assertEqual(q.summarize(bad)["overall"], "fail")
        unk = self.run_([aev("wclk", {"wr_en": 1, "wr_data": 1}, {"wr_accept": False})])
        self.assertEqual(q.summarize(unk)["overall"], "unknown")

    def test_full_boundary_and_flag_clear_while_full(self):
        init = {"mode": "local", "queue": list(range(32))}
        ok = self.run_([aev("wclk", {"wr_en": 1, "wr_data": 1}, {"wr_accept": False, "full": True})], initialState=init)
        self.assertEqual(q.summarize(ok)["overall"], "pass")
        over = self.run_([aev("wclk", {"wr_en": 1, "wr_data": 1}, {"wr_accept": True, "full": False})], initialState=init)
        self.assertEqual(set(statuses(over)), {"fail"})

    def test_empty_underflow_fails(self):
        r = self.run_([aev("rclk", {"rd_en": 1}, {"rd_accept": True, "rd_data": 0, "empty": False})])
        self.assertIn("fail", statuses(r))

    def test_gray_must_follow_binary_xor(self):
        w = lambda g: self.run_([aev("wclk", {"wr_en": 1, "wr_data": 1}, {"wr_accept": True, "wr_gray": g})])
        self.assertEqual(q.summarize(w(1))["overall"], "pass")
        self.assertEqual(q.summarize(w(2))["overall"], "fail")

    def test_structure_checks(self):
        r = self.run_([aev("wclk", {}, {"sync_stages": 1, "first_stage_used": True})])
        self.assertEqual({x["checkpointId"]: x["status"] for x in r if x["checkpointId"] != "wr_accept"},
                         {"sync_stages": "fail", "first_stage_used": "fail"})

    def test_reset_priority_and_discard(self):
        r = self.run_([
            aev("wclk", {"wr_en": 1, "wr_data": 4}, {"wr_accept": True}, edge=0),
            aev("wclk", {"arst_n": 0, "wr_en": 1, "wr_data": 4}, {"wr_gray": 0}, edge=1),
            aev("rclk", {"arst_n": 0}, {"rd_gray": 0, "rd_valid": 0, "rd_data": 0}, edge=1),
            aev("rclk", {"rd_en": 1}, {"rd_accept": False, "empty": True}, edge=2),
        ])
        self.assertEqual(q.summarize(r)["overall"], "pass")

    def test_tbd_items_unknown_not_invented(self):
        r = self.run_([], assumptions=["flag_release_cycle", "stopped_clock_deadline", "cdc_physical"])
        self.assertEqual(statuses(r), ["unknown"] * 3)
        self.assertNotEqual(q.summarize(r)["overall"], "pass")

    def test_invalid_inputs(self):
        self.assertEqual(statuses(self.run_([], profileId="x")), ["unknown"])
        self.assertEqual(statuses(self.run_([], oracleVersion="v0")), ["unknown"])
        bad_order = [aev("wclk", {}, {}, edge=0, phase="post"), aev("rclk", {}, {}, edge=0, phase="pre")]
        self.assertEqual(self.run_(bad_order)[0]["reason"], "invalid_phase_order")
        env = self.run_([aev("wclk", {"wr_en": 1, "wr_data": 999}, {"wr_accept": True})])
        self.assertEqual(q.summarize(env)["environmentViolations"], 1)
        self.assertEqual(statuses(q.run_async_fifo(oi([], fixtureId="sync_fifo"))), ["unknown"])

    def test_unobserved_accept_stops_ledger(self):
        r = self.run_([aev("wclk", {"wr_en": 1, "wr_data": 1}, {}), aev("rclk", {"rd_en": 1}, {"rd_accept": False}, edge=1)])
        self.assertEqual(r[-1]["reason"], "ledger_unknown_after_unobserved_accept")
        self.assertNotIn("pass", statuses(r)[-1:])


def xev(inputs, obs):
    return {"domain": "clk", "edge": 0, "phase": "sample", "inputs": inputs, "observedHandshake": obs}


class AxiArbiter(unittest.TestCase):
    PAY = [{"id": 1, "addr": 16, "len": 1}, {"id": 2, "addr": 32, "len": 0}]

    def run_(self, events, fill=True, **kw):
        if fill:
            for e in events:
                if not e["inputs"].get("rst"):
                    e["observedHandshake"] = {"awready": [0, 0], "wready": [0, 0], **e["observedHandshake"]}
        return q.run_axi_write_arbiter(aoi(events, "axi_write_arbiter", **kw))

    def aw_first(self, sel_ready, awvalid=(1, 1)):
        return xev({"awvalid": list(awvalid), "aw": self.PAY}, {"awready": sel_ready, "t_awvalid": False, "wready": [0, 0]})

    def test_round_robin_and_full_transaction(self):
        ev = [
            self.aw_first([1, 0]),
            xev({"awvalid": [0, 0], "target": {"awready": 0}}, {"t_awvalid": True, "t_aw": self.PAY[0], "awready": [0, 0], "wready": [0, 0]}),
            xev({"wvalid": [1, 0], "target": {"awready": 1}}, {"t_awvalid": True, "t_aw": self.PAY[0], "wready": [0, 0]}),
            xev({"wvalid": [1, 1], "wlast": [0, 0], "target": {"wready": 1}}, {"wready": [1, 0]}),
            xev({"wvalid": [1, 0], "wlast": [1, 0], "target": {"wready": 1}}, {"wready": [1, 0]}),
            xev({"bready": [0, 0], "target": {"bvalid": 1, "bid": 1}}, {"bvalid": [1, 0], "t_bready": False, "wready": [0, 0], "awready": [0, 0]}),
            xev({"bready": [1, 0], "target": {"bvalid": 1, "bid": 1}}, {"bvalid": [1, 0], "t_bready": True, "wready": [0, 0], "awready": [0, 0]}),
            xev({"awvalid": [1, 1], "aw": self.PAY}, {"awready": [0, 1], "t_awvalid": False, "wready": [0, 0]}),
        ]
        r = self.run_(ev)
        self.assertEqual(q.summarize(r)["overall"], "pass", [x for x in r if x["status"] != "pass"])

    def test_two_requesters_granted_fails(self):
        r = self.run_([self.aw_first([1, 1])])
        self.assertEqual(q.summarize(r)["overall"], "fail")

    def test_w_before_target_aw_must_not_be_accepted(self):
        r = self.run_([self.aw_first([1, 0]),
                       xev({"wvalid": [1, 0], "target": {"awready": 0}}, {"t_awvalid": True, "t_aw": self.PAY[0], "wready": [1, 0]})])
        self.assertIn(("w_accept[0]", "fail"), [(x["checkpointId"], x["status"]) for x in r])

    def test_non_owner_ready_and_wlast_alone_does_not_release(self):
        pre = [self.aw_first([1, 0]), xev({"target": {"awready": 1}}, {"t_awvalid": True, "t_aw": self.PAY[0]})]
        bad = self.run_(pre + [xev({"wvalid": [1, 1], "target": {"wready": 1}}, {"wready": [1, 1]})])
        self.assertEqual(q.summarize(bad)["overall"], "fail")
        hold = self.run_(pre + [xev({"wvalid": [1, 0], "wlast": [0, 0], "target": {"wready": 0}}, {"wready": [0, 0]}),
                                xev({"wvalid": [1, 0], "wlast": [0, 0], "target": {"wready": 1}}, {"wready": [1, 0]}),
                                xev({"wvalid": [1, 0], "wlast": [1, 0], "target": {"wready": 0}}, {"wready": [0, 0]}),
                                xev({"wvalid": [1, 0], "wlast": [1, 0], "target": {"wready": 1}}, {"wready": [1, 0]}),
                                xev({"bready": [0, 0], "target": {"bvalid": 0}}, {"bvalid": [0, 0], "t_bready": False,
                                                                                  "wready": [0, 0], "awready": [0, 0]})])
        self.assertEqual(q.summarize(hold)["overall"], "pass", [x for x in hold if x["status"] != "pass"])

    def test_wlast_violation_is_environment_and_stops(self):
        pre = [self.aw_first([1, 0]), xev({"target": {"awready": 1}}, {"t_awvalid": True, "t_aw": self.PAY[0]})]
        r = self.run_(pre + [xev({"wvalid": [1, 0], "wlast": [1, 0], "target": {"wready": 1}}, {"wready": [1, 0]}),
                             xev({}, {})])
        s = q.summarize(r)
        self.assertEqual(s["environmentViolations"], 1)
        self.assertEqual(r[-1]["status"], "unknown")

    def test_bid_mismatch_environment_violation(self):
        pre = [self.aw_first([0, 1], (0, 1)), xev({"target": {"awready": 1}}, {"t_awvalid": True, "t_aw": self.PAY[1]}),
               xev({"wvalid": [0, 1], "wlast": [0, 1], "target": {"wready": 1}}, {"wready": [0, 1]})]
        r = self.run_(pre + [xev({"bready": [0, 1], "target": {"bvalid": 1, "bid": 9}},
                                 {"bvalid": [0, 1], "t_bready": True, "wready": [0, 0], "awready": [0, 0]})])
        self.assertEqual(q.summarize(r)["environmentViolations"], 1)

    def test_reset_and_tbd_and_invalid(self):
        r = self.run_([self.aw_first([1, 0]), xev({"rst": 1}, {"t_awvalid": False}), self.aw_first([1, 0])],
                      assumptions=["violation_recovery", "full_axi_compliance"])
        self.assertEqual(statuses(r)[-2:], ["unknown", "unknown"])
        self.assertNotIn("fail", statuses(r))
        self.assertEqual(statuses(self.run_([], initialState={"mode": "local"})), ["unknown"])
        self.assertEqual(statuses(self.run_([], oracleVersion="x")), ["unknown"])
        self.assertEqual(statuses(self.run_([], profileId="x")), ["unknown"])

    def test_unobserved_is_unknown(self):
        r = self.run_([xev({"awvalid": [1, 0], "aw": self.PAY}, {})], fill=False)
        self.assertEqual(q.summarize(r)["overall"], "unknown")


class L2Mshr(unittest.TestCase):
    def run_(self, events, **kw):
        return q.run_l2_mshr(aoi(events, "l2_mshr", **kw))

    @staticmethod
    def e(req=None, refill=None, cmd_ready=0, resp_ready=0, **obs):
        inp = {"cmd_ready": cmd_ready, "resp_ready": resp_ready}
        if req:
            inp["req"] = {"valid": 1, **req}
        if refill:
            inp["refill"] = {"valid": 1, **refill}
        return xev(inp, obs)

    def test_alloc_merge_refill_response(self):
        e = self.e
        r = self.run_([
            e({"id": 1, "line": 10}, req_accept=True, alloc_entry=0, cmd_valid=False, resp_valid=False),
            e({"id": 2, "line": 10}, cmd_ready=1, req_accept=True, cmd_valid=True, cmd_entry=0, resp_valid=False),
            e({"id": 3, "line": 10}, req_accept=False, cmd_valid=False, resp_valid=False),
            e(refill={"entry": 0, "data": 99}, cmd_valid=False, resp_valid=False),
            e(resp_ready=1, cmd_valid=False, resp_valid=True, resp_id=1, resp_data=99),
            e(resp_ready=1, cmd_valid=False, resp_valid=True, resp_id=2, resp_data=99),
            e({"id": 4, "line": 10}, req_accept=True, alloc_entry=0, cmd_valid=False, resp_valid=False),
        ])
        self.assertEqual(q.summarize(r)["overall"], "pass", [x for x in r if x["status"] != "pass"])

    def test_fifth_distinct_line_stalls_and_same_bank_not_line_match(self):
        ev = [self.e({"id": k, "line": 2 * k}, req_accept=True, cmd_valid=k > 0, cmd_entry=k - 1, resp_valid=False)
              for k in range(4)]
        ev.append(self.e({"id": 9, "line": 100}, req_accept=False, cmd_valid=True, cmd_entry=0, resp_valid=False))
        r = self.run_(ev)
        reqs = [x["status"] for x in r if x["checkpointId"] == "req_accept"]
        self.assertEqual(reqs, ["pass"] * 5)

    def test_respond_same_line_stalls_and_pre_free_only(self):
        e = self.e
        base = [e({"id": 1, "line": 10}, req_accept=True, cmd_valid=False, resp_valid=False),
                e(cmd_ready=1, cmd_valid=True, cmd_entry=0, resp_valid=False),
                e(refill={"entry": 0, "data": 5}, cmd_valid=False, resp_valid=False)]
        r = self.run_(base + [e({"id": 2, "line": 10}, resp_ready=1, req_accept=True, cmd_valid=False,
                                resp_valid=True, resp_id=1, resp_data=5)])
        self.assertIn(("req_accept", "fail"), [(x["checkpointId"], x["status"]) for x in r])

    def test_merge_and_refill_same_edge_response_includes_merged(self):
        e = self.e
        r = self.run_([e({"id": 1, "line": 3}, req_accept=True, cmd_valid=False, resp_valid=False),
                       e(cmd_ready=1, cmd_valid=True, cmd_entry=0, resp_valid=False),
                       e({"id": 2, "line": 3}, refill={"entry": 0, "data": 7}, req_accept=True, cmd_valid=False, resp_valid=False),
                       e(resp_ready=1, resp_valid=True, resp_id=1, resp_data=7, cmd_valid=False),
                       e(resp_ready=1, resp_valid=True, resp_id=2, resp_data=7, cmd_valid=False)])
        self.assertEqual(q.summarize(r)["overall"], "pass", [x for x in r if x["status"] != "pass"])

    def test_response_and_command_hold_under_stall(self):
        e = self.e
        r = self.run_([e({"id": 1, "line": 3}, req_accept=True, cmd_valid=False, resp_valid=False),
                       e(cmd_valid=True, cmd_entry=0, resp_valid=False),
                       e(cmd_valid=True, cmd_entry=0, resp_valid=False)])
        self.assertEqual(q.summarize(r)["overall"], "pass")
        r = self.run_([e({"id": 1, "line": 3}, req_accept=True, cmd_valid=False, resp_valid=False),
                       e(cmd_ready=1, cmd_valid=True, cmd_entry=0, resp_valid=False),
                       e(refill={"entry": 0, "data": 7}, cmd_valid=False, resp_valid=False),
                       e(resp_valid=True, resp_id=1, resp_data=7, cmd_valid=False),
                       e(resp_valid=True, resp_id=1, resp_data=8, cmd_valid=False)])
        self.assertEqual(q.summarize(r)["overall"], "fail")

    def test_unknown_refill_is_environment_violation(self):
        r = self.run_([self.e(refill={"entry": 2, "data": 1}, cmd_valid=False, resp_valid=False)])
        self.assertEqual(q.summarize(r)["environmentViolations"], 1)

    def test_alloc_policy_is_proposal_unknown_and_rr_unspecified(self):
        e = self.e
        r = self.run_([e({"id": 1, "line": 1}, req_accept=True, alloc_entry=2, cmd_valid=False, resp_valid=False)])
        self.assertIn(("alloc_entry", "unknown"), [(x["checkpointId"], x["status"]) for x in r])
        r = self.run_([e({"id": 1, "line": 1}, req_accept=True, cmd_valid=False, resp_valid=False),
                       e({"id": 2, "line": 2}, req_accept=True, cmd_valid=True, cmd_entry=0, resp_valid=False),
                       e(cmd_valid=True, cmd_entry=1, resp_valid=False)])
        self.assertIn(("cmd_entry", "fail"), [(x["checkpointId"], x["status"]) for x in r])

    def test_reset_tbd_and_invalid(self):
        e = self.e
        r = self.run_([e({"id": 1, "line": 1}, req_accept=True, cmd_valid=False, resp_valid=False), xev({"rst": 1}, {}),
                       e({"id": 2, "line": 1}, req_accept=True, cmd_valid=False, resp_valid=False)],
                      assumptions=["fairness_bound", "reset_response_discard"])
        self.assertEqual(statuses(r)[-2:], ["unknown", "unknown"])
        self.assertEqual(statuses(self.run_([], profileId="x")), ["unknown"])
        self.assertEqual(statuses(self.run_([], oracleVersion="x")), ["unknown"])
        self.assertEqual(statuses(self.run_([], initialState={"mode": "local"})), ["unknown"])
        self.assertEqual(self.run_([e({"id": 1, "line": 1})])[0]["status"], "unknown")


class Noc(unittest.TestCase):
    def run_(self, events, **kw):
        return q.run_noc(aoi(events, "noc", **kw))

    @staticmethod
    def e(fronts=(), out_ready=0, returns=(0, 0), **obs):
        return xev({"fronts": list(fronts), "out_ready": out_ready, "returns": list(returns)}, obs)

    @staticmethod
    def f(i, vc, kind):
        return {"input": i, "vc": vc, "kind": kind, "data": 0}

    def test_single_send_updates_credit_and_pop(self):
        r = self.run_([self.e([self.f(0, 0, "single")], 1, out_valid=True, out_input=0, out_vc=0, pop=[[0, 0]], credit=[3, 4])])
        self.assertEqual(q.summarize(r)["overall"], "pass")

    def test_credit_exhaustion_blocks_and_same_edge_return_does_not_help(self):
        ev = []
        for k in range(4):
            ev.append(self.e([self.f(0, 0, "single")], 1, out_valid=True, out_input=0, out_vc=0, pop=[[0, 0]], credit=[3 - k, 4]))
        ev.append(self.e([self.f(0, 0, "single")], 1, returns=(1, 0), out_valid=False, pop=[], credit=[1, 4]))
        ev.append(self.e([self.f(0, 0, "single")], 1, out_valid=True, out_input=0, out_vc=0, pop=[[0, 0]], credit=[0, 4]))
        r = self.run_(ev)
        self.assertEqual(q.summarize(r)["overall"], "pass", [x for x in r if x["status"] != "pass"])
        bad = self.run_(ev[:4] + [self.e([self.f(0, 0, "single")], 1, returns=(1, 0), out_valid=True, out_input=0, out_vc=0,
                                         pop=[[0, 0]], credit=[0, 4])])
        self.assertEqual(q.summarize(bad)["overall"], "fail")

    def test_packet_lock_no_interleave_and_tail_releases(self):
        e, f = self.e, self.f
        r = self.run_([
            e([f(0, 0, "head")], 1, out_valid=True, out_input=0, out_vc=0, pop=[[0, 0]], credit=[3, 4]),
            e([f(1, 1, "single")], 1, out_valid=False, pop=[], credit=[3, 4]),
            e([f(0, 0, "body"), f(1, 1, "single")], 0, out_valid=True, out_input=0, out_vc=0, pop=[], credit=[3, 4]),
            e([f(0, 0, "tail"), f(1, 1, "single")], 1, out_valid=True, out_input=0, out_vc=0, pop=[[0, 0]], credit=[2, 4]),
            e([f(1, 1, "single")], 1, out_valid=True, out_input=1, out_vc=1, pop=[[1, 1]], credit=[2, 3]),
        ])
        self.assertEqual(q.summarize(r)["overall"], "pass", [x for x in r if x["status"] != "pass"])

    def test_interleave_fails(self):
        e, f = self.e, self.f
        r = self.run_([e([f(0, 0, "head")], 1, out_valid=True, out_input=0, out_vc=0, pop=[[0, 0]], credit=[3, 4]),
                       e([f(1, 1, "single")], 1, out_valid=True, out_input=1, out_vc=1, pop=[[1, 1]], credit=[3, 3])])
        self.assertEqual(q.summarize(r)["overall"], "fail")

    def test_vc_separate_credit_and_send_return_same_vc(self):
        e, f = self.e, self.f
        r = self.run_([e([f(0, 0, "single")], 1, returns=(0, 0), out_valid=True, out_input=0, out_vc=0, pop=[[0, 0]], credit=[3, 4]),
                       e([f(0, 0, "single")], 1, returns=(1, 0), out_valid=True, out_input=0, out_vc=0, pop=[[0, 0]], credit=[3, 4])])
        self.assertEqual(q.summarize(r)["overall"], "pass")
        r = self.run_([e([f(0, 0, "single")], 1, returns=(0, 0), out_valid=True, out_input=0, out_vc=0, pop=[[0, 0]], credit=[3, 4]),
                       e([], 0, returns=(0, 1), out_valid=False, pop=[], credit=[3, 4])])
        self.assertEqual(q.summarize(r)["environmentViolations"], 1)

    def test_illegal_credit_return_is_violation_not_saturated(self):
        r = self.run_([self.e([], 0, returns=(1, 0), out_valid=False, pop=[])])
        s = q.summarize(r)
        self.assertEqual(s["environmentViolations"], 1)
        self.assertNotEqual(s["overall"], "pass")

    def test_send_and_return_at_full_credit_reachability_unknown(self):
        r = self.run_([self.e([self.f(0, 0, "single")], 1, returns=(1, 0), out_valid=True, out_input=0, out_vc=0,
                              pop=[[0, 0]], credit=[4, 4])])
        self.assertIn("unknown", statuses(r))
        self.assertNotIn("fail", statuses(r))

    def test_stalled_head_holds_selection_and_competition_unknown(self):
        e, f = self.e, self.f
        r = self.run_([e([f(0, 0, "head"), f(1, 0, "head")], 0, out_valid=True, out_input=1, out_vc=0, pop=[], credit=[4, 4]),
                       e([f(0, 0, "head"), f(1, 0, "head")], 1, out_valid=True, out_input=1, out_vc=0, pop=[[1, 0]], credit=[3, 4])])
        self.assertNotIn("fail", statuses(r))
        self.assertIn("unknown", statuses(r))
        r = self.run_([e([f(0, 0, "head"), f(1, 0, "head")], 0, out_valid=True, out_input=1, out_vc=0, pop=[], credit=[4, 4]),
                       e([f(0, 0, "head"), f(1, 0, "head")], 0, out_valid=True, out_input=0, out_vc=0, pop=[], credit=[4, 4])])
        self.assertIn("fail", statuses(r))

    def test_body_without_owner_environment_violation_and_tbd_invalid(self):
        r = self.run_([self.e([self.f(0, 0, "body")], 1)])
        self.assertEqual(q.summarize(r)["environmentViolations"], 1)
        r = self.run_([self.e(credit=[4, 4], out_valid=False, pop=[])], assumptions=["network_deadlock_freedom"])
        self.assertEqual(statuses(r)[-1], "unknown")
        self.assertEqual(statuses(self.run_([], profileId="x")), ["unknown"])
        self.assertEqual(statuses(self.run_([], oracleVersion="x")), ["unknown"])
        self.assertEqual(statuses(self.run_([], initialState={"mode": "local"})), ["unknown"])
        self.assertEqual(set(statuses(self.run_([self.e()]))), {"unknown"})

    def test_reset_restores_credit(self):
        e, f = self.e, self.f
        r = self.run_([e([f(0, 0, "head")], 1, out_valid=True, out_input=0, out_vc=0, pop=[[0, 0]], credit=[3, 4]),
                       xev({"rst": 1}, {"credit": [4, 4]}),
                       e([f(0, 0, "single")], 1, out_valid=True, out_input=0, out_vc=0, pop=[[0, 0]], credit=[3, 4])])
        self.assertEqual(q.summarize(r)["overall"], "pass")


class ScenarioCollation(unittest.TestCase):
    def sc(self, i, ip="sync_fifo", **kw):
        base = {"id": f"S{i}", "ip": ip, "specRef": "REQ-AF-001", "specQuote": "同期遅延で受付が保守的に抑制される"}
        return {**base, **kw}

    def test_empty_is_unknown_not_complete(self):
        r = q.collate_scenarios([])
        self.assertEqual((r["status"], r["count"], r["expected"]), ("unknown", 0, 33))

    def test_quote_found_and_mismatch(self):
        ok = q.collate_scenarios([self.sc(1, "async_fifo")])
        self.assertEqual(ok["scenarios"][0]["collation"], "verified")
        self.assertEqual(ok["scenarios"][0]["gold"], "candidate")
        self.assertEqual(ok["status"], "incomplete")
        bad = q.collate_scenarios([self.sc(1, "async_fifo", specQuote="存在しない原文")])
        self.assertEqual(bad["scenarios"][0]["collation"], "mismatch")
        self.assertEqual(q.collate_scenarios([self.sc(1, "async_fifo", specRef="REQ-ZZZ-9")])["scenarios"][0]["reason"],
                         "specRef_not_in_spec")
        self.assertEqual(q.collate_scenarios([self.sc(1, "async_fifo", specDigest="0")])["scenarios"][0]["reason"],
                         "spec_digest_changed")

    def test_unknown_when_no_quote_and_bad_ip_and_duplicate(self):
        r = q.collate_scenarios([self.sc(1, "async_fifo", specQuote=""), self.sc(2, "zzz"), self.sc(2, "noc")])
        self.assertEqual([x["collation"] for x in r["scenarios"]], ["unknown", "mismatch", "mismatch"])

    def test_all_five_ips_and_33_required_for_verified(self):
        quotes = {"sync_fifo": ("REQ-", None)}
        import re
        from pathlib import Path
        root = Path(__file__).resolve().parents[2]
        rows = []
        ips = list(q.SCENARIO_SPECS)
        for n in range(33):
            ip = ips[n % 5]
            text = (root / q.SCENARIO_SPECS[ip]).read_text(encoding="utf-8")
            first = next(l for l in text.splitlines() if l.startswith("### REQ-") or l.startswith("# "))
            ref = re.search(r"REQ-[A-Z]+-\d+", first)
            rows.append({"id": f"S{n}", "ip": ip, "specRef": ref.group(0) if ref else first.lstrip("# ").split()[0],
                         "specQuote": first.lstrip("# ")})
        full = q.collate_scenarios(rows)
        self.assertEqual((full["status"], full["count"], full["missingIps"]), ("candidates_verified", 33, []))
        self.assertTrue(all(s["gold"] == "candidate" and not s["executed"] for s in full["scenarios"]))
        self.assertEqual(q.collate_scenarios(rows[:32])["status"], "incomplete")
        self.assertEqual(q.collate_scenarios(rows, root="nonexistent-dir")["status"], "incomplete")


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
