from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from extraction_expectation import apply_result, matrix, reinjection_check, summarize


def ob(i, state='HAS_REQUIREMENT', chapter='C1', perspective='exception', **kw):
    return dict(id=i, sourceState=state, chapter=chapter, perspective=perspective, **kw)


class SummaryTests(unittest.TestCase):
    def test_spec_example_8420_by_30_is_provisional_87_09(self):
        got = summarize([ob('P%d' % i, 'HAS_REQUIREMENT' if i < 220000 else 'PERSPECTIVE_UNPROCESSED')
                         for i in range(252600)], 'PROVISIONAL')
        self.assertEqual((got['processing']['percent'], got['processing']['provisional']), (87.09, True))
        self.assertEqual(len(got['unprocessedIds']), 32600)
        self.assertFalse(got['processing']['complete'])

    def test_exclusion_keeps_denominator_and_remainder(self):
        obs = [ob('a', approved=True), ob('b', excludedApproved=True), ob('c'), ob('d', 'FAILED')]
        got = summarize(obs, 'FIXED')
        self.assertEqual((got['approval']['numerator'], got['approval']['denominator']), (1, 4))
        self.assertEqual(got['remainingIds'], ['c', 'd'])
        self.assertEqual(got['resolved']['numerator'], 2)
        self.assertEqual(got['unprocessedIds'], ['d'])

    def test_zero_and_unknown_denominator_have_no_percent(self):
        self.assertIsNone(summarize([], 'FIXED')['processing']['percent'])
        self.assertFalse(summarize([], 'FIXED')['processing']['complete'])
        self.assertIsNone(summarize([ob('a')], 'UNKNOWN')['processing']['percent'])

    def test_provisional_and_superseded_never_complete(self):
        for state in ('PROVISIONAL', 'SUPERSEDED'):
            self.assertFalse(summarize([ob('a', approved=True)], state)['approval']['complete'])
        self.assertTrue(summarize([ob('a', approved=True)], 'FIXED')['approval']['complete'])

    def test_unprocessed_or_stale_approval_is_not_counted(self):
        got = summarize([ob('a', 'STALE', approved=True), ob('b', 'UNPARSED', excludedApproved=True)], 'FIXED')
        self.assertEqual((got['approval']['numerator'], got['resolved']['numerator']), (0, 0))

    def test_invalid_input_rejected(self):
        for bad in ([ob('a'), ob('a')], [ob('a', 'DONE')], [dict(id='a', sourceState='FAILED')]):
            with self.assertRaises(ValueError):
                summarize(bad)
        with self.assertRaises(ValueError):
            summarize([], 'MAYBE')


class MatrixTests(unittest.TestCase):
    def test_cells_filter_and_cursor_paging(self):
        obs = [ob('%d-%d' % (c, p), 'FAILED' if c == 3 else 'HAS_REQUIREMENT', 'C%d' % c, 'p%d' % p)
               for c in range(5) for p in range(3)]
        first = matrix(obs, limit=4)
        self.assertEqual((len(first['cells']), first['total'], first['nextCursor']), (4, 15, 4))
        seen = list(first['cells'])
        cursor = first['nextCursor']
        while cursor is not None:
            page = matrix(obs, cursor=cursor, limit=4)
            seen += page['cells']
            cursor = page['nextCursor']
        self.assertEqual(len(seen), 15)
        only = matrix(obs, only_unprocessed=True)
        self.assertEqual({c['chapter'] for c in only['cells']}, {'C3'})
        self.assertEqual(matrix(obs, chapter='C1', perspective='p2')['cells'][0]['expected'], 1)

    def test_bad_paging_rejected(self):
        for kw in (dict(cursor=-1), dict(limit=0), dict(limit=501)):
            with self.assertRaises(ValueError):
                matrix([], **kw)


class ReinjectionTests(unittest.TestCase):
    def test_union_must_partition_parent(self):
        self.assertTrue(reinjection_check(['a', 'b', 'c'], [['a'], ['b', 'c']])['ok'])
        got = reinjection_check(['a', 'b', 'c'], [['a', 'b'], ['b', 'x']])
        self.assertEqual((got['ok'], got['missing'], got['extra'], got['duplicated']), (False, ['c'], ['x'], ['b']))

    def test_only_validated_ids_become_processed(self):
        obs = [ob('a', 'FAILED'), ob('b', 'FAILED')]
        out = apply_result(obs, ['a'], {'a': 'HAS_REQUIREMENT', 'b': 'HAS_REQUIREMENT'})
        self.assertEqual([o['sourceState'] for o in out], ['HAS_REQUIREMENT', 'FAILED'])
        self.assertEqual(obs[0]['sourceState'], 'FAILED')
        old = [ob('a', 'STALE', approved=True, excludedApproved=True)]
        updated = apply_result(old, ['a'], {'a': 'HAS_REQUIREMENT'})[0]
        self.assertFalse(updated['approved'] or updated['excludedApproved'])
        with self.assertRaises(ValueError):
            apply_result(obs, ['a'], {'a': 'FAILED'})


if __name__ == '__main__':
    unittest.main()
