from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import elaboration
import elaborated_design as ed

DATA = dict(tops=['top'], defines={'A': '1'}, parameters={'W': 8}, includeDirs=['inc'],
            sources=[dict(id='F1', path='a.sv', text='module top; endmodule'),
                     dict(id='F2', path='b.sv', text='module leaf; endmodule')],
            includes=[], includeEdges={})
ITEMS = [dict(path='top', parent=None, module='top', artifactId='F1'),
         dict(path='top.u0', parent='top', module='leaf', artifactId='F2'),
         dict(path='top.u1', parent='top', module='leaf', artifactId='F2')]


def stored(data, items=ITEMS):
    return dict(configDigest=elaboration.config_digest(data), configParts=elaboration.config_parts(data),
                fileDigests=elaboration.file_digests(data), includeEdges={}, items=deepcopy(items))


class ChangeImpactTests(unittest.TestCase):
    def test_unchanged_has_no_impact_and_stage_order_is_fixed(self):
        r = ed.change_impact(stored(DATA), deepcopy(DATA))
        self.assertEqual(r['scope'], 'none')
        self.assertEqual(r['stages'], ed.STAGES)
        self.assertEqual(r['incremental'], 'optional')

    def test_definition_change_reaches_instances_and_trace_candidates(self):
        new = deepcopy(DATA)
        new['sources'][1]['text'] = 'module leaf; wire x; endmodule'
        traces = {'top.u0': ['T1'], 'top.u1': ['T2'], 'top': ['T0']}
        r = ed.change_impact(stored(DATA), new, traces=traces)
        self.assertEqual(r['affectedPaths'], ['top.u0', 'top.u1'])
        self.assertEqual(r['traceCandidates'], dict(status='known', candidates=['T1', 'T2']))

    def test_trace_stage_is_unknown_without_trace_data(self):
        new = deepcopy(DATA)
        new['sources'][1]['text'] = 'x'
        self.assertEqual(ed.change_impact(stored(DATA), new)['traceCandidates']['status'], 'unknown')

    def test_define_parameter_and_filelist_order_change_the_profile_digest(self):
        base = elaboration.config_digest(DATA)
        for edit in (lambda d: d['defines'].update(B='1'), lambda d: d['parameters'].update(W=16),
                     lambda d: d['sources'].reverse()):
            new = deepcopy(DATA)
            edit(new)
            self.assertNotEqual(elaboration.config_digest(new), base)
            self.assertEqual(ed.change_impact(stored(DATA), new)['scope'], 'all')

    def test_missing_stored_digest_is_all_not_none(self):
        self.assertEqual(ed.change_impact({}, DATA)['scope'], 'all')


class ReresolutionTests(unittest.TestCase):
    def test_vanished_instance_gets_candidates_and_is_never_auto_replaced(self):
        now = [ITEMS[0], dict(path='top.v0', parent='top', module='leaf', artifactId='F2')]
        rows = ed.reresolution_candidates(stored(DATA), now)
        self.assertEqual([r['oldPath'] for r in rows], ['top.u0', 'top.u1'])
        for r in rows:
            self.assertEqual(r['candidates'], ['top.v0'])
            self.assertEqual(r['status'], 'candidates')
            self.assertFalse(r['autoReplaced'])

    def test_no_same_module_is_unresolved_and_present_instances_are_not_listed(self):
        rows = ed.reresolution_candidates(stored(DATA), [ITEMS[0], ITEMS[1]])
        self.assertEqual([r['oldPath'] for r in rows], ['top.u1'])
        self.assertEqual(rows[0]['candidates'], ['top.u0'])
        gone = ed.reresolution_candidates(stored(DATA), [ITEMS[0]])
        self.assertTrue(all(r['status'] == 'unresolved' for r in gone))

    def test_bad_inputs_do_not_raise(self):
        self.assertEqual(ed.reresolution_candidates(None, None), [])
        self.assertEqual(ed.reresolution_candidates({'items': ['x', {}]}, [5]), [])


if __name__ == '__main__':
    unittest.main()
