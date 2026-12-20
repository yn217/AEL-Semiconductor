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
        self.assertEqual(elaboration.impact(stored(DATA, unknown_file), new)['affectedPaths'], ['top.q'])
        self.assertEqual(elaboration.impact({}, DATA)['scope'], 'all')                # no digest at all
        self.assertEqual(elaboration.impact(dict(stored(DATA), items=None), new)['affectedPaths'], [])

    def test_added_or_removed_source_file_is_a_changed_file(self):
        new = deepcopy(DATA)
        new['sources'].append(dict(id='F4', path='new.sv', text='module n; endmodule'))
        result = elaboration.impact(stored(DATA), new)
        self.assertEqual(result['changedFiles'], ['F4'])


if __name__ == '__main__':
    unittest.main()
