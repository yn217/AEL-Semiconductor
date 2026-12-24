from importlib.util import find_spec
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Event

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import source_index
import sv_adapter
from rtl_candidate_search import POSTING_BITS, RtlCandidateIndex
from boolean_trace_check import assignment_source, check_assignment, check_four_state


@unittest.skipUnless(find_spec('pyslang'), 'Install project requirements')
class RtlCandidateSearchTest(unittest.TestCase):
    def test_high_cardinality_bitmap_uses_keyed_path(self):
        index = RtlCandidateIndex.__new__(RtlCandidateIndex)
        entries = []
        for i in range(1025):
            key = (i * 10, i * 10 + 5, 'write')
            entries.append((f'q{i}', [(key, dict(symbol=f'm.q{i}', byteStart=key[0], byteEnd=key[1]))]))
        index._module_postings = {('write', 'm'): entries}
        with patch.object(index, '_build_bitmap_keyed', wraps=index._build_bitmap_keyed) as keyed:
            actual = index._build_bitmap('write', 'm')
        keyed.assert_called_once_with(entries)
        self.assertEqual(actual, index._build_bitmap_keyed(entries))

    def test_streamed_bitmap_matches_key_map_for_overlapping_postings(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'overlap.sv'
            path.write_text('module m; assign q = a & b; assign z = a; endmodule\n'
                            'module n; assign q = b & c; endmodule', encoding='utf8')
            index = RtlCandidateIndex(sv_adapter.parse(source_index.open_source(path)), 'RTL', 'S', 'P')
            for scope in (None, 'm', 'n', 'absent'):
                entries = (index._module_postings.get(('read', scope), ()) if scope else
                           [(symbol, rows) for (symbol, mode), rows in index.by_symbol.items() if mode == 'read'])
                keys = sorted({key for _, rows in entries for key, _ in rows})
                ordinal = {key: i for i, key in enumerate(keys)}
                expected = {}
                for symbol, rows in entries:
                    blocks = expected[symbol] = {}
                    for key, _ in rows:
                        block, bit = divmod(ordinal[key], POSTING_BITS)
                        blocks[block] = blocks.get(block, 0) | (1 << bit)
                ordered, postings, modules = index._build_bitmap('read', scope)
                self.assertEqual(postings, expected)
                self.assertEqual([(row['byteStart'], row['byteEnd'], 'read') for row in ordered], keys)
                for i, row in enumerate(ordered):
                    block, bit = divmod(i, POSTING_BITS)
                    self.assertTrue(modules[row['symbol'].split('.', 1)[0]][block] & (1 << bit))

    def test_identical_searches_share_work_without_blocking_other_queries(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'search.sv'
            path.write_text('module m; assign q = a; assign z = b; endmodule', encoding='utf8')
            index = RtlCandidateIndex(sv_adapter.parse(source_index.open_source(path)), 'RTL', 'S', 'P')
            started, waiting, release = Event(), Event(), Event()
            select = index._select
            calls = []
            class ObservedFuture(Future):
                def result(self, timeout=None):
                    waiting.set()
                    return super().result(timeout)
            def delayed(symbols, mode, scope, limit):
                calls.append(symbols)
                if symbols == ('a',):
                    started.set()
                    if not release.wait(5):
                        raise TimeoutError('test synchronization')
                return select(symbols, mode, scope, limit)
            def search(symbol):
                return index.search([symbol], 'read', snapshot_id='S', profile_id='P')
            with patch('rtl_candidate_search.Future', ObservedFuture), patch.object(index, '_select', side_effect=delayed), ThreadPoolExecutor(3) as pool:
                first = pool.submit(search, 'a')
                self.assertTrue(started.wait(5))
                shared = pool.submit(search, 'a')
                try:
                    self.assertTrue(waiting.wait(5))
                    self.assertEqual(pool.submit(search, 'b').result(timeout=3)['total'], 1)
                finally:
                    release.set()
                self.assertEqual(first.result(timeout=3)['candidates'], shared.result(timeout=3)['candidates'])
            self.assertEqual(calls.count(('a',)), 1)

    def test_failed_search_is_not_cached(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'retry.sv'
            path.write_text('module m; assign q = a; endmodule', encoding='utf8')
            index = RtlCandidateIndex(sv_adapter.parse(source_index.open_source(path)), 'RTL', 'S', 'P')
            def search():
                return index.search(['a'], 'read', snapshot_id='S', profile_id='P')
            with patch.object(index, '_select', side_effect=ValueError('failed')):
                with self.assertRaises(ValueError):
                    search()
            self.assertEqual(search()['total'], 1)

    def test_bitmap_builds_share_one_scope_without_blocking_other_scopes(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'concurrent.sv'
            path.write_text('module m; assign q = a; endmodule\nmodule n; assign z = b; endmodule\n', encoding='utf8')
            index = RtlCandidateIndex(sv_adapter.parse(source_index.open_source(path)), 'RTL', 'S', 'P')
            started, release = Event(), Event()
            build = index._build_bitmap
            calls = []
            def delayed(mode, scope):
                calls.append((mode, scope))
                if scope == 'm':
                    started.set()
                    if not release.wait(5):
                        raise TimeoutError('test synchronization')
                return build(mode, scope)
            with patch.object(index, '_build_bitmap', side_effect=delayed), ThreadPoolExecutor(3) as pool:
                first = pool.submit(index._bitmap_mode, 'read', 'm')
                self.assertTrue(started.wait(5))
                shared = pool.submit(index._bitmap_mode, 'read', 'm')
                other = pool.submit(index._bitmap_mode, 'read', 'n')
                try:
                    self.assertIn('b', other.result(timeout=3)[1])
                finally:
                    release.set()
                self.assertIs(first.result(timeout=3), shared.result(timeout=3))
            self.assertEqual(calls.count(('read', 'm')), 1)

    def test_failed_bitmap_build_can_be_retried(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'retry.sv'
            path.write_text('module m; assign q = a; endmodule\n', encoding='utf8')
            index = RtlCandidateIndex(sv_adapter.parse(source_index.open_source(path)), 'RTL', 'S', 'P')
            with patch.object(index, '_build_bitmap', side_effect=ValueError('failed')):
                with self.assertRaises(ValueError):
                    index._bitmap_mode('read', 'm')
            self.assertIn('a', index._bitmap_mode('read', 'm')[1])

    def test_scoped_bitmap_never_builds_unrelated_module_postings(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'scopes.sv'
            body = ''.join(f'assign q{i} = a & b;\n' for i in range(600))
            path.write_text('module m;\n' + body + 'endmodule\nmodule n;\n' + body + 'endmodule\n', encoding='utf8')
            index = RtlCandidateIndex(sv_adapter.parse(source_index.open_source(path)), 'RTL', 'S', 'P')
            class NoGlobalScan(dict):
                def items(self):
                    raise AssertionError('scoped search scanned global postings')
            index.by_symbol = NoGlobalScan(index.by_symbol)
            page = index.search(['a', 'b'], 'read', snapshot_id='S', profile_id='P', scope='n', limit=3)
            self.assertEqual(page['total'], 600)
            self.assertTrue(all(c['symbol'].startswith('n.') for c in page['candidates']))
            self.assertEqual(set(index._bitmap_modes), {('read', 'n')})
            self.assertEqual(index.related_conditions(['a', 'b'], 'read', 'm', 3)['total'], 600)
            self.assertEqual(set(index._bitmap_modes), {('read', 'm'), ('read', 'n')})

    def test_declared_port_widths_reject_scalar_hypotheses(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'widths.sv'
            path.write_text('module m #(parameter W=8)(input logic [3:0] a, b, '
                            'input logic [W-1:0] c, input logic d, input int n, '
                            'input logic arr[1:0], output logic q); logic [7:0] data, other; '
                            'logic [W-1:0] variable; int count; logic shadow; '
                            'if (1) begin logic [2:0] shadow; end '
                            'assign q = a & d; endmodule', encoding='utf8')
            parsed = sv_adapter.parse(source_index.open_source(path))
            index = RtlCandidateIndex(parsed, 'RTL', 'S', 'P', 'm')
            self.assertEqual(index.port_widths['a'], 4)
            self.assertEqual(index.port_widths['b'], 4)
            self.assertIsNone(index.port_widths['c'])
            self.assertIsNone(index.port_widths['n'])
            self.assertIsNone(index.port_widths['arr'])
            widths = index.widths_for('m.q')
            self.assertEqual((widths['data'], widths['other']), (8, 8))
            self.assertIsNone(widths['variable'])
            self.assertIsNone(widths['count'])
            self.assertIsNone(widths['shadow'])
            self.assertEqual(index.widths_for('m.gen.q'), {'q': None})
            candidate = index.search(['q'], 'write', snapshot_id='S', profile_id='P', scope='m')['candidates'][0]
            self.assertEqual(index.write_candidate('q', 'm', candidate['byteStart'], candidate['byteEnd'])['span'],
                             candidate['span'])
            self.assertIsNone(index.write_candidate('q', 'm', candidate['byteStart'] + 1, candidate['byteEnd']))
            self.assertIsNone(index.write_candidate('q', 'other', candidate['byteStart'], candidate['byteEnd']))
            from boolean_trace_check import check_assignment
            result = check_assignment('d', 'q=1', 'assign q = a & d;', signal_widths=index.port_widths)
            self.assertEqual(result['status'], 'unknown')
            self.assertIn('width', result['reason'])
            self.assertEqual(check_assignment('d', 'q=1', 'assign q = data & d;',
                                              signal_widths=widths)['status'], 'unknown')

    def test_condition_overlap_ranks_later_matches_and_preserves_scope(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'conditions.sv'
            body = ''.join(f'assign q{i} = a;\n' for i in range(1100))
            path.write_text('module m;\n' + body + 'assign best = a & b & c;\nendmodule\n'
                            'module n; assign other = a & b & c; endmodule\n', encoding='utf8')
            index = RtlCandidateIndex(sv_adapter.parse(source_index.open_source(path)), 'RTL', 'S', 'P')
            for symbols, module, total in [(['a', 'b', 'c'], 'm', 1101),
                                           (['b', 'c'], 'n', 1)]:
                page = index.related_conditions(symbols, 'read', module, 3)
                self.assertEqual(page['total'], total)
                self.assertEqual(page['candidates'][0]['matchedSymbols'], sorted(symbols))
                self.assertTrue(page['candidates'][0]['symbol'].startswith(module + '.'))
            self.assertEqual(index.related_conditions(['a', 'b'], 'control', 'm')['total'], 0)

    def test_sparse_union_matches_postings_across_blocks_and_scopes(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'blocks.sv'
            body = ''.join(f'assign q{i} = a & b{i % 3} | c{i % 5};\n' for i in range(900))
            path.write_text('module m;\n' + body + 'endmodule\nmodule n; assign z = a; endmodule\n',
                            encoding='utf8')
            index = RtlCandidateIndex(sv_adapter.parse(source_index.open_source(path)), 'RTL', 'S', 'P')
            for scope in (None, 'm', 'n', 'missing'):
                symbols = ('a', 'b1', 'c3')
                expected = {}
                for symbol in symbols:
                    for key, item in index.by_symbol.get((symbol, 'read'), ()):
                        if scope and item['symbol'].split('.')[0] != scope:
                            continue
                        expected.setdefault(key, []).append(symbol)
                selected, total = index._select(symbols, 'read', scope, 17)
                self.assertEqual(total, len(expected))
                self.assertEqual([x['matchedSymbols'] for x in selected],
                                 [expected[key] for key in sorted(expected)[:17]])
                self.assertEqual([(x['byteStart'], x['byteEnd']) for x in selected],
                                 [(key[0], key[1]) for key in sorted(expected)[:17]])

    def test_multiple_assignments_keep_distinct_targets_and_reads(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'multi.sv'
            path.write_text('module m; assign a = b, c = d; endmodule\n', encoding='utf8')
            source = source_index.open_source(path)
            index = RtlCandidateIndex(sv_adapter.parse(source), 'RTL', 'S', 'P')
            def search(symbol, mode):
                return index.search([symbol], mode, snapshot_id='S', profile_id='P')['candidates']
            for target, read, text in [('a', 'b', 'a = b'), ('c', 'd', 'c = d')]:
                write = search(target, 'write')
                self.assertEqual(len(write), 1)
                self.assertEqual(write[0]['symbol'], 'm.' + target)
                self.assertEqual(search(read, 'read')[0]['symbol'], 'm.' + target)
                span = write[0]['span']
                quote = source.range_text(span['startLine'], span['startColumn'],
                                          span['endLine'], span['endColumn'])
                self.assertEqual(quote.strip(), text)
                self.assertEqual(write[0]['assignmentForm'], 'continuous_expression')
                normalized = assignment_source(quote, write[0]['assignmentForm'])
                self.assertEqual(check_assignment('1', target+'=0', normalized)['status'],
                                 'counterexample_two_state')
                self.assertEqual(check_four_state('!'+read, target+'=0', normalized)['status'],
                                 'consistent_when_guard_true')
                self.assertEqual(check_assignment('1', target+'=0', assignment_source(quote, 'other'))['status'],
                                 'unknown')
            trace = index.trace('d', 'downstream', 'm', snapshot_id='S', profile_id='P')
            self.assertEqual([(e['source'], e['target']) for e in trace['edges']], [('d', 'c')])

    def test_fifo_selective_index(self):
        root = Path(__file__).resolve().parents[1]
        source = source_index.open_source(root / 'examples/sync_fifo/rtl/sync_fifo.sv')
        parsed = sv_adapter.parse_module(source, 'sync_fifo')
        index = RtlCandidateIndex(parsed, 'ART-RTL', 'S', 'default')
        def search(symbol, mode):
            return index.search([symbol], mode, snapshot_id='S', profile_id='default', scope='sync_fifo')
        write = search('rd_accept', 'write')
        self.assertEqual(write['total'], 1)
        self.assertEqual(write['candidates'][0]['kind'], 'ContinuousAssign')
        self.assertTrue(any(c['symbol'].endswith('.rd_ptr') for c in search('rd_accept', 'control')['candidates']))
        self.assertEqual(write['evidence'], 'syntax_only')
        trace = index.trace('rd_ptr', 'upstream', 'sync_fifo', snapshot_id='S', profile_id='default')
        self.assertTrue(any(e['source'] == 'rd_accept' and e['target'] == 'rd_ptr'
                            and e['kind'] == 'control' for e in trace['edges']))
        downstream = index.trace('rd_accept', 'downstream', 'sync_fifo', snapshot_id='S', profile_id='default')
        self.assertTrue(any(e['target'] == 'rd_ptr' for e in downstream['edges']))

    def test_dependency_cycles_and_budgets(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'cycle.sv'
            path.write_text('module m; assign a = b; assign b = a; assign c = b; endmodule\n', encoding='utf8')
            index = RtlCandidateIndex(sv_adapter.parse(source_index.open_source(path)), 'RTL', 'S', 'P')
            def trace(**kw):
                return index.trace('a', 'downstream', 'm', snapshot_id='S', profile_id='P', **kw)
            full = trace()
            self.assertEqual(full['visited'], 3)
            self.assertFalse(full['truncated'])
            self.assertTrue(any(e['revisited'] for e in full['edges']))
            self.assertTrue(trace(max_depth=1)['truncated'])
            self.assertTrue(trace(max_nodes=1)['truncated'])
            self.assertTrue(trace(max_edges=1)['truncated'])
            with self.assertRaises(ValueError):
                index.trace('a', 'upstream', 'm', snapshot_id='other', profile_id='P')

    def test_dependency_hint_budget_is_reported(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'wide.sv'
            path.write_text('module m; assign out = ' + ' | '.join(f's{i}' for i in range(40))
                            + '; endmodule\n', encoding='utf8')
            parsed = sv_adapter.parse(source_index.open_source(path))
            self.assertEqual(parsed.parseLevel, 'L1-partial')
            self.assertTrue(any('Dependency hints' in d for d in parsed.diagnostics))

    def test_structural_roles_scope_and_limit(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'sample.sv'
            path.write_text('module fifo; assign ready = valid && enabled; '
                            'always_ff @(posedge clk) if (ready) q <= data; endmodule\n'
                            'module other; assign ready = valid; endmodule\n', encoding='utf8')
            parsed = sv_adapter.parse(source_index.open_source(path))
            index = RtlCandidateIndex(parsed, 'RTL', 'S', 'P')
            def search(symbol, mode, **kw):
                return index.search([symbol], mode, snapshot_id='S', profile_id='P', **kw)
            result = search('ready', 'write', limit=1)
            self.assertEqual(result['total'], 2)
            self.assertTrue(result['truncated'])
            self.assertEqual(search('valid', 'read', scope='fifo')['total'], 1)
            control = search('ready', 'control', scope='fifo')['candidates']
            self.assertEqual(control[0]['symbol'], 'fifo.q')
            self.assertEqual(control[0]['mode'], 'control')
            with self.assertRaises(ValueError):
                index.search(['ready'], 'write', snapshot_id='old', profile_id='P')

    def test_multi_symbol_postings_merge_counts_unique_ranges(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'merge.sv'
            path.write_text('module m; assign q = a & b; assign r = a | c; endmodule\n'
                            'module n; assign s = b & c; endmodule\n', encoding='utf8')
            index = RtlCandidateIndex(sv_adapter.parse(source_index.open_source(path)), 'RTL', 'S', 'P')
            def search(scope=None, limit=20):
                return index.search(['c', 'a', 'b', 'a'], 'read', snapshot_id='S',
                                    profile_id='P', scope=scope, limit=limit)
            result = search()
            self.assertEqual(result['total'], 3)
            self.assertEqual([x['matchedSymbols'] for x in result['candidates']],
                             [['a', 'b'], ['a', 'c'], ['b', 'c']])
            limited = search('m', 1)
            self.assertEqual(limited['total'], 2)
            self.assertTrue(limited['truncated'])
            self.assertEqual(limited['candidates'][0]['matchedSymbols'], ['a', 'b'])

    def test_search_cache_is_scoped_and_results_are_independent(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'cache.sv'
            path.write_text('module m; assign q = a & b; endmodule\n', encoding='utf8')
            index = RtlCandidateIndex(sv_adapter.parse(source_index.open_source(path)), 'RTL', 'S', 'P')
            def search(**kw):
                return index.search(['a', 'b'], 'read', snapshot_id='S', profile_id='P', **kw)
            result = search(scope='m')
            result['candidates'][0]['matchedSymbols'].clear()
            result['candidates'][0]['span'].clear()
            with patch.object(index, '_select', side_effect=AssertionError('rescanned')):
                cached = search(scope='m')
            self.assertEqual(cached['candidates'][0]['matchedSymbols'], ['a', 'b'])
            self.assertTrue(cached['candidates'][0]['span'])
            self.assertEqual(search(scope='other')['total'], 0)
            with self.assertRaises(ValueError):
                index.search(['a'], 'read', snapshot_id='old', profile_id='P', scope='m')
            for n in range(70):
                search(scope='scope' + str(n))
            self.assertLessEqual(len(index._search_cache), 64)

    def test_nested_scope_index_reuses_postings_and_respects_boundaries(self):
        from collections import OrderedDict
        from threading import Lock
        index = RtlCandidateIndex.__new__(RtlCandidateIndex)
        index._search_lock = Lock()
        index._scope_indexes = OrderedDict()
        index._scope_builds = {}
        index._scope_index_weight = 0
        rows = [((i, i + 1, "write"), dict(symbol=name)) for i, name in enumerate(
            ["m.gen.q", "m.gen2.q", "m.gen.inner.q", "m.other.q", "m.gen.q2"])]
        index.by_module = {("q", "write", "m"): rows}
        self.assertEqual([r[1]["symbol"] for r in index._nested_entries("q", "write", "m.gen")],
                         ["m.gen.q", "m.gen.inner.q", "m.gen.q2"])
        # A second nested query must use the immutable secondary index.
        index.by_module.clear()
        self.assertEqual([r[1]["symbol"] for r in index._nested_entries("q", "write", "m.gen.inner")],
                         ["m.gen.inner.q"])
        self.assertEqual(index._nested_entries("q", "write", "m.absent"), [])
        self.assertEqual(index._scope_index_weight, len(rows))

    def test_module_scope_uses_its_own_postings(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'modules.sv'
            path.write_text('module m; assign q = a; assign r = a; endmodule\n'
                            'module n; assign s = a; endmodule\n', encoding='utf8')
            index = RtlCandidateIndex(sv_adapter.parse(source_index.open_source(path)), 'RTL', 'S', 'P')
            # Scoped searches must not walk the global posting list.
            class NoGlobalPostings(dict):
                def get(self, *args):
                    raise AssertionError('global postings accessed')
            index.by_symbol = NoGlobalPostings(index.by_symbol)
            result = index.search(['a'], 'read', snapshot_id='S', profile_id='P', scope='m', limit=1)
            self.assertEqual(result['total'], 2)
            self.assertEqual(result['candidates'][0]['symbol'], 'm.q')
            self.assertTrue(result['truncated'])
            missing = index.search(['a'], 'read', snapshot_id='S', profile_id='P', scope='absent')
            self.assertEqual(missing['total'], 0)
