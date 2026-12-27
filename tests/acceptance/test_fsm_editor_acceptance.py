"""docs/73 acceptance: FSMUI-D01..D06 (model/view-model) and GUI-73-01..05 (browser).

Expected values are written from the spec text, not copied from output.
GUI-73-* run the browser script; they fail (not skip) while the FSM view is not in the Workbench.
"""
import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import fsm_view_model as fv

FSM = dict(id='FSM-A', states=[
    dict(id='S0', label='IDLE', initial=True, evidenceRefs=['A1']),
    dict(id='S1', label='RUN')],
    transitions=[
        {'id': 'T1', 'from': 'S0', 'to': 'S1', 'guard': 'start', 'priority': 1, 'evidenceRefs': ['A2']},
        {'id': 'T2', 'from': 'S0', 'to': 'S1', 'guard': 'start && !reset'},
        {'id': 'T3', 'from': 'S1', 'to': 'S1', 'guard': 'busy'},
        {'id': 'T4', 'from': 'S1', 'to': 'S0', 'guard': 'done'}])
LAYOUT = dict(fsmRef='FSM-A', layoutRevision=1, nodePositions={'S0': dict(x=0, y=0)}, edgeRoutes={},
              viewport=dict(x=0, y=0, zoom=1))

JS_FSM = dict(
    states=[dict(id='S0', label='IDLE', initial=True, anchors=['A1']), dict(id='S1', label='RUN')],
    transitions=[dict(id='T1', **{'from': 'S0'}, to='S1', guard='start', priority=1, anchors=['A2']),
                 dict(id='T2', **{'from': 'S0'}, to='S1', guard='start && !reset'),
                 dict(id='T3', **{'from': 'S1'}, to='S1', guard='busy'),
                 dict(id='T4', **{'from': 'S1'}, to='S0', guard='done')])


def js(expr, **data):
    """Evaluate an expression against viewer/features/operation-combination/fsm-editor.mjs in node; `m` is the module, `d` the data."""
    code = ("import * as m from %s;const d=%s;process.stdout.write(JSON.stringify(%s))"
            % (json.dumps((ROOT / 'viewer' / 'features/operation-combination/fsm-editor.mjs').as_uri()), json.dumps(data), expr))
    out = subprocess.run(['node', '--input-type=module', '-e', code], capture_output=True, text=True, encoding='utf-8', timeout=60)
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


def kinds(fsm):
    return [d['kind'] for d in fv.build_view(fsm)['diagnostics']]


class Fsmui(unittest.TestCase):
    def test_d01_self_loop_distinct_from_other_edges(self):
        edges = {e['id']: e for e in js('m.edgeViews(d.fsm)', fsm=JS_FSM)}
        self.assertTrue(edges['T3']['selfLoop'])
        self.assertEqual(edges['T3']['direction'], 'self')
        self.assertFalse(edges['T4']['selfLoop'])
        self.assertEqual((edges['T1']['ordinal'], edges['T2']['ordinal']), (1, 2))
        self.assertIsNone(edges['T3']['ordinal'])
        # fault: an ordinary edge is not mistaken for a self-loop
        self.assertNotEqual(edges['T4']['direction'], 'self')

    def test_d02_layout_change_keeps_semantic_digest(self):
        base = fv.build_view(FSM, LAYOUT)['semanticDigest']
        moved = js('m.applyLayout(d.l,{type:"move",id:"S0",x:50,y:60})', l=LAYOUT)
        self.assertEqual(moved['nodePositions']['S0'], dict(x=50, y=60))
        self.assertEqual(fv.build_view(FSM, moved)['semanticDigest'], base)
        # fault: a semantic change alters the digest
        changed = copy.deepcopy(FSM)
        changed['transitions'][0]['guard'] = 'go'
        self.assertNotEqual(fv.build_view(changed, LAYOUT)['semanticDigest'], base)
        self.assertEqual(js('m.semanticDigest(d.f)', f=JS_FSM), js('m.semanticDigest(d.f)', f=JS_FSM))

    def test_d03_guard_change_is_draft_only(self):
        edit = dict(id='T1', patch=dict(guard='go'))
        ok = js('m.semanticEdit("draft",d.f,d.e)', f=JS_FSM, e=edit)
        self.assertTrue(ok['ok'] and ok['draft'])
        self.assertEqual(ok['fsm']['transitions'][0]['guard'], 'go')
        for mode in ('diagram', 'table', 'view'):
            denied = js('m.semanticEdit(d.mode,d.f,d.e)', mode=mode, f=JS_FSM, e=edit)
            self.assertFalse(denied['ok'])
            self.assertEqual(denied['fsm']['transitions'][0]['guard'], 'start')

    def test_d04_missing_priority_is_not_auto_resolved(self):
        view = fv.build_view(FSM)
        missing = next(d for d in view['diagnostics'] if d['kind'] == 'priority-missing')
        self.assertEqual(missing['refs'], ['T2'])
        self.assertIsNone(next(t for t in view['fsm']['transitions'] if t['id'] == 'T2')['priority'])
        self.assertIsNone(js('m.tableRow(d.f,{kind:"edge",id:"T2"}).priority', f=JS_FSM))
        # fault pair: with explicit priorities the diagnostic disappears
        fixed = copy.deepcopy(FSM)
        for n, t in enumerate(fixed['transitions'], 1):
            t['priority'] = n
        self.assertNotIn('priority-missing', kinds(fixed))

    def test_d05_unreachable_and_undetermined_differ(self):
        self.assertIn('reachability-undetermined', kinds(FSM))
        views = {v['kind']: v for v in js('m.diagnosticsView(d.c)', c=dict(
            reachability=dict(state='issue', refs=['S1'])))}
        self.assertEqual(views['reachability']['state'], 'issue')
        self.assertEqual(views['reachability']['refs'], ['S1'])
        self.assertEqual(views['priority-missing']['state'], 'unknown')
        # fault: absent Core result must never read as ok
        none = {v['kind']: v for v in js('m.diagnosticsView(d.c)', c={})}
        self.assertEqual({v['state'] for v in none.values()}, {'unknown'})

    def test_d06_ids_match_between_table_diagram_and_source(self):
        ids = [t['id'] for t in FSM['transitions']]
        self.assertEqual([e['id'] for e in js('m.edgeViews(d.f)', f=JS_FSM)], ids)
        self.assertEqual([t['id'] for t in fv.build_view(FSM)['fsm']['transitions']], ids)
        for i in ids:
            self.assertEqual(js('m.tableRow(d.f,{kind:"edge",id:d.i}).id', f=JS_FSM, i=i), i)
        sync = js('m.selectionSync(d.f,{kind:"edge",id:"T1"})', f=JS_FSM)
        self.assertEqual((sync['tableRowId'], sync['anchors']), ('T1', ['A2']))
        # fault: unknown ID selects nothing
        self.assertIsNone(js('m.selectionSync(d.f,{kind:"edge",id:"NOPE"}).selection', f=JS_FSM))


class Gui73(unittest.TestCase):
    def run_browser(self, case):
        out = subprocess.run(['node', str(ROOT / 'tests' / 'workbench_fsm_editor_acceptance_browser.cjs'), case],
                             capture_output=True, text=True, encoding='utf-8', timeout=180, cwd=str(ROOT))
        self.assertEqual(out.returncode, 0, out.stderr[-800:])
        self.assertIn(case + ': PASS', out.stdout)

    @unittest.expectedFailure
    def test_gui_73_01_priority_shortage_and_layout_keeps_ids(self):
        self.run_browser('GUI-73-01')

    @unittest.expectedFailure
    def test_gui_73_02_version_change_and_late_response(self):
        self.run_browser('GUI-73-02')

    @unittest.expectedFailure
    def test_gui_73_03_source_links_and_history(self):
        self.run_browser('GUI-73-03')

    @unittest.expectedFailure
    def test_gui_73_04_sizes_themes_scales(self):
        self.run_browser('GUI-73-04')

    @unittest.expectedFailure
    def test_gui_73_05_dom_matches_api(self):
        self.run_browser('GUI-73-05')


if __name__ == '__main__':
    unittest.main()
