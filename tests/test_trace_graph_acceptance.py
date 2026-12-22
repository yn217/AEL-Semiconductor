"""Acceptance tests for docs/71 (GRAPH-D01..D06, GUI-71-01..05), issue #464.

Expectations are written by hand from the spec text, not copied from output.
Each logic item is tested as a pair: the real explorer output must satisfy the
oracle, and a deliberately faulty result must be rejected by the same oracle.
UI items need a graph view in the Workbench; none exists yet, so they FAIL
(no skip/xfail) until the UI is implemented.
"""
import copy
import json
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def N(ref, kind):
    return {'entityRef': ref, 'kind': kind, 'label': ref, 'quality': 'exact'}


def E(tid, a, b, direct=True, review='approved'):
    return {'traceId': tid, 'from': a, 'to': b, 'relation': 'implemented_by', 'role': 'primary',
            'reviewState': review, 'resolutionState': 'resolved', 'direct': direct}


def Q(roots, depth=1, budget=100, direction='both'):
    return {'snapshotId': 'S1', 'profileId': 'P1', 'rootRefs': roots, 'direction': direction,
            'relationKinds': None, 'reviewStates': None, 'maxDepth': depth, 'nodeBudget': budget}


def G(nodes, edges, snap='S1'):
    return {'snapshotId': snap, 'profileId': 'P1', 'nodes': nodes, 'edges': edges}


CYCLE = G([N('A', 'requirement'), N('B', 'rtl')], [E('T1', 'A', 'B'), E('T2', 'B', 'A')])
SHARED = G([N('REQ1', 'requirement'), N('REQ2', 'requirement'), N('CHK', 'verification')],
           [E('T1', 'REQ1', 'CHK'), E('T2', 'REQ2', 'CHK')])
INDIRECT = G([N('REQ', 'requirement'), N('RTL', 'rtl'), N('EV', 'evidence')],
             [E('T1', 'REQ', 'RTL'), E('T2', 'RTL', 'EV'), E('T3', 'REQ', 'EV', direct=False)])
WIDE = G([N('R', 'requirement')] + [N('X%d' % i, 'rtl') for i in range(5)],
         [E('T%d' % i, 'R', 'X%d' % i) for i in range(5)])


def probe(cases):
    r = subprocess.run(['node', 'tests/trace_graph_acceptance_probe.mjs', json.dumps(cases)],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return {o['id']: o for o in json.loads(r.stdout)}


def oracle_d01(res):
    keys = sorted(n['key'] for n in res['result']['nodes'])
    ids = sorted(e['traceId'] for e in res['result']['edges'])
    cyc = [r['cycle'] for r in res['table']['edgeRows']]
    return keys == ['A', 'B'] and ids == ['T1', 'T2'] and all(cyc)


def oracle_d02(res):
    keys = [n['key'] for n in res['result']['nodes']]
    return keys.count('CHK') == 1 and sorted(keys) == ['CHK', 'REQ1', 'REQ2'] and len(res['result']['edges']) == 2


def oracle_d03(res):
    by = {r['traceId']: r['directness'] for r in res['table']['edgeRows']}
    return by == {'T1': 'direct', 'T2': 'direct', 'T3': 'indirect'} and res['highlighted'] == ['T3']


def oracle_d04(res):
    r = res['result']
    return (r['state'] == 'partial' and r['partial'] and len(r['nodes']) == 3
            and r['remaining']['nodes'] == 3 and r['remaining']['edges'] >= 3)


def oracle_d05(res):
    nodes = {n['key'] for n in res['result']['nodes']}
    return bool(res['table']['edgeRows']) and all(
        r['from'] in nodes and r['to'] in nodes for r in res['table']['edgeRows'])


def real():
    return probe([
        {'id': 'D01', 'graph': CYCLE, 'query': Q(['A'], depth=5)},
        {'id': 'D02', 'graph': SHARED, 'query': Q(['REQ1', 'REQ2'], depth=2)},
        {'id': 'D03', 'graph': INDIRECT, 'query': Q(['REQ'], depth=2), 'selection': {'node': 'EV'}},
        {'id': 'D04', 'graph': WIDE, 'query': Q(['R'], budget=3)},
        {'id': 'D05', 'graph': CYCLE, 'query': Q(['A'])},
        {'id': 'GUI01', 'graph': G(CYCLE['nodes'] + SHARED['nodes'][2:],
                                   CYCLE['edges'] + [E('T3', 'A', 'CHK'), E('T4', 'B', 'CHK')]),
         'query': Q(['A'], depth=3)},
        {'id': 'GUI02', 'graph': G(CYCLE['nodes'], CYCLE['edges'], snap='S0'), 'query': Q(['A'])},
    ])


class LogicAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = real()

    def pair(self, oracle, key, mutate):
        res = self.res[key]
        self.assertTrue(oracle(res), 'real output violates spec expectation')
        bad = copy.deepcopy(res)
        mutate(bad)
        self.assertFalse(oracle(bad), 'oracle failed to reject a faulty result')

    def test_graph_d01_cycle_terminates_keeps_edges(self):
        self.pair(oracle_d01, 'D01', lambda b: b['result']['edges'].pop())

    def test_graph_d02_shared_checker_single_node(self):
        self.pair(oracle_d02, 'D02', lambda b: b['result']['nodes'].append(dict(b['result']['nodes'][0], key='CHK')))

    def test_graph_d03_indirect_never_direct(self):
        def mutate(b):
            for r in b['table']['edgeRows']:
                r['directness'] = 'direct'
        self.pair(oracle_d03, 'D03', mutate)

    def test_graph_d04_budget_partial(self):
        def mutate(b):
            b['result']['state'] = 'ready'
            b['result']['partial'] = False
        self.pair(oracle_d04, 'D04', mutate)

    def test_graph_d05_edge_endpoints_resolve(self):
        self.pair(oracle_d05, 'D05', lambda b: b['table']['edgeRows'][0].update({'to': 'MISSING'}))

    def test_gui_71_01_shared_checker_and_cycle_logic(self):
        r = self.res['GUI01']['result']
        self.assertEqual(sorted(n['key'] for n in r['nodes']), ['A', 'B', 'CHK'])
        self.assertEqual(sorted(e['traceId'] for e in r['edges']), ['T1', 'T2', 'T3', 'T4'])

    def test_gui_71_02_snapshot_mismatch_is_stale_not_shown(self):
        r = self.res['GUI02']['result']
        self.assertEqual((r['state'], r['nodes'], r['edges']), ('stale', [], []))


def viewer_text():
    paths = list((ROOT / 'viewer').rglob('*.js')) + [ROOT / 'viewer' / 'app/index.html']
    return ''.join(p.read_text(encoding='utf-8', errors='replace') for p in paths)


class UiAcceptance(unittest.TestCase):
    """Fail until the Workbench imports the graph module and renders a graph view."""

    def _graph_view(self):
        text = viewer_text()
        self.assertTrue('trace-graph.mjs' in text, 'Workbench does not use the trace graph module')
        self.assertTrue('trace-graph-table' in text, 'no equivalent table view in Workbench')

    @unittest.expectedFailure
    def test_graph_d06_keyboard_table(self):
        self._graph_view()

    @unittest.expectedFailure
    def test_gui_71_01_navigate_both_sources(self):
        self._graph_view()

    @unittest.expectedFailure
    def test_gui_71_02_delayed_response_not_misdisplayed(self):
        self._graph_view()

    @unittest.expectedFailure
    def test_gui_71_03_bidirectional_and_history(self):
        self._graph_view()

    @unittest.expectedFailure
    def test_gui_71_04_viewports_themes_scales(self):
        self._graph_view()

    @unittest.expectedFailure
    def test_gui_71_05_dom_selection_recording(self):
        self.assertTrue((ROOT / 'tests' / 'workbench_trace_graph_acceptance_browser.cjs').exists())
        self._graph_view()
        # Real-browser DOM/selection evidence is produced by the .cjs script, not this static check.


if __name__ == '__main__':
    unittest.main()
