import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fsm_view_model as fv

FSM = dict(id='FSM-1', states=[
    dict(id='S0', label='IDLE', code='00', initial=True, evidenceRefs=['A1']),
    dict(id='S1', label='RUN', code='01', terminal=False)],
    transitions=[{'id': 'T1', 'from': 'S0', 'to': 'S1', 'guard': 'start', 'priority': 1, 'action': 'go', 'timing': 'next', 'evidenceRefs': ['A2']},
                 {'id': 'T2', 'from': 'S0', 'to': 'S0', 'guard': '!start'},
                 {'id': 'T3', 'from': 'S1', 'to': 'S1', 'guard': 'busy'}])
LAYOUT = dict(fsmRef='FSM-1', layoutRevision=2, nodePositions={'S0': dict(x=1, y=2)}, edgeRoutes={'T2': [[0, 0]]},
              viewport=dict(x=0, y=0, zoom=1))


def kinds(view):
    return [d['kind'] for d in view['diagnostics']]


class FsmViewModel(unittest.TestCase):
    def test_normal_fields_and_modes(self):
        for mode in fv.VIEW_MODES:
            self.assertEqual(fv.build_view(FSM, LAYOUT, mode)['mode'], mode)
        view = fv.build_view(FSM, LAYOUT)
        self.assertEqual(view['layoutState'], 'ready')
        t2 = next(t for t in view['fsm']['transitions'] if t['id'] == 'T2')
        self.assertEqual((t2['from'], t2['to']), ('S0', 'S0'))
        self.assertIsNone(t2['priority'])
        self.assertIsNone(view['fsm']['states'][1]['initial'])

    def test_unknown_not_completed(self):
        view = fv.build_view(FSM)
        self.assertEqual(len(view['fsm']['transitions']), 3)
        self.assertEqual(next(d for d in view['diagnostics'] if d['kind'] == 'priority-missing')['refs'], ['T2'])
        self.assertIn('reachability-undetermined', kinds(view))
        self.assertEqual(view['layoutState'], 'absent')

    def test_layout_change_keeps_digest_semantic_change_alters_it(self):
        a = fv.build_view(FSM, LAYOUT)
        moved = dict(LAYOUT, layoutRevision=3, nodePositions={'S0': dict(x=9, y=9)})
        self.assertEqual(a['semanticDigest'], fv.build_view(FSM, moved)['semanticDigest'])
        changed = copy.deepcopy(FSM)
        changed['transitions'][0]['guard'] = 'go'
        self.assertNotEqual(a['semanticDigest'], fv.build_view(changed, LAYOUT)['semanticDigest'])

    def test_diagnostics_are_separate(self):
        broken = copy.deepcopy(FSM)
        broken['states'][0]['initial'] = None
        broken['transitions'].append({'id': 'T4', 'from': 'S1', 'to': 'S9', 'guard': 'busy', 'priority': 1})
        k = kinds(fv.build_view(broken))
        for expected in ('initial-undefined', 'guard-duplicate', 'dangling-state'):
            self.assertIn(expected, k)

    def test_stale_or_invalid_layout(self):
        view = fv.build_view(FSM, dict(LAYOUT, fsmRef='FSM-2'))
        self.assertEqual(view['layoutState'], 'stale')
        self.assertIsNone(view['layout'])
        self.assertEqual(len(view['fsm']['states']), 2)
        bad = [dict(LAYOUT, nodePositions={'S9': dict(x=0, y=0)}), dict(LAYOUT, viewport=dict(x=0, y=0, zoom=0)),
               dict(LAYOUT, layoutRevision=-1), {k: v for k, v in LAYOUT.items() if k != 'viewport'},
               dict(LAYOUT, edgeRoutes={'T9': []}), dict(LAYOUT, extra=1)]
        model = fv.normalize_fsm(FSM)
        for layout in bad:
            with self.subTest(layout=layout), self.assertRaises(ValueError):
                fv.validate_layout(layout, model)

    def test_invalid_input(self):
        dup = copy.deepcopy(FSM)
        dup['states'].append(dict(id='S0'))
        for bad in (dup, dict(id='F', states=[dict(label='x')]), dict(id='F', transitions=[dict(id='T', to='S')]),
                    dict(id='F', transitions=[{'id': 'T', 'from': 'a', 'to': 'b', 'priority': '1'}]), []):
            with self.assertRaises(ValueError):
                fv.normalize_fsm(bad)
        with self.assertRaises(ValueError):
            fv.build_view(FSM, mode='graph')


if __name__ == '__main__':
    unittest.main()
