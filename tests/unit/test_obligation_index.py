import unittest
from itertools import product

from sael.core.obligation_index import ObligationIndex
from sael.core.expected_set import IdSet


class ObligationIndexTests(unittest.TestCase):
    def test_partition_digest_preserves_canonical_bytes(self):
        import hashlib
        import json
        index = ObligationIndex([('範囲', ['a', 'b'], [('pack', 1)]),
                                 ('other', ['c'], ['x'])])
        encoded = json.dumps(index.parts, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.assertEqual(index.digest(), hashlib.sha256(encoded).hexdigest())

    def test_product_oracle_and_sparse_pages(self):
        parts = [('empty', [], ['p']), ('A', ['x', 'y'], ['p', 'q']),
                 ('B', ['z'], ['r'])]
        index = ObligationIndex(parts)
        oracle = [(scope, o, p) for scope, os, ps in parts for o, p in product(os, ps)]
        self.assertEqual(index.count, len(oracle))
        for i, key in enumerate(oracle):
            self.assertEqual(index.key(i), key)
            self.assertEqual(index.ordinal(key), i)
        self.assertIsNone(index.ordinal(('A', 'missing', 'p')))
        selected = IdSet([(1, 3), (4, 20)])
        page, cursor = index.page(selected, limit=2)
        self.assertEqual(page, [(1, oracle[1]), (2, oracle[2])])
        self.assertEqual(cursor, 4)
        self.assertEqual(index.page(selected, cursor, 2), ([(4, oracle[4])], None))

    def test_large_product_is_not_materialized(self):
        index = ObligationIndex([('S', range(34000), range(90))])
        self.assertEqual(index.count, 3060000)
        self.assertEqual(index.key(3059999), ('S', 33999, 89))
        self.assertEqual(len(index.expected()), 3060000)
        self.assertEqual(len(index.page(cursor=3059998)[0]), 2)

    def test_duplicate_and_order_identity(self):
        with self.assertRaises(ValueError):
            ObligationIndex([('S', ['x', 'x'], ['p'])])
        a = ObligationIndex([('S', ['x', 'y'], ['p'])])
        b = ObligationIndex([('S', ['y', 'x'], ['p'])])
        self.assertNotEqual(a.digest(), b.digest())
        with self.assertRaises(IndexError):
            a.key(2)

    def test_real_pack_order_matches_stream(self):
        from sael.core import ip_perspective_packs as packs
        registry = packs.load_packs()
        scopes = [dict(scopeId='S', ipKinds=['fifo'], profiles=['sync'], status='confirmed',
                       occurrences=['A', 'B'])]
        common = ['PER-001']
        index = packs.indexed_obligations(scopes, registry, common)
        for i, (scope, occurrence, pack, revision, perspective) in enumerate(
                packs.iter_obligations(scopes, registry, common)):
            self.assertEqual(index.key(i), (scope, occurrence, (pack, revision, perspective)))
        self.assertEqual(index.count, packs.obligation_count(scopes, registry, common))

