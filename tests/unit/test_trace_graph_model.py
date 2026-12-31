import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import trace_graph as tg

QUERY = {'snapshotId': 's1', 'profileId': 'p1', 'rootRefs': ['REQ-1'], 'direction': 'both',
         'relationKinds': [], 'reviewStates': [], 'maxDepth': 1, 'nodeBudget': 100}


def node(ref, **kw):
    return dict({'entityRef': ref, 'kind': 'rtl', 'label': ref, 'quality': 'exact'}, **kw)


def edge(tid, a, b, **kw):
    return dict({'traceId': tid, 'from': a, 'to': b, 'relation': 'implements', 'role': 'primary',
                 'reviewState': 'approved', 'resolutionState': 'resolved', 'direct': True}, **kw)


class TraceGraphModelTest(unittest.TestCase):
    def test_nested_field_identity_is_consistent(self):
        a = node('A', fieldRef='data')
        endpoint = {'entityRef': {'id': 'A', 'fieldId': 'data'}}
        self.assertTrue(tg.validate_graph([a, node('B')], [edge('T', endpoint, 'B')]))
        with self.assertRaises(ValueError):
            tg.validate_edge(edge('T', dict(endpoint, fieldRef='other'), 'B'))

    def test_query_valid_and_cursor(self):
        tg.validate_query(QUERY)
        tg.validate_query(dict(QUERY, cursor='c1'))

    def test_query_rejects(self):
        for key, bad in (('direction', ''), ('direction', 5), ('maxDepth', -1), ('maxDepth', True),
                         ('nodeBudget', 0), ('rootRefs', []), ('snapshotId', ''),
                         ('rootRefs', ['a', 'a']), ('cursor', '')):
            with self.assertRaises(ValueError, msg=key):
                tg.validate_query(dict(QUERY, **{key: bad}))
        missing = copy.deepcopy(QUERY)
        del missing['profileId']
        with self.assertRaises(ValueError):
            tg.validate_query(missing)
        with self.assertRaises(ValueError):
            tg.validate_query(dict(QUERY, extra=1))

    def test_direction_is_opaque_string(self):
        for value in ('forward', 'sideways', 'x-unspecified'):
            tg.validate_query(dict(QUERY, direction=value))

    def test_unlisted_review_states_are_unknown(self):
        for state in ('draft', 'rejected', 'weird'):
            self.assertEqual(tg.review_class(edge('t', 'A', 'B', reviewState=state)), 'unknown')

    def test_profile_mismatch(self):
        nodes = [node('A'), node('B')]
        edges = [edge('t1', 'A', 'B')]
        self.assertTrue(tg.validate_graph(nodes, edges, 's1', dict(QUERY, profileId='p2')))
        for bad in ('', None, 3):
            with self.assertRaises(ValueError):
                tg.validate_graph(nodes, edges, 's1', dict(QUERY, profileId=bad))
        with self.assertRaises(ValueError):
            tg.validate_graph(nodes, edges, 's1', {k: v for k, v in QUERY.items() if k != 'profileId'})

    def test_node_and_edge(self):
        tg.validate_node(node('A', fieldRef='f'))
        with self.assertRaises(ValueError):
            tg.validate_node({'entityRef': 'A'})
        with self.assertRaises(ValueError):
            tg.validate_edge(edge('t', 'A', 'B', direct='yes'))
        bad = edge('t', 'A', 'B')
        del bad['role']
        with self.assertRaises(ValueError):
            tg.validate_edge(bad)

    def test_graph_checks(self):
        nodes = [node('A'), node('B')]
        self.assertTrue(tg.validate_graph(nodes, [edge('t1', 'A', 'B')], 's1', QUERY))
        with self.assertRaises(ValueError):
            tg.validate_graph(nodes, [edge('t1', 'A', 'Z')])
        with self.assertRaises(ValueError):
            tg.validate_graph(nodes, [edge('t1', 'A', 'B'), edge('t1', 'B', 'A')])
        with self.assertRaises(ValueError):
            tg.validate_graph([node('A'), node('A')], [])
        with self.assertRaises(ValueError):
            tg.validate_graph(nodes, [], 's2', QUERY)
        with self.assertRaises(ValueError):
            tg.validate_graph(nodes, [], 's1', dict(QUERY, nodeBudget=1))

    def test_cycle_edges_kept(self):
        nodes = [node('A'), node('B')]
        edges = [edge('t1', 'A', 'B'), edge('t2', 'B', 'A')]
        self.assertTrue(tg.validate_graph(nodes, edges))

    def test_review_class_never_approved_for_candidate_or_stale(self):
        self.assertEqual(tg.review_class(edge('t', 'A', 'B')), 'approved')
        self.assertEqual(tg.review_class(edge('t', 'A', 'B', reviewState='candidate')), 'candidate')
        self.assertEqual(tg.review_class(edge('t', 'A', 'B', resolutionState='stale')), 'stale')
        self.assertEqual(tg.review_class(edge('t', 'A', 'B', reviewState='weird')), 'unknown')

    def test_inferred_path_is_edge_sequence_without_new_direct_trace(self):
        edges = [edge('t1', 'A', 'B'), edge('t2', 'B', 'C', direct=False)]
        path = tg.inferred_path(edges, ['t1', 't2'])
        self.assertEqual([e['traceId'] for e in path], ['t1', 't2'])
        self.assertEqual(len(edges), 2)
        with self.assertRaises(ValueError):
            tg.inferred_path(edges, ['t2', 't1'])
        with self.assertRaises(ValueError):
            tg.inferred_path(edges, ['nope'])

    def test_field_identity_is_preserved_at_endpoints_and_in_paths(self):
        nodes = [node('REQ'), node('RTL', fieldRef='a'), node('RTL', fieldRef='b')]
        edges = [edge('t1', 'REQ', {'id': 'RTL', 'fieldId': 'a'}),
                 edge('t2', {'id': 'RTL', 'fieldId': 'b'}, 'REQ')]
        self.assertTrue(tg.validate_graph(nodes, edges))
        with self.assertRaises(ValueError):
            tg.inferred_path(edges, ['t1', 't2'])
        with self.assertRaises(ValueError):
            tg.validate_graph(nodes, [edge('t3', 'REQ', {'id': 'RTL', 'fieldId': 'c'})])
        with self.assertRaises(ValueError):
            tg.validate_graph([node('RTL', entityRef={'id': 'RTL', 'fieldId': 'a'}, fieldRef='b')], [])
        with self.assertRaises(ValueError):
            tg.validate_graph([node('RTL', fieldRef='a'),
                               node('RTL', entityRef={'id': 'RTL', 'fieldId': 'a'})], [])
        self.assertEqual(tg.inferred_path([edges[0], edge('t3', {'id': 'RTL', 'fieldId': 'a'}, 'REQ')],
                                          ['t1', 't3'])[1]['traceId'], 't3')

    def test_profile_and_structured_roots(self):
        query = dict(QUERY, rootRefs=[{'id': 'RTL', 'fieldId': 'a'}])
        tg.validate_query(query)
        with self.assertRaises(ValueError):
            tg.validate_query(dict(query, rootRefs=[{'id': 'RTL'}, 'RTL']))
        with self.assertRaises(ValueError):
            tg.validate_graph([], [], 's1', query, profile_id='p2')
        self.assertEqual(tg.review_class(edge('t', 'A', 'B', reviewState='proposed')), 'candidate')
        self.assertEqual(tg.review_class(edge('t', 'A', 'B', reviewState='proposed',
                                              resolutionState='stale')), 'stale')


if __name__ == '__main__':
    unittest.main()
