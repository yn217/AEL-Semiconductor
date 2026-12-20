"""#173 / L02: which stored instances a configuration change can invalidate (dependency chain), no guessing."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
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
        from test_elaboration import _model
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


if __name__ == '__main__':
    unittest.main()
