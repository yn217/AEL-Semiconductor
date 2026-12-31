from itertools import combinations_with_replacement, product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from exploration_plan import (KINDS, mixed_radix, new_cursor, page, product_count, progress,
                              scope_statement, skeleton_at, skeleton_count)

PLAN = dict(id='PLAN-1', revision=1)


class SkeletonTests(unittest.TestCase):
    def test_large_catalog_random_access(self):
        operations = range(1_000_000_000)
        for kind, arity in (("simultaneous_pair", 2), ("simultaneous_triple", 3)):
            total = skeleton_count(kind, len(operations))
            self.assertEqual(skeleton_at(kind, operations, 0), (0,) * arity)
            self.assertEqual(skeleton_at(kind, operations, total - 1), (len(operations) - 1,) * arity)

    def test_exp_d01_ten_operations_give_55_100_and_220(self):
        self.assertEqual([skeleton_count(kind, 10) for kind in KINDS], [55, 100, 220])
        self.assertEqual([skeleton_count(kind, 0) for kind in KINDS], [0, 0, 0])
        self.assertEqual([skeleton_count(kind, 1) for kind in KINDS], [1, 1, 1])

    def test_counts_and_every_ordinal_match_itertools_for_small_catalogs(self):
        for n in range(0, 9):
            ops = [f'O{i}' for i in range(n)]
            oracles = {'simultaneous_pair': list(combinations_with_replacement(ops, 2)),
                       'ordered_pair': list(product(ops, repeat=2)),
                       'simultaneous_triple': list(combinations_with_replacement(ops, 3))}
            for kind, expected in oracles.items():
                self.assertEqual(skeleton_count(kind, n), len(expected), (kind, n))
                self.assertEqual([skeleton_at(kind, ops, i) for i in range(len(expected))], expected, (kind, n))

    def test_symmetry_is_merged_only_for_simultaneous_and_order_is_kept_otherwise(self):
        ops = ['READ', 'WRITE']
        ordered = {skeleton_at('ordered_pair', ops, i) for i in range(4)}
        self.assertIn(('READ', 'WRITE'), ordered)
        self.assertIn(('WRITE', 'READ'), ordered)  # direction is never merged
        same = {skeleton_at('simultaneous_pair', ops, i) for i in range(3)}
        self.assertEqual(same, {('READ', 'READ'), ('READ', 'WRITE'), ('WRITE', 'WRITE')})  # one READ/WRITE, plus diagonal

    def test_invalid_inputs_are_rejected(self):
        for call in (lambda: skeleton_count('quad', 3), lambda: skeleton_count('ordered_pair', -1),
                     lambda: skeleton_count('ordered_pair', True), lambda: skeleton_at('ordered_pair', ['A'], 1),
                     lambda: skeleton_at('ordered_pair', ['A'], -1), lambda: skeleton_at('ordered_pair', ['A'], '0')):
            with self.assertRaises(ValueError):
                call()


class ProductAndCursorTests(unittest.TestCase):
    def test_mixed_radix_matches_itertools_product(self):
        sizes = (3, 1, 4, 2)
        expected = list(product(*(range(s) for s in sizes)))
        self.assertEqual(product_count(sizes), len(expected))
        self.assertEqual([mixed_radix(i, sizes) for i in range(len(expected))], expected)
        self.assertEqual(product_count((3, 0, 5)), 0)
        self.assertEqual(mixed_radix(5, iter((2, 3))), (1, 2))
        self.assertLess(progress(2 ** 60, 2 ** 60 - 1)['rate'], 1.0)
        with self.assertRaises(ValueError):
            mixed_radix(0, (3, 0, 5))

    def test_exp_d05_a_2_to_54_denominator_is_exact_and_not_expanded(self):
        sizes = (2,) * 54
        self.assertEqual(product_count(sizes), 2 ** 54)
        self.assertNotEqual(int(float(2 ** 54 + 1)), 2 ** 54 + 1)  # a float would silently lose the +1
        last = mixed_radix(2 ** 54 - 1, sizes)
        self.assertEqual(last, (1,) * 54)
        self.assertEqual(mixed_radix(2 ** 53 + 1, sizes)[:2], (1, 0))
        items, cursor = page(PLAN, new_cursor('PLAN-1', 1), 2 ** 54, lambda o: mixed_radix(o, sizes), size=5)
        self.assertEqual([i['ordinal'] for i in items], ['0', '1', '2', '3', '4'])
        self.assertEqual((cursor['nextOrdinal'], cursor['exhausted']), ('5', False))
        big = dict(cursor, nextOrdinal=str(2 ** 54 - 2))
        items, cursor = page(PLAN, big, 2 ** 54, lambda o: mixed_radix(o, sizes), size=10)
        self.assertEqual(len(items), 2)
        self.assertTrue(cursor['exhausted'])

    def test_exp_d02_120_targets_stop_at_50_leaving_70_without_gaps_or_duplicates(self):
        total, produce = 120, lambda o: f'T{o}'
        items, cursor = page(PLAN, new_cursor('PLAN-1', 1), total, produce, size=50)
        self.assertEqual((len(items), cursor['nextOrdinal'], cursor['exhausted']), (50, '50', False))
        self.assertEqual(total - int(cursor['nextOrdinal']), 70)
        seen = [i['value'] for i in items]
        while not cursor['exhausted']:
            items, cursor = page(PLAN, cursor, total, produce, size=50)
            seen += [i['value'] for i in items]
        self.assertEqual(seen, [f'T{i}' for i in range(120)])
        again, cursor = page(PLAN, cursor, total, produce, size=50)  # past the end stays empty and exhausted
        self.assertEqual((again, cursor['exhausted']), ([], True))

    def test_exp_d06_a_cursor_of_another_revision_or_plan_is_rejected(self):
        cursor = new_cursor('PLAN-1', 1)
        for other in (dict(id='PLAN-1', revision=2), dict(id='PLAN-2', revision=1)):
            with self.assertRaises(ValueError):
                page(other, cursor, 10, str)

    def test_cursor_and_page_validation(self):
        for bad in ('-1', '01', '1.5', '', 'x', 7, None, '１'):
            with self.assertRaises(ValueError, msg=repr(bad)):
                page(PLAN, dict(new_cursor('PLAN-1', 1), nextOrdinal=bad), 10, str)
        for size in (0, 201, True, '5'):
            with self.assertRaises(ValueError, msg=repr(size)):
                page(PLAN, new_cursor('PLAN-1', 1), 10, str, size=size)
        items, cursor = page(PLAN, new_cursor('PLAN-1', 1), 0, str)
        self.assertEqual((items, cursor['exhausted']), ([], True))  # empty catalog: nothing, exhausted

    def test_a_known_total_is_never_closed_early_and_counts_are_validated(self):
        with self.assertRaises(ValueError):  # producer stops at 3 of 10: not "exhausted"
            page(PLAN, new_cursor('PLAN-1', 1), 10, lambda o: o if o < 3 else None)
        for total in (True, -1, '10', 1.5):
            with self.assertRaises(ValueError, msg=repr(total)):
                page(PLAN, new_cursor('PLAN-1', 1), total, str)
        with self.assertRaises(ValueError):  # exhausted claimed while 5 of 10 are unprocessed
            page(PLAN, dict(new_cursor('PLAN-1', 1), nextOrdinal='5', exhausted=True), 10, str)
        for state in (1, None, 'yes'):
            with self.assertRaises(ValueError, msg=repr(state)):
                page(PLAN, dict(new_cursor('PLAN-1', 1), exhausted=state), 10, str)
        for total, done in ((True, 0), (-5, 0), (10, -1), (10, 1.5), (10, True), (10, 'a'), (10, 11)):
            with self.assertRaises(ValueError, msg=repr((total, done))):
                progress(total, done)
        self.assertEqual(progress(10 ** 400, 10 ** 399)['rate'], 0.1)  # no OverflowError on huge exact counts

    def test_unknown_total_does_not_pretend_to_be_exhausted_and_rates_are_null(self):
        items, cursor = page(PLAN, new_cursor('PLAN-1', 1), None, lambda o: o if o < 7 else None, size=5)
        self.assertEqual((len(items), cursor['exhausted']), (5, False))
        items, cursor = page(PLAN, cursor, None, lambda o: o if o < 7 else None, size=5)
        self.assertEqual((len(items), cursor['exhausted'], cursor['nextOrdinal']), (2, True, '7'))
        self.assertIsNone(progress(None, 3)['rate'])
        self.assertIsNone(progress(0, 0)['rate'])
        self.assertEqual(progress(4, 1)['rate'], 0.25)
        self.assertEqual(progress(2 ** 54, 1)['total'], str(2 ** 54))  # exact decimal string, not a float


class ScopeStatementTests(unittest.TestCase):
    def test_the_ten_operation_scope_states_what_is_explored_and_what_is_not_without_merging_them(self):
        got = scope_statement(10)
        self.assertEqual([(r['kind'], r['count']) for r in got['enumerated']],
                         [('simultaneous_pair', 55), ('ordered_pair', 100), ('simultaneous_triple', 220)])
        # Independent oracle: the unexplored kinds, counted by brute force.
        self.assertEqual(sum(1 for _ in product(range(10), repeat=3)), 1000)
        self.assertEqual(sum(1 for _ in combinations_with_replacement(range(10), 4)), 715)
        self.assertEqual([(r['kind'], r['count']) for r in got['notEnumerated']],
                         [('ordered_triple', 1000), ('simultaneous_quad', 715), ('arity_five_or_more', None)])
        self.assertEqual(got['maxArity'], 3)
        for phrase in ('not a completeness claim', 'nothing listed is evaluated or approved', 'before phase/resource/time'):
            self.assertIn(phrase, got['note'])
        # Order is not collapsed: ordered pairs (100) are not the 55 simultaneous pairs, and 1000 ordered triples are
        # not the 220 simultaneous triples.
        counts = {r['kind']: r['count'] for r in got['enumerated'] + got['notEnumerated']}
        self.assertNotEqual(counts['ordered_pair'], counts['simultaneous_pair'])
        self.assertNotEqual(counts['ordered_triple'], counts['simultaneous_triple'])

    def test_small_and_invalid_sizes(self):
        zero = scope_statement(0)
        self.assertEqual([r['count'] for r in zero['enumerated']], [0, 0, 0])
        self.assertEqual([r['count'] for r in zero['notEnumerated'][:2]], [0, 0])
        one = scope_statement(1)
        self.assertEqual([r['count'] for r in one['enumerated']], [1, 1, 1])
        self.assertEqual([r['count'] for r in one['notEnumerated'][:2]], [1, 1])
        for bad in (-1, 1.5, True, '3', None):
            with self.assertRaises(ValueError, msg=bad):
                scope_statement(bad)


if __name__ == '__main__':
    unittest.main()
