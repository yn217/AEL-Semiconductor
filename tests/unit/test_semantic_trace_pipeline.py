import json
from importlib.util import find_spec
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import semantic_trace_pipeline as pipe

FIXTURE = json.loads((ROOT / 'tests/contracts/sync-fifo-semantic-trace-vectors.json').read_text(encoding='utf-8'))
RTL = 'examples/sync_fifo/rtl/sync_fifo.sv'


def q(case, role, symbol, mode='write'):
    return dict(caseId=case, role=role, symbols=[symbol], mode=mode)


IR = [q('F01', 'acceptance', 'wr_accept'),
      q('F02', 'acceptance', 'rd_accept'),
      q('F03', 'condition', 'empty'), q('F03', 'acceptance', 'rd_accept'), q('F03', 'state_update', 'rd_ptr'),
      q('F04', 'acceptance', 'wr_accept'), q('F04', 'storage', 'mem'),
      q('F05', 'state_update', 'occupancy'),
      q('F06', 'datapath', 'next_ptr'), q('F06', 'state_update', 'wr_ptr'), q('F06', 'state_update', 'rd_ptr'),
      q('F07', 'output', 'rd_valid'), q('F07', 'condition', 'rd_accept', 'control')]


def pinned_rtl():
    blob = next(f['blobSha'] for f in FIXTURE['files'] if f['path'] == RTL)
    return subprocess.check_output(['git', 'cat-file', 'blob', blob], cwd=ROOT)


class FakeSearch:
    def __init__(self, table, truncated=()):
        self.table, self.truncated = table, set(truncated)

    def __call__(self, symbols, mode):
        spans = self.table.get((symbols[0], mode), [])
        return dict(candidates=[dict(byteStart=a, byteEnd=b) for a, b in spans],
                    truncated=symbols[0] in self.truncated)


class PipelineLogicTest(unittest.TestCase):
    SRC = {'rtl.sv': b'assign a = b && c;\nassign d = e;\n'}

    def traces(self):
        runs = {'F01': dict(status='resolved', candidates=[dict(role='acceptance', path='rtl.sv', byteStart=0, byteEnd=18)])}
        return pipe.build_traces(runs, self.SRC)

    def test_candidates_are_pending_and_not_canonical(self):
        traces = self.traces()
        self.assertEqual([t['state'] for t in traces.values()], ['pending'])
        self.assertEqual(pipe.canonical(traces), {})

    def test_equal_offsets_in_different_files_remain_independent(self):
        sources = dict(self.SRC, **{'other.sv': self.SRC['rtl.sv']})
        runs = {'F': dict(candidates=[dict(role='condition', path=path, byteStart=0, byteEnd=18)
                                     for path in sources])}
        traces = pipe.build_traces(runs, sources)
        self.assertEqual(len(traces), 2)
        first = pipe.trace_id('F', 'condition', 'rtl.sv', 0, 18)
        second = pipe.trace_id('F', 'condition', 'other.sv', 0, 18)
        pipe.approve(traces, first, 'human', sources)
        self.assertEqual(traces[second]['state'], 'pending')
        self.assertEqual(set(pipe.canonical(traces)), {first})

    def test_forged_or_mismatched_approval_never_becomes_canonical(self):
        traces = self.traces()
        trace = next(iter(traces.values()))
        trace.update(state='approved', approval=dict(by='ai', fragmentDigest=trace['fragmentDigest']))
        self.assertEqual(pipe.canonical(traces), {})
        trace['approval'] = dict(by='human', fragmentDigest='different')
        self.assertEqual(pipe.canonical(traces), {})
        self.assertNotEqual(pipe.classify_atoms([q('F01', 'acceptance', 'a')], traces)['F01'], 'approved')

    def test_classification_scans_trace_collection_once(self):
        class CountingTraces(dict):
            scans = 0

            def values(self):
                self.scans += 1
                return super().values()

        traces = CountingTraces()
        ir = [q(f'F{i}', 'condition', 'a') for i in range(500)]
        result = pipe.classify_atoms(ir, traces)
        self.assertEqual(len(result), 500)
        self.assertEqual(traces.scans, 1)

    def test_ai_and_unknown_actors_cannot_approve(self):
        traces = self.traces()
        tid = next(iter(traces))
        for actor in ('ai', 'system', None, ''):
            with self.assertRaises(pipe.TraceError) as cm:
                pipe.approve(traces, tid, actor, self.SRC)
            self.assertEqual(cm.exception.code, 'APPROVAL_REQUIRES_HUMAN')
        self.assertEqual(traces[tid]['state'], 'pending')
        self.assertEqual(pipe.canonical(traces), {})
        with self.assertRaises(pipe.TraceError):
            pipe.reject(traces, tid, 'ai')

    def test_human_approval_makes_canonical_once(self):
        traces = self.traces()
        tid = next(iter(traces))
        pipe.approve(traces, tid, 'human', self.SRC)
        self.assertEqual(list(pipe.canonical(traces)), [tid])
        with self.assertRaises(pipe.TraceError) as cm:
            pipe.approve(traces, tid, 'human', self.SRC)
        self.assertEqual(cm.exception.code, 'NOT_PENDING')
        with self.assertRaises(pipe.TraceError) as cm:
            pipe.approve(traces, 'missing', 'human', self.SRC)
        self.assertEqual(cm.exception.code, 'UNKNOWN_TRACE')

    def test_cannot_approve_changed_fragment(self):
        traces = self.traces()
        tid = next(iter(traces))
        changed = {'rtl.sv': b'assign a = b || c;\nassign d = e;\n'}
        with self.assertRaises(pipe.TraceError) as cm:
            pipe.approve(traces, tid, 'human', changed)
        self.assertEqual(cm.exception.code, 'FRAGMENT_CHANGED')
        self.assertEqual(traces[tid]['state'], 'pending')

    def test_condition_change_stales_and_drops_approval_without_inheritance(self):
        traces = self.traces()
        tid = next(iter(traces))
        pipe.approve(traces, tid, 'human', self.SRC)
        self.assertEqual(pipe.apply_change(traces, self.SRC), [])
        stale = pipe.apply_change(traces, {'rtl.sv': b'assign a = b || c;\nassign d = e;\n'})
        self.assertEqual(stale, [tid])
        self.assertEqual(traces[tid]['state'], 'stale')
        self.assertIsNone(traces[tid]['approval'])
        self.assertEqual(pipe.canonical(traces), {})
        # reverting the text does not revive the approval
        self.assertEqual(pipe.apply_change(traces, self.SRC), [])
        self.assertEqual(traces[tid]['state'], 'stale')
        with self.assertRaises(pipe.TraceError):
            pipe.approve(traces, tid, 'human', self.SRC)

    def test_unrelated_change_and_missing_source(self):
        traces = self.traces()
        tid = next(iter(traces))
        pipe.approve(traces, tid, 'human', self.SRC)
        self.assertEqual(pipe.apply_change(traces, {'rtl.sv': self.SRC['rtl.sv'][:18] + b'assign d = f;\n'}), [])
        self.assertEqual(traces[tid]['state'], 'approved')
        self.assertEqual(pipe.apply_change(traces, {}), [tid])
        self.assertEqual(traces[tid]['state'], 'stale')

    def test_atom_classification_approved_and_partial(self):
        ir = [q('X', 'condition', 'a'), q('X', 'effect', 'd')]
        runs = {'X': dict(status='resolved', candidates=[
            dict(role='condition', path='rtl.sv', byteStart=0, byteEnd=18),
            dict(role='effect', path='rtl.sv', byteStart=19, byteEnd=32)])}
        traces = pipe.build_traces(runs, self.SRC)
        self.assertEqual(pipe.classify_atoms(ir, traces), {'X': 'candidate_only'})
        pipe.approve(traces, pipe.trace_id('X', 'condition', 'rtl.sv', 0, 18), 'human', self.SRC)
        self.assertEqual(pipe.classify_atoms(ir, traces), {'X': 'partial'})
        pipe.approve(traces, pipe.trace_id('X', 'effect', 'rtl.sv', 19, 32), 'human', self.SRC)
        self.assertEqual(pipe.classify_atoms(ir, traces), {'X': 'approved'})

    def test_atom_classification_stale_ambiguous_unrelated(self):
        ir = [q('X', 'condition', 'a'), q('Y', 'condition', 'a'), q('Z', 'condition', 'a')]
        sources = dict(self.SRC, **{'x.sv': b'assign a = b && c;\n'})
        runs = {'X': dict(status='resolved', candidates=[dict(role='condition', path='x.sv', byteStart=0, byteEnd=18)]),
                'Y': dict(status='resolved', candidates=[
                    dict(role='condition', path='rtl.sv', byteStart=0, byteEnd=18),
                    dict(role='condition', path='rtl.sv', byteStart=19, byteEnd=32)])}
        traces = pipe.build_traces(runs, sources)
        pipe.approve(traces, pipe.trace_id('X', 'condition', 'x.sv', 0, 18), 'human', sources)
        pipe.apply_change(traces, dict(self.SRC, **{'x.sv': b'assign a = b || c;\n'}))
        self.assertEqual(pipe.classify_atoms(ir, traces),
                         {'X': 'stale', 'Y': 'ambiguous', 'Z': 'unrelated'})

    def test_rejected_trace_stays_rejected(self):
        traces = self.traces()
        tid = next(iter(traces))
        pipe.reject(traces, tid, 'human')
        self.assertEqual(pipe.apply_change(traces, {}), [])
        self.assertEqual(traces[tid]['state'], 'rejected')
        with self.assertRaises(pipe.TraceError):
            pipe.approve(traces, tid, 'human', self.SRC)

    def test_build_rejects_span_outside_source(self):
        runs = {'F01': dict(status='resolved', candidates=[dict(role='acceptance', path='rtl.sv', byteStart=0, byteEnd=999)])}
        with self.assertRaises(pipe.TraceError):
            pipe.build_traces(runs, self.SRC)
        with self.assertRaises(pipe.TraceError):
            pipe.build_traces(runs, {})
        for start in (False, 0.0, '0'):
            runs['F01']['candidates'][0].update(byteStart=start, byteEnd=18)
            with self.subTest(start=start), self.assertRaises(pipe.TraceError):
                pipe.build_traces(runs, self.SRC)

    def test_run_status_unknown_truncated_and_invalid_ir(self):
        search = FakeSearch({('a', 'write'): [(0, 5)]}, truncated={'t'})
        search.table[('t', 'write')] = [(1, 2)]
        runs = pipe.run_searches([q('X', 'acceptance', 'a'), q('Y', 'acceptance', 'none'),
                                  q('Z', 'acceptance', 't')], search, path='p')
        self.assertEqual([runs[k]['status'] for k in 'XYZ'], ['resolved', 'unknown', 'truncated'])
        self.assertEqual(runs['Y']['candidates'], [])
        partial = pipe.run_searches([q('X', 'acceptance', 'a'), q('X', 'state_update', 'none')], search, path='p')
        self.assertEqual(partial['X']['status'], 'unknown')
        self.assertEqual(partial['X']['missingRoles'], ['state_update'])
        self.assertEqual(len(partial['X']['candidates']), 1)
        with self.assertRaises(pipe.TraceError):
            pipe.run_searches([dict(caseId='X', role='r', symbols=['a'], mode='bogus')], search, path='p')
        with self.assertRaises(pipe.TraceError):
            pipe.run_searches([q('X', 'acceptance', 'a')] * 2, search, path='p')
        for symbols in ('a', [None], ['']):
            with self.subTest(symbols=symbols), self.assertRaises(pipe.TraceError):
                pipe.run_searches([dict(caseId='X', role='r', symbols=symbols, mode='write')], search, path='p')
        with self.assertRaises(pipe.TraceError) as duplicate:
            pipe.run_searches([dict(caseId='X', role='r', symbols=s, mode='write')
                               for s in (['b', 'a'], ['a', 'b'])], search, path='p')
        self.assertEqual(duplicate.exception.code, 'DUPLICATE_IR_QUERY')


@unittest.skipUnless(find_spec('pyslang'), 'Install project requirements')
class FixedFifoIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import source_index
        import sv_adapter
        from rtl_candidate_search import RtlCandidateIndex
        cls.data = pinned_rtl()
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'sync_fifo.sv'
            path.write_bytes(cls.data)
            parsed = sv_adapter.parse_module(source_index.open_source(path), 'sync_fifo')
            index = RtlCandidateIndex(parsed, 'ART', 'S', 'default')
            cls.runs = pipe.run_searches(
                IR, lambda symbols, mode: index.search(symbols, mode, snapshot_id='S', profile_id='default',
                                                      scope='sync_fifo'), path=RTL)
        cls.sources = {RTL: cls.data}

    def test_measurement_separates_correct_wrong_and_unresolved(self):
        traces = pipe.build_traces(self.runs, self.sources)
        r = pipe.measure(FIXTURE, self.runs, traces)
        cases = r['cases']
        for cid in ('F01', 'F02'):
            self.assertTrue(cases[cid]['score']['atK'][5]['complete'], cid)
            self.assertEqual(cases[cid]['wrongCandidates'], 0)
        # Block-level gold spans (if/case/function) are not assignment candidates: measured misses.
        for cid in ('F03', 'F04', 'F05', 'F07'):
            self.assertFalse(cases[cid]['score']['atK'][20]['complete'], cid)
        self.assertEqual(cases['F06']['status'], 'unknown')
        self.assertEqual(self.runs['F06']['missingRoles'], ['datapath'])
        self.assertEqual(cases['F08']['status'], 'unknown')
        self.assertEqual(cases['F09']['status'], 'excluded')
        counts = r['summary']['statusCounts']
        self.assertEqual(counts, dict(resolved=6, unknown=2))
        self.assertEqual(r['reviewState'], 'candidate')
        self.assertFalse(r['approved'])

    def test_nothing_is_canonical_until_a_human_approves(self):
        traces = pipe.build_traces(self.runs, self.sources)
        r = pipe.measure(FIXTURE, self.runs, traces)
        self.assertEqual(r['canonicalCount'], 0)
        self.assertEqual(r['traceStates']['pending'], len(traces))
        tid = pipe.trace_id('F01', 'acceptance', RTL, 833, 876)
        self.assertIn(tid, traces)
        with self.assertRaises(pipe.TraceError):
            pipe.approve(traces, tid, 'ai', self.sources)
        pipe.approve(traces, tid, 'human', self.sources)
        r = pipe.measure(FIXTURE, self.runs, traces)
        self.assertEqual(r['canonicalCount'], 1)
        self.assertEqual(r['traceStates']['approved'], 1)

    def test_changing_acceptance_condition_stales_only_that_fragment(self):
        traces = pipe.build_traces(self.runs, self.sources)
        first = pipe.trace_id('F01', 'acceptance', RTL, 833, 876)
        second = pipe.trace_id('F02', 'acceptance', RTL, 879, 923)
        for tid in (first, second):
            pipe.approve(traces, tid, 'human', self.sources)
        old = b'rst_n && wr_en && !full;'
        self.assertIn(old, self.data)
        changed = {RTL: self.data.replace(old, b'rst_n && wr_en &&  full;')}
        self.assertEqual(len(changed[RTL]), len(self.data))
        stale = pipe.apply_change(traces, changed)
        self.assertIn(first, stale)
        self.assertEqual(traces[first]['state'], 'stale')
        self.assertEqual(traces[second]['state'], 'approved')
        self.assertEqual(list(pipe.canonical(traces)), [second])


if __name__ == '__main__':
    unittest.main()
