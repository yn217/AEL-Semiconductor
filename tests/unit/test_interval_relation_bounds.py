import itertools
import unittest

from sael.combination.behavior_exploration import make_event, make_interval, check_relation


def event(cycle):
    return make_event(str(cycle), 'event', 'fifo', 'clk', cycle)


def interval(lo, hi, left=True, right=True):
    return make_interval(event(lo), event(hi), start_inclusive=left, end_inclusive=right)


def points(lo, hi, left, right):
    return set(range(lo if left else lo + 1, (hi if right else hi - 1) + 1))


class IntervalBoundsTests(unittest.TestCase):
    def test_small_intervals_match_independent_set_oracle(self):
        cases = list(itertools.product(range(3), range(3), (False, True), (False, True)))
        for a in cases:
            av = points(*a)
            for cycle in range(4):
                self.assertEqual(check_relation(event(cycle), interval(*a), 'during')['status'],
                                 'satisfied' if cycle in av else 'violated')
                self.assertEqual(check_relation(interval(*a), event(cycle), 'interrupted_by')['status'],
                                 'satisfied' if cycle in av and cycle < max(av) else 'violated')
            for b in cases:
                bv = points(*b)
                self.assertEqual(check_relation(interval(*a), interval(*b), 'overlap')['status'],
                                 'satisfied' if av & bv else 'violated')
                self.assertEqual(check_relation(interval(*a), interval(*b), 'during')['status'],
                                 'satisfied' if av <= bv else 'violated')

    def test_large_interval_does_not_materialize_cycles(self):
        huge = interval(0, 10**12, False, False)
        self.assertEqual(check_relation(event(10**12 - 1), huge, 'during')['status'], 'satisfied')
        self.assertEqual(check_relation(huge, event(10**12 - 1), 'interrupted_by')['status'], 'violated')
        self.assertEqual(check_relation(huge, interval(10**12, 10**12 + 1), 'overlap')['status'], 'violated')


if __name__ == '__main__':
    unittest.main()
