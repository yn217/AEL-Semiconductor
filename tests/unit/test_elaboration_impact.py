"""#173 / L02: which stored instances a configuration change can invalidate (dependency chain), no guessing."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import elaboration

DATA = dict(tops=['top'], defines={}, parameters={}, includeDirs=[],
            sources=[dict(id='F1', path='top.sv', text='module top; leaf a(); mid m(); endmodule'),
                     dict(id='F2', path='leaf.sv', text='module leaf; endmodule'),
                     dict(id='F3', path='mid.sv', text='module mid; leaf l(); endmodule')],
            includes=[dict(id='I1', path='x.svh', text='`define X 1')])
ITEMS = [dict(path='top', artifactId='F1'), dict(path='top.a', artifactId='F2'), dict(path='top.m', artifactId='F3'),
         dict(path='top.m.l', artifactId='F2'), dict(path='top.ab', artifactId='F2')]


def stored(data, items=ITEMS):
    return dict(configDigest=elaboration.config_digest(data), configParts=elaboration.config_parts(data),
                fileDigests=elaboration.file_digests(data), items=items)


class StructuredIdentity(unittest.TestCase):
    def test_same_display_path_with_different_segments_is_not_the_same_instance(self):
        top = dict(kind='instance', name='top')
        escaped = dict(path='top.a.b', artifactId='F2', parent='top',
                       pathSegments=[top, dict(kind='instance', name='a.b')])
        nested = dict(path='top.a.b', artifactId='F3', parent='top',
                      pathSegments=[top, dict(kind='instance', name='a'), dict(kind='instance', name='b')])
        items = [dict(path='top', artifactId='F1', pathSegments=[top]), escaped, nested]
        new = deepcopy(DATA)
        new['sources'][1]['text'] = 'module leaf; wire w; endmodule'                   # F2 = leaf.sv
        result = elaboration.impact(stored(DATA, items), new)
        self.assertEqual(result['affectedPaths'], ['top.a.b'])
        self.assertEqual(result['unaffectedPaths'], ['top', 'top.a.b'])
        self.assertEqual(elaboration.identity(escaped)[-1], ('instance', 'a.b', None))


class Impact(unittest.TestCase):
    def test_unchanged_configuration_affects_nothing(self):
        self.assertEqual(elaboration.impact(stored(DATA), deepcopy(DATA))['scope'], 'none')

    def test_a_changed_definition_file_affects_its_instances_and_what_is_under_them(self):
        new = deepcopy(DATA)
        new['sources'][2]['text'] = 'module mid; leaf l(); wire w; endmodule'          # F3 = mid.sv
        result = elaboration.impact(stored(DATA), new)
        self.assertEqual((result['scope'], result['changedFiles']), ('instances', ['F3']))
        self.assertEqual(result['affectedPaths'], ['top.m', 'top.m.l'])
        self.assertEqual(result['unaffectedPaths'], ['top', 'top.a', 'top.ab'])

    def test_leaf_file_change_hits_every_instance_of_that_definition_but_not_a_name_prefix_sibling(self):
        new = deepcopy(DATA)
        new['sources'][1]['text'] = 'module leaf; wire w; endmodule'                   # F2 = leaf.sv
        result = elaboration.impact(stored(DATA), new)
        self.assertEqual(result['affectedPaths'], ['top.a', 'top.m.l', 'top.ab'])
        self.assertNotIn('top.m', result['affectedPaths'])
        prefix = [dict(path='top', artifactId='F1'), dict(path='top.a', artifactId='F2'), dict(path='top.ab', artifactId='F3')]
        out = elaboration.impact(stored(DATA, prefix), new)
        self.assertEqual((out['affectedPaths'], out['unaffectedPaths']), (['top.a'], ['top', 'top.ab']))   # 'top.ab' != under 'top.a'

    def test_everything_else_cannot_be_narrowed_and_is_all(self):
        edits = {'tops': lambda d: d.update(tops=['mid']), 'defines': lambda d: d['defines'].update(A='1'),
                 'parameters': lambda d: d['parameters'].update(W=4), 'includeDirs': lambda d: d.update(includeDirs=['i']),
                 'includes': lambda d: d['includes'][0].update(text='`define X 2')}
        old = stored(DATA)
        for name, edit in edits.items():
            new = deepcopy(DATA)
            edit(new)
            with self.subTest(name=name):
                result = elaboration.impact(old, new)
                self.assertEqual((result['scope'], result['changedParts']), ('all', [name]))
                self.assertEqual(result['affectedPaths'], [row['path'] for row in ITEMS])
                self.assertEqual(result['unaffectedPaths'], [])

    def test_missing_records_are_never_treated_as_unaffected(self):
        new = deepcopy(DATA)
        new['sources'][1]['text'] = 'module leaf; wire w; endmodule'
        without_files = dict(stored(DATA), fileDigests=None)
        self.assertEqual(elaboration.impact(without_files, new)['scope'], 'all')
        unknown_file = [dict(path='top', artifactId='F1'), dict(path='top.q', artifactId=None)]
        self.assertEqual(elaboration.impact(stored(DATA, unknown_file), new)['affectedPaths'], ['top', 'top.q'])   # F2 defines no instance: 'all'
        self.assertEqual(elaboration.impact({}, DATA)['scope'], 'all')                # no digest at all
        self.assertEqual(elaboration.impact(dict(stored(DATA), items=None), new)['affectedPaths'], [])

    def test_added_or_removed_source_file_is_a_changed_file(self):
        new = deepcopy(DATA)
        new['sources'].append(dict(id='F4', path='new.sv', text='module n; endmodule'))
        result = elaboration.impact(stored(DATA), new)
        self.assertEqual((result['changedFiles'], result['scope']), (['F4'], 'all'))     # no instance is defined there: cannot narrow
        self.assertEqual(result['affectedPaths'], [row['path'] for row in ITEMS])

    def test_a_changed_file_that_defines_no_instance_is_never_reported_as_affecting_nothing(self):
        # Real finding: a package file edited while only modules that import it are instances; nothing traces the import.
        data = deepcopy(DATA)
        data['sources'].append(dict(id='F9', path='pkg.sv', text='package pp; localparam W=3; endpackage'))
        new = deepcopy(data)
        new['sources'][3]['text'] = 'package pp; localparam W=9; endpackage'
        result = elaboration.impact(stored(data), new)
        self.assertEqual((result['scope'], result['changedFiles']), ('all', ['F9']))
        self.assertEqual(result['affectedPaths'], [row['path'] for row in ITEMS])

    def test_narrowed_result_is_labelled_a_lower_bound(self):
        new = deepcopy(DATA)
        new['sources'][2]['text'] = 'module mid; wire w; endmodule'
        self.assertTrue(elaboration.impact(stored(DATA), new)['lowerBound'])

    def test_real_elaboration_artifact_ids_match_source_ids(self):
        from types import SimpleNamespace
        from tempfile import TemporaryDirectory
        import sys as _trace_sys
        from pathlib import Path as _TracePath
        _trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
        from unit.test_elaboration import _model
        text = {'rtl/top.sv': 'module top; leaf a(); endmodule\n', 'rtl/leaf.sv': 'module leaf; endmodule\n'}
        profile = dict(orderedSources=list(text), includeDirs=[], topModules=['top'], defines={}, parameterOverrides={})
        with TemporaryDirectory() as tmp:
            data = elaboration.payload(_model(Path(tmp), text, profile))
            result = elaboration.compile_profile(data)
            self.assertEqual(result['status'], 'elaborated', result.get('diagnostics'))
            ids = {row['id'] for row in data['sources']}
            self.assertTrue({row['artifactId'] for row in result['items']} <= ids)
            stored_result = dict(result, configDigest=elaboration.config_digest(data), configParts=elaboration.config_parts(data),
                                 fileDigests=elaboration.file_digests(data))
            edited = deepcopy(data)
            leaf = next(row for row in edited['sources'] if row['path'].endswith('leaf.sv'))
            leaf['text'] = 'module leaf; wire w; endmodule\n'
            out = elaboration.impact(stored_result, edited)
            self.assertEqual((out['scope'], out['affectedPaths'], out['unaffectedPaths']), ('instances', ['top.a'], ['top']))

    def test_a_changed_include_is_traced_to_the_files_that_include_it_through_the_graph(self):
        base = deepcopy(DATA)
        base['includes'] = [dict(id='I1', path='x.svh', text='`define X 1'), dict(id='I2', path='y.svh', text='`include "x.svh"')]
        base['includeEdges'] = {'F3': ['I2'], 'I2': ['I1']}                              # mid.sv -> y.svh -> x.svh
        old = stored(base)
        old['includeEdges'] = base['includeEdges']
        new = deepcopy(base)
        new['includes'][0]['text'] = '`define X 2'
        result = elaboration.impact(old, new)
        self.assertEqual((result['scope'], result['changedFiles']), ('instances', ['I1']))
        self.assertEqual(result['affectedPaths'], ['top.m', 'top.m.l'])                    # only what F3 defines, plus below
        self.assertEqual(result['unaffectedPaths'], ['top', 'top.a', 'top.ab'])
        self.assertTrue(result['lowerBound'])

    def test_an_include_nobody_is_recorded_as_including_cannot_be_narrowed(self):
        base = deepcopy(DATA)                                                                # no includeEdges anywhere
        new = deepcopy(base)
        new['includes'][0]['text'] = '`define X 2'
        result = elaboration.impact(stored(base), new)
        self.assertEqual((result['scope'], result['affectedPaths']), ('all', [row['path'] for row in ITEMS]))
        base['includeEdges'] = {'F3': ['I9']}                                                # a graph that does not mention I1
        old = stored(base); old['includeEdges'] = base['includeEdges']; new['includeEdges'] = base['includeEdges']
        self.assertEqual(elaboration.impact(old, new)['scope'], 'all')

    def test_an_include_reached_only_by_a_file_that_defines_no_instance_is_not_narrowed(self):
        base = deepcopy(DATA)
        base['sources'].append(dict(id='F4', path='pkg.sv', text='package p; endpackage'))
        base['includeEdges'] = {'F4': ['I1']}                                                # only the package file includes it
        old = stored(base); old['includeEdges'] = base['includeEdges']
        new = deepcopy(base); new['includes'][0]['text'] = '`define X 2'
        self.assertEqual(elaboration.impact(old, new)['scope'], 'all')

    def test_a_removed_include_edge_still_traces_through_the_old_graph(self):
        base = deepcopy(DATA); base['includeEdges'] = {'F3': ['I1']}
        old = stored(base); old['includeEdges'] = base['includeEdges']
        new = deepcopy(base); new['includeEdges'] = {}; new['includes'] = []; new['sources'][2]['text'] = 'module mid; endmodule'
        result = elaboration.impact(old, new)
        self.assertEqual((result['scope'], result['affectedPaths']), ('instances', ['top.m', 'top.m.l']))

    def test_real_payload_records_the_include_graph_and_an_include_edit_narrows_to_its_includer(self):
        from tempfile import TemporaryDirectory
        import sys as _trace_sys
        from pathlib import Path as _TracePath
        _trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
        from unit.test_elaboration import _model
        text = {'rtl/top.sv': 'module top; leaf a(); mid m(); endmodule\n', 'rtl/leaf.sv': 'module leaf; endmodule\n',
                'rtl/mid.sv': '`include "defs.svh"\nmodule mid; endmodule\n', 'rtl/defs.svh': '`define W 1\n'}
        profile = dict(orderedSources=['rtl/top.sv', 'rtl/leaf.sv', 'rtl/mid.sv'], includeDirs=[], topModules=['top'],
                       defines={}, parameterOverrides={})
        with TemporaryDirectory() as tmp:
            data = elaboration.payload(_model(Path(tmp), text, profile))
            ids = {row['path']: row['id'] for row in data['sources'] + data['includes']}
            self.assertEqual(data['includeEdges'], {ids['rtl/mid.sv']: [ids['rtl/defs.svh']]})
            result = elaboration.compile_profile(data)
            self.assertEqual(result['status'], 'elaborated', result.get('diagnostics'))
            old = dict(result, configDigest=elaboration.config_digest(data), configParts=elaboration.config_parts(data),
                       fileDigests=elaboration.file_digests(data), includeEdges=data['includeEdges'])
            edited = deepcopy(data)
            next(row for row in edited['includes'] if row['path'].endswith('defs.svh'))['text'] = '`define W 2\n'
            out = elaboration.impact(old, edited)
            self.assertEqual((out['scope'], out['affectedPaths'], out['unaffectedPaths']), ('instances', ['top.m'], ['top', 'top.a']))

    def test_an_unrelated_owner_file_changing_in_the_same_edit_does_not_hide_an_untraceable_include(self):
        base = deepcopy(DATA)
        base['sources'].append(dict(id='F4', path='pkg.sv', text='package p; endpackage'))
        base['includeEdges'] = {'F4': ['I1']}                                                # I1 only reaches the package file
        old = stored(base); old['includeEdges'] = base['includeEdges']
        new = deepcopy(base)
        new['includes'][0]['text'] = '`define X 2'
        new['sources'][1]['text'] = 'module leaf; wire w; endmodule'                         # leaf.sv (an owner) changes too
        result = elaboration.impact(old, new)
        self.assertEqual((result['scope'], result['affectedPaths']), ('all', [row['path'] for row in ITEMS]))

    def test_a_changed_include_needs_both_the_stored_and_the_current_graph(self):
        base = deepcopy(DATA); base['includeEdges'] = {'F3': ['I1']}
        new = deepcopy(base); new['includes'][0]['text'] = '`define X 2'
        no_stored = stored(base)                                                              # stored result predates includeEdges
        self.assertEqual(elaboration.impact(no_stored, new)['scope'], 'all')
        with_stored = stored(base); with_stored['includeEdges'] = base['includeEdges']
        del new['includeEdges']
        self.assertEqual(elaboration.impact(with_stored, new)['scope'], 'all')
        new['includeEdges'] = base['includeEdges']
        self.assertEqual(elaboration.impact(with_stored, new)['scope'], 'instances')

    def test_the_parent_of_a_directly_changed_instance_is_listed_for_a_port_connection_recheck(self):
        def changed(*indexes):
            new = deepcopy(DATA)
            for index in indexes:
                new['sources'][index]['text'] += ' // edit'
            return elaboration.impact(stored(DATA), new)
        leaf = changed(1)                                                                    # leaf.sv: top.a, top.m.l, top.ab
        self.assertEqual(leaf['affectedPaths'], ['top.a', 'top.m.l', 'top.ab'])
        self.assertEqual(leaf['connectionPaths'], ['top', 'top.m'])                          # their parents make the connections
        self.assertEqual(changed(2)['connectionPaths'], ['top'])                             # mid.sv: top.m's parent is top
        self.assertEqual(changed(0)['connectionPaths'], [])                                  # the top has no parent
        both = changed(1, 2)                                                                 # top.m is itself affected now
        self.assertEqual(both['connectionPaths'], ['top'])
        self.assertTrue(set(both['connectionPaths']).isdisjoint(both['affectedPaths']))
        self.assertIn('top', both['unaffectedPaths'])                                        # its own text did not change

    def test_parents_come_from_the_recorded_parent_not_from_splitting_the_path_text(self):
        items = [dict(path='top', artifactId='F1'), dict(path='top.g[0].m', artifactId='F3', parent='top'),
                 dict(path='top.g[1].m', artifactId='F3', parent='top'), dict(path='top.g[0].m.l', artifactId='F2', parent='top.g[0].m'),
                 dict(path='top.\\x.y ', artifactId='F2', parent='top')]
        new = deepcopy(DATA); new['sources'][1]['text'] += ' // edit'                       # leaf.sv = F2
        result = elaboration.impact(stored(DATA, items), new)
        self.assertEqual(result['affectedPaths'], ['top.g[0].m.l', 'top.\\x.y '])
        self.assertEqual(result['connectionPaths'], ['top', 'top.g[0].m'])
        old_rows = [dict(row) for row in items]
        for row in old_rows:
            row.pop('parent', None)                                                          # rows stored before `parent` existed
        out = elaboration.impact(stored(DATA, old_rows), new)
        self.assertEqual(out['connectionPaths'], ['top', 'top.g[0].m'])                      # nearest known ancestor

    def test_real_generate_and_escaped_instances_report_their_real_parents(self):
        from tempfile import TemporaryDirectory
        import sys as _trace_sys
        from pathlib import Path as _TracePath
        _trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
        from unit.test_elaboration import _model
        text = {'rtl/top.sv': 'module top; for (genvar i=0;i<2;i++) begin : g mid m(); end leaf \\x.y (); endmodule\n',
                'rtl/mid.sv': 'module mid; leaf l(); endmodule\n', 'rtl/leaf.sv': 'module leaf; endmodule\n'}
        profile = dict(orderedSources=list(text), includeDirs=[], topModules=['top'], defines={}, parameterOverrides={})
        with TemporaryDirectory() as tmp:
            data = elaboration.payload(_model(Path(tmp), text, profile))
            result = elaboration.compile_profile(data)
            self.assertEqual(result['status'], 'elaborated', result.get('diagnostics'))
            rows = {row['path']: row for row in result['items']}
            self.assertEqual(rows['top.g[0].m']['parent'], 'top')                             # not 'top.g[0]'
            old = dict(result, configDigest=elaboration.config_digest(data), configParts=elaboration.config_parts(data),
                       fileDigests=elaboration.file_digests(data), includeEdges=data['includeEdges'])
            edited = deepcopy(data)
            next(row for row in edited['sources'] if row['path'].endswith('leaf.sv'))['text'] = 'module leaf; wire w; endmodule\n'
            out = elaboration.impact(old, edited)
            expected = sorted({rows[path]['parent'] for path in out['affectedPaths'] if rows[path].get('parent') is not None}
                              - set(out['affectedPaths']))
            self.assertIn('top', out['connectionPaths'])
            self.assertTrue({'top.g[0].m', 'top.g[1].m'} <= set(out['connectionPaths']), out['connectionPaths'])
            self.assertEqual(sorted(out['connectionPaths']), expected)

    def test_a_recorded_parent_wins_over_a_text_prefix_that_happens_to_be_another_instance(self):
        items = [dict(path='top', artifactId='F1'), dict(path='top.a', artifactId='F3', parent='top'),
                 dict(path='top.a.b', artifactId='F2', parent='top')]                        # b is reported under top, not under top.a
        new = deepcopy(DATA); new['sources'][1]['text'] += ' // edit'
        result = elaboration.impact(stored(DATA, items), new)
        self.assertEqual((result['affectedPaths'], result['connectionPaths']), (['top.a.b'], ['top']))


if __name__ == '__main__':
    unittest.main()
