"""Acceptance tests for docs/91 (SOL-D01..D09, SYS-91-01..04). Expectations come from the spec and
tests/contracts/analysis-engine-cases.json plus brute-force oracles, not from solver output.
Unimplemented behaviour is left as a failing test (no skip/xfail)."""
from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import bounded_solver
import solver_reachability as solver_contract
from bounded_solver import solve, reach, SolverCache

CASES = {c['id']: c for c in json.loads((ROOT / 'tests/contracts/analysis-engine-cases.json').read_text('utf-8'))['solver']}
X = dict(type='Int', min=0, max=7)


def task(kind, queries, **extra):
    return dict(id='T', kind=kind, variables={'x': X}, queries=queries, **extra)


def counter(bound, initial=0, target=3, **extra):
    return dict(id='R', states={'s': dict(type='Int', min=0, max=5)}, initial=[f's == {initial}'],
                transition=['(s == 0 && next_s == 1) || (s == 1 && next_s == 2) || (s == 2 && next_s == 3) || (s == 3 && next_s == 4)'], target=f's == {target}', bound=bound, **extra)


def solver_task(**extra):
    base = dict(id='ST', kind='satisfiability', snapshotId='S1', profileId='P1', modelDigest='m',
                queryExprRef='q', assumptions=[], timeoutMs=5000, resourceLimit=100000, adapterVersion='a1')
    return dict(base, **extra)


class SolverAcceptance(unittest.TestCase):
    def test_overlap_witness_pair_and_forged_witness(self):
        t = task('overlap', ['x < 3', 'x == 1', 'x > 3'])
        result = solve(t)
        self.assertEqual((result['status'], result['witness']), ('sat', {'x': 1}))
        self.assertEqual(solver_contract.validate_witness(t, result)['status'], 'sat')
        forged = dict(result, witness={'x': 2})
        self.assertEqual(solver_contract.validate_witness(t, forged)['status'], 'error')

    def test_run_task_gate_refuses_unsupported_operator_before_solving(self):
        models = {'m': dict(variables={'x': X}, domain=[])}
        refused = solver_contract.run_task(solver_task(kind='satisfiability'), {'q': 'x + 1 == 2'}, models)
        self.assertEqual(refused['status'], 'unsupported')
        self.assertIsNone(refused['witness'])
        self.assertEqual(solver_contract.run_task(solver_task(kind='satisfiability'), {'q': 'x == 2'}, models)['status'], 'sat')

    def test_run_task_result_is_saved_and_replayed_or_refused_when_tampered(self):
        import tempfile
        models = {'m': dict(variables={'x': X}, domain=[])}
        result = solver_contract.run_task(solver_task(kind='satisfiability'), {'q': 'x == 2'}, models)
        with tempfile.TemporaryDirectory() as folder:
            saved = bounded_solver.save_run(folder, result)
            self.assertTrue(bounded_solver.replay(bounded_solver.load_run(saved))['reproduced'])
            tampered = dict(result, status='unsat', witness=None)
            with self.assertRaises(ValueError):
                bounded_solver.save_run(folder, tampered)

    def test_solver_table_is_separate_from_simulation(self):
        result = reach(counter(3))
        table = solver_contract.witness_table({}, result)
        self.assertEqual((table['lane'], table['origin'], table['simulated'], table['evidence']),
                         ('solver_witness', 'solver', False, False))
        self.assertEqual([r['s'] for r in table['rows']], [0, 1, 2, 3])
        self.assertIsNone(solver_contract.witness_table({}, reach(counter(2))))

    def test_sol_d01_inconsistent_assumption_blocks_coverage_pass(self):
        bad = solve(task('gap', ['x < 4', 'x >= 4'], assumptions=[dict(id='A', expr='x > 9', reviewState='approved')]))
        self.assertEqual(bad['assumptionStatus'], 'inconsistent')
        self.assertFalse(bad['downstreamCoverageAllowed'])
        self.assertIn('EMPTY_LEGAL_REGION', [d['code'] for d in bad['diagnostics']])
        good = solve(task('gap', ['x < 4', 'x >= 4'], assumptions=[dict(id='A', expr='x > 1', reviewState='approved')]))
        self.assertEqual((good['status'], good['assumptionStatus']), ('unsat', 'consistent'))
        self.assertTrue(good['downstreamCoverageAllowed'])

    def test_sol_d02_complete_partition(self):
        c = CASES['SOL-D02']['conditions']
        self.assertEqual([solve(task(k, c))['status'] for k in ('overlap', 'gap')], ['unsat', 'unsat'])
        self.assertEqual(solve(task('overlap', ['x < 4', 'x >= 3']))['status'], 'sat')  # fault: overlap
        overlap = solve(task('overlap', ['x < 4', 'x >= 3']))
        hole = solve(task('gap', ['x < 4', 'x > 5']))
        self.assertEqual(overlap['witness'], dict(x=3))
        self.assertEqual(hole['witness'], dict(x=4))
        self.assertEqual([x for x in range(8) if x < 4 and x >= 3], [3])
        self.assertEqual([x for x in range(8) if not (x < 4 or x > 5)], [4, 5])

    def test_sol_d03_hole_at_3(self):
        got = solve(task('gap', CASES['SOL-D03']['conditions']))
        self.assertEqual((got['status'], got['witness']), ('sat', dict(x=3)))
        self.assertEqual(solve(task('gap', ['x < 3', 'x >= 3']))['status'], 'unsat')

    def test_sol_d04_inclusion_is_directional(self):
        self.assertEqual(solve(task('inclusion', ['x < 2', 'x < 4']))['status'], 'unsat')
        back = solve(task('inclusion', ['x < 4', 'x < 2']))
        self.assertEqual((back['status'], back['witness']), ('sat', dict(x=2)))
        self.assertEqual(solve(task('equivalence', ['x < 2', 'x < 4']))['status'], 'sat')
        self.assertEqual(solve(task('equivalence', ['x < 2', '!(x >= 2)']))['status'], 'unsat')

    def test_sol_d05_bound_2_unreached_bound_3_reached(self):
        self.assertEqual(reach(counter(2))['status'], 'unsat')
        got = reach(counter(3))
        self.assertEqual((got['status'], got['length']), ('sat', 3))
        self.assertEqual([w['s'] for w in got['witness']], [0, 1, 2, 3])
        self.assertEqual(reach(counter(5))['length'], 3)  # earlier arrival is not missed

    def test_sol_d06_initial_is_target(self):
        got = reach(counter(0, initial=0, target=0))
        self.assertEqual((got['status'], got['length']), ('sat', 0))
        self.assertEqual(reach(counter(0, initial=0, target=1))['status'], 'unsat')

    def test_sol_d07_timeout_and_unsupported_are_undecided(self):
        big = solve(task('satisfiability', ['x < 4'], maxAssignments=2))
        self.assertEqual(big['status'], 'timeout')
        self.assertEqual(solve(task('satisfiability', ['y < 4']))['status'], 'unknown')
        self.assertEqual(reach(counter(3, maxAssignments=2))['status'], 'timeout')
        arithmetic = dict(counter(3), transition=['next_s == s << 1'])  # unsupported syntax is not 'unreachable'
        self.assertEqual(reach(arithmetic)['status'], 'unknown')
        cache = SolverCache()
        t = dict(task('satisfiability', ['x < 4'], maxAssignments=2), snapshotId='S', profileId='P')
        self.assertFalse(cache.put(t, solve(t)))
        self.assertIsNone(cache.get(t))

    def test_sol_d08_cache_rejects_other_version(self):
        cache = SolverCache()
        t = dict(task('overlap', ['x < 4', 'x >= 4']), snapshotId='S1', profileId='P1')
        self.assertFalse(cache.solve(t)['cached'])
        self.assertTrue(cache.solve(t)['cached'])
        for other in (dict(t, snapshotId='S2'), dict(t, profileId='P2'), dict(t, queries=['x < 4', 'x >= 5'])):
            self.assertIsNone(cache.get(other))
        with self.assertRaises(ValueError):
            cache.get(task('overlap', ['x < 4', 'x >= 4']))

    def test_sol_d09_counterexample_is_not_execution_evidence(self):
        got = solve(task('gap', ['x < 3', 'x > 3']))
        self.assertEqual(got['status'], 'sat')
        for key in ('evidence', 'evidenceRef', 'verified', 'passed', 'executionEvidence'):
            self.assertNotIn(key, got)
        self.assertEqual(got['scope'], 'bounded')

    def test_sys_91_01_outcomes_are_distinguished(self):
        a = solve(task('gap', ['x < 4', 'x >= 4'], assumptions=[dict(id='A', expr='x > 9', reviewState='approved')]))
        w = solve(task('gap', ['x < 3', 'x > 3']))
        u = solve(task('gap', ['x < 4', 'x >= 4']))
        t = solve(task('gap', ['x < 4', 'x >= 4'], maxAssignments=1))
        self.assertEqual([(r['status'], r['assumptionStatus']) for r in (a, w, u)],
                         [('unsat', 'inconsistent'), ('sat', 'consistent'), ('unsat', 'consistent')])
        self.assertEqual(t['status'], 'timeout')
        self.assertTrue(all(r['scope'] == 'bounded' for r in (a, w, u, t)))

    def test_sys_91_02_mixed_snapshot_or_profile_rejected(self):
        cache = SolverCache()
        t = dict(task('gap', ['x < 3', 'x > 3']), snapshotId='S1', profileId='P1')
        cache.solve(t)
        self.assertIsNone(cache.get(dict(t, snapshotId='S2')))
        self.assertIsNone(cache.get(dict(t, profileId='P2')))
        self.assertEqual(cache.invalidate(snapshot_id='S1'), 1)
        self.assertIsNone(cache.get(t))

    def test_cancel_returns_canceled_not_unsat(self):
        got = solve(task('gap', ['x < 4', 'x >= 4']), cancel=lambda: True)
        self.assertEqual((got['status'], got['witness']), ('canceled', None))
        self.assertNotEqual(got['assumptionStatus'], 'consistent')
        self.assertEqual(reach(counter(3), cancel=lambda: True)['status'], 'canceled')
        self.assertEqual(solve(task('gap', ['x < 4', 'x >= 4']), cancel=lambda: False)['status'], 'unsat')
        cache = SolverCache()
        t = dict(task('gap', ['x < 4', 'x >= 4']), snapshotId='S', profileId='P')
        self.assertFalse(cache.put(t, solve(t, cancel=lambda: True)))

    def test_reproduction_replays_to_same_result(self):
        t = task('gap', ['x < 3', 'x > 3'])
        got = solve(t)
        rep = got['reproduction']
        self.assertEqual(rep['inputDigest'], got['inputDigest'])
        self.assertEqual(solve(rep['task'])['witness'], got['witness'])
        r = reach(counter(3))
        self.assertEqual(reach(r['reproduction']['task'])['witness'], r['witness'])

    def test_invalid_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            solve(task('satisfiability', ['x < 1', 'x < 2']))
        with self.assertRaises(ValueError):
            reach(dict(counter(3), bound=True))
        with self.assertRaises(ValueError):
            reach(dict(counter(3), bound=65))

    def test_sys_91_03_failure_cancel_unsupported_explicit(self):
        with self.assertRaises(ValueError):
            solve(dict(task('gap', ['x < 3']), kind='bogus'))
        with self.assertRaises(ValueError):
            solve(dict(id='T', kind='satisfiability', variables={'x': dict(type='Real')}, queries=['x < 1']))
        with self.assertRaises(ValueError):
            reach(dict(counter(3), bound=-1))
        t = task('gap', ['x < 3', 'x > 3'])
        before = json.dumps(t, sort_keys=True)
        solve(t)
        self.assertEqual(json.dumps(t, sort_keys=True), before)  # input is not mutated
        for status in ('canceled', 'error', 'unsupported'):
            self.assertIn(status, bounded_solver.STATUSES)
        for bad_bound in ('3', 3.0, None):
            with self.assertRaises(ValueError):
                reach(dict(counter(3), bound=bad_bound))
        with self.assertRaises(ValueError):
            solve(dict(task('gap', ['x < 3']), variables={'x': dict(type='Int', min='0', max=7)}))
        unsupported = reach(dict(counter(3), domainRef=['D1', 'D2']))
        self.assertEqual((unsupported['status'], unsupported['witness']), ('unsupported', None))

    def test_sys_91_03_cancel_is_partial_and_never_unsat_or_cached(self):
        t = dict(task('gap', ['x < 4', 'x >= 4']), snapshotId='S', profileId='P')
        got = solve(t, cancel=lambda: True)
        self.assertEqual(got['status'], 'canceled')
        self.assertIn('CANCELED', [d['code'] for d in got['diagnostics']])
        self.assertFalse(got['downstreamCoverageAllowed'])
        calls = iter([False, False, True])
        partial = solve(t, cancel=lambda: next(calls))
        self.assertEqual((partial['status'], partial['scanned']), ('canceled', 2))
        cache = SolverCache()
        self.assertFalse(cache.put(t, got))
        self.assertIsNone(cache.get(t))
        self.assertEqual(reach(counter(3), cancel=lambda: True)['status'], 'canceled')
        calls = iter([False] * 10 + [True])  # 6 initial-state checks, then inside the first transition layer
        self.assertEqual(reach(counter(3), cancel=lambda: next(calls))['status'], 'canceled')
        self.assertEqual(solve(t)['status'], 'unsat')  # without cancel the same task is decided

    def test_sys_91_04_oracle_reproduction_and_evidence_saved(self):
        got = solve(task('gap', ['x < 3', 'x > 3']))
        oracle = [i for i in range(8) if not (i < 3 or i > 3)]
        self.assertEqual(oracle, [got['witness']['x']])
        self.assertEqual(solve(task('gap', ['x < 3', 'x > 3']))['inputDigest'], got['inputDigest'])
        self.assertIn('reproduction', got)
        self.assertEqual(got['reproduction']['inputDigest'], got['inputDigest'])
        self.assertTrue(got['reproduction']['steps'])
        rep = got['reproduction']
        self.assertEqual((rep['solverVersion'], rep['inputDigest']), (bounded_solver.SOLVER_VERSION, got['inputDigest']))
        self.assertTrue(rep['replay'])
        self.assertEqual(got['scanned'], 4)  # x=0..3 scanned before the hole at 3 is found
        self.assertEqual(reach(counter(3))['reproduction']['replay'], 'bounded_solver.reach(task)')

    def test_sys_91_04_saved_run_reloads_and_replays_same_format(self):
        import tempfile
        results = [solve(task('gap', ['x < 3', 'x > 3'])), solve(task('overlap', ['x < 4', 'x >= 4'])),
                   solve(task('satisfiability', ['x < 4'], maxAssignments=2)),
                   solve(task('satisfiability', ['y < 4'])), reach(counter(3)), reach(counter(2)),
                   reach(dict(counter(3), transition=['next_s == s + 1']))]
        with tempfile.TemporaryDirectory() as folder:
            for result in results:
                path = bounded_solver.save_run(folder, result)
                record = bounded_solver.load_run(path)
                self.assertEqual(record['result'], json.loads(json.dumps(result)))
                self.assertEqual(set(record), {'recordVersion', 'savedAt', 'result'})
                again = bounded_solver.replay(record)
                self.assertTrue(again['reproduced'], result['status'])
            self.assertEqual(len(list(Path(folder).glob('*.json'))), len({(r['inputDigest'], r['status']) for r in results}))
            self.assertEqual(list(Path(folder).glob('*.tmp')), [])

    def test_sys_91_04_replay_detects_tampering_and_version_change(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = bounded_solver.save_run(folder, solve(task('gap', ['x < 3', 'x > 3'])))
            record = bounded_solver.load_run(path)
            forged = json.loads(json.dumps(record))
            forged['result']['witness'] = dict(x=5)
            self.assertFalse(bounded_solver.replay(forged)['reproduced'])
            old = json.loads(json.dumps(record))
            old['result']['reproduction']['solverVersion'] = 'enum-0'
            self.assertEqual(bounded_solver.replay(old)['reason'], 'SOLVER_VERSION_DIFFERS')
            path.write_text('{"recordVersion": "other", "result": {}}', encoding='utf-8')
            with self.assertRaises(ValueError):
                bounded_solver.load_run(path)
        for bad in ({}, dict(status='sat'), dict(status='bogus', reproduction={})):
            with self.assertRaises(ValueError):
                bounded_solver.save_run('unused-never-created', bad)

    def test_sys_91_04_hand_written_or_altered_result_is_not_saved_as_run(self):
        import tempfile
        genuine = solve(task('gap', ['x < 3', 'x > 3']))
        handwritten = dict(status='sat', reproduction={}, solverVersion=bounded_solver.SOLVER_VERSION,
                           inputDigest='a' * 64, witness=dict(x=3))
        altered = dict(genuine, inputDigest='b' * 64)
        with tempfile.TemporaryDirectory() as folder:
            self.assertTrue(bounded_solver.save_run(folder, genuine).is_file())
            for bad in (handwritten, altered, dict(genuine, solverVersion='enum-0', reproduction=dict(genuine['reproduction'], solverVersion='enum-1'))):
                with self.assertRaises(ValueError):
                    bounded_solver.save_run(folder, bad)
            self.assertEqual(len(list(Path(folder).glob('run-*.json'))), 1)

    def test_sys_91_02_task_and_model_scope_must_agree(self):
        model = dict(variables={'x': X}, domain=[], snapshotId='S1', profileId='P1')
        exprs = {'q': 'x < 3'}
        self.assertEqual(solver_contract.run_task(solver_task(), exprs, {'m': model})['status'], 'sat')
        for other in (dict(model, snapshotId='S2'), dict(model, profileId='P2')):
            got = solver_contract.run_task(solver_task(), exprs, {'m': other})
            self.assertEqual((got['status'], got['witness']), ('unknown', None))
            self.assertIn('MODEL_SCOPE_MISMATCH', [d['code'] for d in got['diagnostics']])

    def test_sys_91_03_failed_runs_leave_canonical_records_and_inputs_unchanged(self):
        import tempfile
        exprs = {'q': 'x < 3', 'bad': 'x <'}
        models = {'m': dict(variables={'x': X}, domain=[], snapshotId='S1', profileId='P1')}
        failing = [solver_task(resourceLimit=2), solver_task(queryExprRef='missing'),
                   dict(solver_task(), kind='invariant_bounded', transitionModelRef='r', bound=1),
                   dict(solver_task(), timeoutMs=-1)]
        before_inputs = json.dumps([exprs, models], sort_keys=True)
        outcomes = [solver_contract.run_task(t, exprs, models, cancel=lambda: True) for t in failing]
        outcomes += [solver_contract.run_task(t, exprs, models) for t in failing]
        self.assertEqual({r['status'] for r in outcomes}, {'canceled', 'timeout', 'unknown', 'unsupported', 'error'})
        self.assertEqual(json.dumps([exprs, models], sort_keys=True), before_inputs)
        with tempfile.TemporaryDirectory() as folder:
            canonical = bounded_solver.save_run(folder, solve(task('gap', ['x < 3', 'x > 3'])))
            kept = canonical.read_bytes()
            names = sorted(p.name for p in Path(folder).iterdir())
            for result in (solve(task('gap', ['x < 4', 'x >= 4']), cancel=lambda: True),
                           solve(task('satisfiability', ['x < 4'], maxAssignments=2)),
                           reach(dict(counter(3), domainRef=['D1', 'D2']))):
                bounded_solver.save_run(folder, result)
            self.assertEqual(canonical.read_bytes(), kept)
            self.assertTrue(set(names) <= {p.name for p in Path(folder).iterdir()})
            self.assertEqual(bounded_solver.replay(bounded_solver.load_run(canonical))['reproduced'], True)

    def test_sys_91_04_solver_witness_is_refused_as_evidence_import(self):
        import tempfile
        import eda_adapter
        witness = solver_contract.witness_table({}, reach(counter(3)))
        with tempfile.TemporaryDirectory() as folder:
            for name, payload in (('result.json', solve(task('gap', ['x < 3', 'x > 3']))), ('table.json', witness)):
                path = Path(folder) / name
                path.write_text(json.dumps(payload), encoding='utf-8')
                got = eda_adapter.import_evidence_run(None, path)
                self.assertEqual((got['status'], got['state'], got['complete']), (422, 'failed', False))
                self.assertNotIn('written', got)
        self.assertEqual((witness['lane'], witness['evidence']), ('solver_witness', False))

    def test_sys_91_03_saved_run_is_not_overwritten_by_other_result(self):
        import tempfile
        t = dict(task('gap', ['x < 3', 'x > 3']), snapshotId='S', profileId='P')
        calls = iter([False, False, True])
        partial = solve(t, cancel=lambda: next(calls))
        immediate = solve(t, cancel=lambda: True)
        self.assertEqual((partial['status'], immediate['status']), ('canceled', 'canceled'))
        self.assertNotEqual(partial['scanned'], immediate['scanned'])
        with tempfile.TemporaryDirectory() as folder:
            kept_path = bounded_solver.save_run(folder, partial)
            kept = kept_path.read_bytes()
            with self.assertRaises(FileExistsError):
                bounded_solver.save_run(folder, immediate)
            self.assertEqual(kept_path.read_bytes(), kept)
            self.assertEqual(bounded_solver.save_run(folder, partial), kept_path)
            self.assertEqual(bounded_solver.load_run(kept_path)['result']['scanned'], 2)

    def test_sys_91_04_run_task_record_replays_and_refuses_altered_witness(self):
        import tempfile
        exprs = {'q': 'x < 3'}
        models = {'m': dict(variables={'x': X}, domain=[], snapshotId='S1', profileId='P1')}
        got = solver_contract.run_task(solver_task(), exprs, models)
        self.assertEqual(got['status'], 'sat')
        with tempfile.TemporaryDirectory() as folder:
            record = bounded_solver.load_run(bounded_solver.save_run(folder, got))
            self.assertTrue(bounded_solver.replay(record)['reproduced'])
            altered = dict(got, witness=[dict(variableId='x', type='Int', value=5, time=0)])
            with self.assertRaises(ValueError):
                bounded_solver.save_run(folder, altered)
            self.assertEqual(len(list(Path(folder).glob('run-*.json'))), 1)

    def test_sys_91_04_unsupported_run_task_result_is_saved_replayed_and_forgery_refused(self):
        import tempfile
        models = {'m': dict(variables={'x': X}, domain=[], snapshotId='S1', profileId='P1')}
        got = solver_contract.run_task(solver_task(), {'q': 'x + 1 == 2'}, models)
        self.assertEqual(got['status'], 'unsupported')
        with tempfile.TemporaryDirectory() as folder:
            record = bounded_solver.load_run(bounded_solver.save_run(folder, got))
            self.assertTrue(bounded_solver.replay(record)['reproduced'])
            forged = dict(got, status='sat', witness=[dict(variableId='x', type='Int', value=2, time=0)])
            with self.assertRaises(ValueError):
                bounded_solver.save_run(folder, forged)
            self.assertEqual(len(list(Path(folder).glob('run-*.json'))), 1)

    def test_sys_91_04_independent_oracle_is_stored_with_run(self):
        import tempfile
        got = solve(task('gap', ['x < 3', 'x > 3']))
        oracle = dict(method='brute force over x in 0..7', status='sat', witness=dict(x=3))
        with tempfile.TemporaryDirectory() as folder:
            record = bounded_solver.load_run(bounded_solver.save_run(folder, got, oracle=oracle))
            self.assertEqual((record['oracle'], record['oracleAgrees']), (oracle, True))
            with self.assertRaises(FileExistsError):
                bounded_solver.save_run(folder, got, oracle=dict(oracle, status='unsat'))
            with self.assertRaises(ValueError):
                bounded_solver.save_run(folder, got, oracle=dict(method='no status'))
        with tempfile.TemporaryDirectory() as folder:
            record = bounded_solver.load_run(bounded_solver.save_run(folder, got, oracle=dict(oracle, status='unsat')))
            self.assertFalse(record['oracleAgrees'])

    def test_sys_91_04_oracle_with_other_witness_or_input_is_not_agreed_or_saved(self):
        import tempfile
        got = solve(task('gap', ['x < 3', 'x > 3']))
        with tempfile.TemporaryDirectory() as folder:
            wrong = dict(method='brute force', status='sat', witness=dict(x=5))
            record = bounded_solver.load_run(bounded_solver.save_run(folder, got, oracle=wrong))
            self.assertFalse(record['oracleAgrees'])
            other = dict(method='brute force', status='sat', witness=dict(x=3), inputDigest='c' * 64)
            with self.assertRaises(ValueError):
                bounded_solver.save_run(folder, got, oracle=other)
            self.assertEqual(len(list(Path(folder).glob('run-*.json'))), 1)


if __name__ == '__main__':
    unittest.main()
