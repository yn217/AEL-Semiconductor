from hashlib import sha256
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from combination_impact import Node, DependencyIndex, canonical, digest, meaning_digest, impact, impact_path


def key(name):
    return ('Anchor', name, None, 'default')


class ImpactTest(unittest.TestCase):
    def test_meaning_projection_separates_metadata_sets_and_behavior(self):
        record = dict(schemaVersion=1, kind='OperationDefinition', id='OP', profileId='default',
                      sourceAnchorRefs=['B', 'A'], componentRef='C', instancePath=['top'],
                      resourceRefs=['Y', 'X'], phases=[{'id': 'PRE'}], title='old', revision=1)
        first = meaning_digest(record)
        self.assertEqual(first, meaning_digest(dict(record, title='new', revision=2,
                                                    sourceAnchorRefs=['A', 'B'], resourceRefs=['X', 'Y'])))
        self.assertNotEqual(first, meaning_digest(dict(record, phases=[{'id': 'POST'}])))
        with self.assertRaises(ValueError):
            meaning_digest(dict(record, unexpected=True))
        with self.assertRaises(ValueError):
            meaning_digest(dict(record, resourceRefs=['X', 'X']))

    def test_canonical_vector_and_invalid_values(self):
        raw = '["COMB-DIGEST-1","meaning",{"a":1,"日本語":"値"}]'.encode()
        self.assertEqual(digest('meaning', {'日本語': '値', 'a': 1}), sha256(raw).hexdigest())
        for invalid in (1.5, float('nan'), 2 ** 53, '\ud800'):
            with self.assertRaises((ValueError, UnicodeError)):
                canonical(invalid)

    def test_scope_missing_cycles_and_limits(self):
        a, b, c = map(key, 'ABC')
        nodes = {a: Node('a'), b: Node('b')}
        edges = [(a, b, 'uses', True), (b, a, 'uses', True)]
        first = DependencyIndex(nodes, edges).scope(a, 'profile', 'v1')
        second = DependencyIndex(dict(reversed(list(nodes.items()))), reversed(edges)).scope(a, 'profile', 'v1')
        self.assertTrue(first['complete'])
        self.assertEqual(first['digest'], second['digest'])
        self.assertIsNone(DependencyIndex(nodes, edges).scope(a, 'profile', 'v1', max_nodes=1)['digest'])
        missing = DependencyIndex(nodes, edges + [(b, c, 'uses', True)]).scope(a, 'profile', 'v1')
        self.assertEqual(missing['missing'], [c])
        self.assertIsNone(missing['digest'])

    def test_removed_edges_multiple_causes_and_partial(self):
        a, b, c, d = map(key, 'ABCD')
        nodes = {k: Node('old') for k in (a, b, c, d)}
        edges = [(b, a, 'uses', True), (c, b, 'uses', True), (d, c, 'uses', True)]
        before = DependencyIndex(nodes, edges)
        updated = dict(nodes)
        updated[a] = Node('new')
        after = DependencyIndex(updated, edges[1:])
        result = impact(before, after)
        self.assertTrue(result['complete'])
        self.assertEqual(impact_path(result, a, d), (a, b, c, d))
        self.assertEqual({x['cause'] for x in result['items'][d]}, {a, b})
        partial = impact(before, after, max_visits=1)
        self.assertFalse(partial['complete'])
        self.assertTrue(partial['frontier'])

    def test_location_only_does_not_change_scope_digest(self):
        a = key('A')
        old = DependencyIndex({a: Node('meaning', 'raw1', (1,))}, [])
        new = DependencyIndex({a: Node('meaning', 'raw2', (2,))}, [])
        self.assertEqual(old.scope(a, 'p', 'v')['digest'], new.scope(a, 'p', 'v')['digest'])
        self.assertEqual(impact(old, new)['causes'][a], 'location_only')


if __name__ == '__main__':
    unittest.main()
