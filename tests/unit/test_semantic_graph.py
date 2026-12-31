from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import semantic_graph as sg

UNK = {f: "not specified in fixture" for f in sg.UNKNOWN_FIELDS}


def N(nid, kind, name=None, path=(), scope="S1", **kw):
    return dict({'id': nid, 'kind': kind, 'name': name or nid, 'path': list(path), 'scopeId': scope,
                 'unknownReasons': UNK}, **kw)


def E(eid, a, b, kind, **kw):
    return dict({'edgeId': eid, 'fromNodeId': a, 'toNodeId': b, 'kind': kind, 'origin': 'EXPLICIT',
                 'evidenceRefs': ['EV1'], 'sourceOccurrenceRefs': ['OCC1']}, **kw)


FIFO_NODES = [N('WR', 'Event'), N('RD', 'Event'), N('RST', 'Event'), N('FLUSH', 'Event'),
              N('OCC', 'Resource'), N('WPTR', 'Resource'), N('RPTR', 'Resource'), N('FULL', 'State')]
FIFO_EDGES = [E('E1', 'WR', 'OCC', 'UPDATES'), E('E2', 'RD', 'OCC', 'UPDATES'), E('E3', 'RST', 'OCC', 'UPDATES'),
              E('E4', 'WR', 'WPTR', 'UPDATES'), E('E5', 'RD', 'RPTR', 'UPDATES'), E('E6', 'FULL', 'OCC', 'READS')]


def run(g, policy=None):
    rows = sg.obligations(g, {'S1'}, 'r1')
    return sg.run_patterns(g, rows, policy or {})


class BuildTest(unittest.TestCase):
    def test_profile_identity_and_confirmed_alias_evidence(self):
        nodes = [N('A', 'Signal', 'x', profileId='P1'), N('B', 'Signal', 'x', profileId='P2')]
        graph = sg.build(nodes, [E('E1', 'A', 'B', 'ALIAS_OF', reviewState='CONFIRMED'),
                                 E('E2', 'A', 'A', 'READS', reviewState='CONFIRMED', evidenceRefs=[])])
        self.assertEqual(set(graph['nodes']), {'A', 'B'})
        self.assertEqual({e['code'] for e in graph['errors']},
                         {'ALIAS_SCOPE_MISMATCH', 'CONFIRMATION_EVIDENCE_MISSING'})

    def test_same_name_different_path_stays_separate(self):
        g = sg.build([N('A', 'Signal', 'full', ['top', 'u0']), N('B', 'Signal', 'full', ['top', 'u1'])], [])
        self.assertEqual(set(g['nodes']), {'A', 'B'})
        self.assertEqual(g['errors'], [])

    def test_identical_key_is_reported_not_merged(self):
        g = sg.build([N('A', 'Signal', 'x'), N('B', 'Signal', 'x')], [])
        self.assertEqual(g['errors'][0]['code'], 'DUPLICATE_KEY')
        self.assertEqual(set(g['nodes']), {'A'})

    def test_module_and_instance_are_separate(self):
        g = sg.build([N('M', 'Module', 'fifo'), N('I', 'Instance', 'fifo', ['top'])],
                     [E('X', 'I', 'M', 'INSTANCE_OF')])
        self.assertEqual(g['errors'], [])

    def test_rejections(self):
        bad = [N('K', 'Bogus'), dict(N('U', 'Signal'), unknownReasons={}), N('', 'Signal')]
        g = sg.build(bad + [N('A', 'Signal')], [
            E('e1', 'A', 'ZZ', 'READS'), E('e2', 'A', 'A', 'NOPE'), E('e3', 'A', 'A', 'READS', origin='X'),
            E('e4', 'A', 'A', 'READS', condition={'op': 'AND', 'args': []}),
            E('e5', 'A', 'A', 'READS', origin='INFERRED', reviewState='CONFIRMED')])
        self.assertEqual([x['code'] for x in g['errors']],
                         ['NODE_KIND_UNKNOWN', 'UNKNOWN_REASON_MISSING', 'NODE_ID_INVALID_OR_DUPLICATE',
                          'EDGE_ENDPOINT_UNKNOWN', 'EDGE_KIND_UNKNOWN', 'EDGE_ORIGIN_UNKNOWN', 'CONDITION_INVALID',
                          'INFERENCE_CANNOT_BE_CONFIRMED_AS_SPEC'])

    def test_and_condition_kept_as_one_ast_and_timing_stays_none(self):
        cond = {'op': 'AND', 'args': [{'op': 'ATOM', 'ref': 'a'}, {'op': 'ATOM', 'ref': 'b'}]}
        g = sg.build([N('A', 'Event'), N('B', 'Resource')], [E('E', 'A', 'B', 'UPDATES', condition=cond)])
        self.assertEqual(g['edges'][0]['condition'], cond)
        self.assertIsNone(g['edges'][0]['timing'])


class PatternTest(unittest.TestCase):
    def test_priority_and_domain_candidates_are_scoped(self):
        nodes = [N('A', 'Event'), N('B', 'Event'), N('R', 'Resource'),
                 N('S1', 'Signal', clockDomain='clk1'), N('S2', 'Signal', clockDomain='clk2')]
        edges = [E('a', 'A', 'R', 'UPDATES'), E('b', 'B', 'R', 'UPDATES'),
                 E('priority', 'A', 'B', 'PRIORITY_OVER'), E('cross', 'S1', 'S2', 'READS')]
        findings = run(sg.build(nodes, edges))['findings']
        self.assertFalse(any(f['patternId'] == 'PAT-006' for f in findings))
        self.assertTrue(any(f['patternId'] == 'PAT-009' for f in findings))

    def test_fifo_multiple_updaters(self):
        r = run(sg.build(FIFO_NODES, FIFO_EDGES))
        hit = [f for f in r['findings'] if f['patternId'] == 'PAT-001']
        self.assertEqual([f['resource'] for f in hit], ['OCC'])
        self.assertEqual(hit[0]['nodeIds'], ['OCC', 'RD', 'RST', 'WR'])
        self.assertEqual(hit[0]['status'], 'CANDIDATE')

    def test_separate_pointers_not_merged(self):
        r = run(sg.build(FIFO_NODES, FIFO_EDGES))
        self.assertFalse([f for f in r['findings'] if f['patternId'] == 'PAT-001' and f['resource'] in ('WPTR', 'RPTR')])

    def test_update_read_conflict(self):
        r = run(sg.build(FIFO_NODES, FIFO_EDGES))
        self.assertEqual([f['resource'] for f in r['findings'] if f['patternId'] == 'PAT-002'], ['OCC'])

    def test_csr_w1c_hw_set(self):
        g = sg.build([N('SW', 'Event'), N('HW', 'Event'), N('BF', 'BitField')],
                     [E('a', 'SW', 'BF', 'WRITES'), E('b', 'HW', 'BF', 'UPDATES')])
        self.assertEqual(len([f for f in run(g)['findings'] if f['patternId'] == 'PAT-001']), 1)

    def test_rejected_edge_ignored(self):
        edges = [dict(e, reviewState='REJECTED') if e['edgeId'] == 'E3' else e for e in FIFO_EDGES]
        f = [x for x in run(sg.build(FIFO_NODES, edges))['findings'] if x['patternId'] == 'PAT-001'][0]
        self.assertNotIn('RST', f['nodeIds'])

    def test_missing_edge_is_not_a_finding_and_not_completeness(self):
        g = sg.build([N('A', 'Resource')], [])
        r = run(g)
        self.assertEqual(r['findings'], [])
        self.assertIsNone(r['complete'])

    def test_cycle_terminates_and_self_loop(self):
        g = sg.build([N('A', 'State'), N('B', 'State'), N('C', 'State')],
                     [E('1', 'A', 'B', 'TRIGGERS'), E('2', 'B', 'A', 'TRIGGERS'), E('3', 'C', 'C', 'TRANSITIONS_TO')])
        cyc = sorted(f['nodeIds'] for f in run(g)['findings'] if f['patternId'] == 'PAT-013')
        self.assertEqual(cyc, [['A', 'B'], ['C']])

    def test_unresolved_alias_and_missing_evidence(self):
        g = sg.build([N('A', 'Signal', aliasOf='GHOST'), N('B', 'Signal'), N('C', 'Signal')],
                     [E('1', 'B', 'C', 'ALIAS_OF', evidenceRefs=[], sourceOccurrenceRefs=[])])
        pats = sorted(f['patternId'] for f in run(g)['findings'])
        self.assertEqual(pats, ['PAT-018', 'PAT-018', 'PAT-019'])

    def test_truncation_keeps_frontier_and_is_not_complete(self):
        g = sg.build(FIFO_NODES, FIFO_EDGES)
        r = run(g, {'maxFindings': 1})
        self.assertTrue(r['truncated'])
        self.assertFalse(r['complete'] is None)
        self.assertTrue(r['frontier'])

    def test_resume_preserves_findings_and_obligations(self):
        g = sg.build(FIFO_NODES, FIFO_EDGES)
        obligations = sg.obligations(g, {'S1'}, 'r1')
        full = sg.run_patterns(g, obligations, dict(maxFindings=1000, maxSteps=100000))
        cursor, findings = None, []
        for _ in range(100):
            batch = sg.run_patterns(g, obligations, dict(maxFindings=1, maxSteps=100000), cursor)
            findings.extend(batch['findings'])
            cursor = batch['cursor']
            if cursor is None:
                break
        self.assertIsNone(cursor)
        self.assertEqual(findings, full['findings'])
        self.assertEqual(batch['obligations'], full['obligations'])

    def test_step_budget_cut_leaves_cycle_obligations_open(self):
        g = sg.build(FIFO_NODES, FIFO_EDGES)
        r = run(g, {'maxSteps': 1})
        self.assertTrue(r['truncated'])
        self.assertTrue([o for o in r['obligations'] if o['patternId'] == 'PAT-013' and o['status'] == 'open'])


class ObligationTest(unittest.TestCase):
    def test_type_limited_and_exclusion_reason_kept(self):
        g = sg.build(FIFO_NODES, FIFO_EDGES)
        rows = sg.obligations(g, {'S1'}, 'r1', {('OCC', 'PAT-002'): 'out of this review'})
        self.assertLess(len(rows), len(g['nodes']) * len(sg.PATTERNS))
        ex = [o for o in rows if o['status'] == 'excluded']
        self.assertEqual(ex[0]['reason'], 'out of this review')
        self.assertFalse([o for o in rows if o['nodeId'] == 'WR' and o['patternId'] == 'PAT-001'])

    def test_rates_report_unparsed_sources(self):
        g = sg.build(FIFO_NODES, FIFO_EDGES)
        r = run(g)
        rt = sg.rates(g, r['obligations'], ['s1', 's2'], ['s1'])
        self.assertEqual(rt['unparsedSources'], ['s2'])
        self.assertEqual(rt['obligationsReturned'], rt['obligationsTotal'])

    def test_stale_on_occurrence_change_keeps_rows(self):
        edges = [E('E1', 'WR', 'OCC', 'UPDATES', sourceOccurrenceRefs=['OCC9']),
                 E('E2', 'RD', 'RPTR', 'UPDATES')]
        g = sg.build(FIFO_NODES, edges)
        rows = sg.obligations(g, {'S1'}, 'r1')
        g2, rows2 = sg.mark_stale(g, rows, ['OCC9'])
        self.assertEqual(len(rows2), len(rows))
        self.assertEqual(g2['edges'][0]['reviewState'], 'STALE')
        st = {o['nodeId'] for o in rows2 if o['status'] == 'stale'}
        self.assertTrue({'WR', 'OCC'} <= st)
        self.assertNotIn('RD', st)

    def test_scale_index_no_pair_scan(self):
        nodes = [N(f'R{i}', 'Resource') for i in range(2000)] + [N(f'W{i}', 'Event') for i in range(2000)]
        edges = [E(f'e{i}', f'W{i}', f'R{i}', 'UPDATES') for i in range(2000)]
        r = run(sg.build(nodes, edges))
        self.assertEqual(r['findings'], [])


if __name__ == '__main__':
    unittest.main()
