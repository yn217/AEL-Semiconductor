from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from exploration_status import completion, reevaluation_diff


def res(status, digest):
    return dict(status=status, digest=digest)


class DiffTests(unittest.TestCase):
    OLD = {'a': 'd1', 'b': 'd2', 'c': 'd3', 'd': 'd4'}

    def test_exp_at_05_changed_and_removed_targets_go_stale_and_only_the_delta_is_re_evaluated(self):
        results = {'a': res('reviewed', 'd1'), 'b': res('proposed', 'd2'), 'c': res('reviewed', 'd3'), 'd': res('blocked', 'd4')}
        new = {'a': 'd1', 'b': 'd2X', 'd': 'd4', 'e': 'd5'}      # b changed, c removed, e added
        diff = reevaluation_diff(self.OLD, new, results)
        self.assertEqual((diff['stale'], diff['keep'], diff['unresolved']), (['b', 'c'], ['a'], ['d']))
        self.assertEqual((diff['changed'], diff['removed'], diff['added']), (['b'], ['c'], ['e']))
        self.assertEqual(diff['evaluate'], ['b', 'e'])  # a is kept, d stays blocked (retried explicitly, not silently)

    def test_unchanged_plan_re_evaluates_nothing_and_missing_results_are_evaluated(self):
        diff = reevaluation_diff(self.OLD, dict(self.OLD), {'a': res('reviewed', 'd1')})
        self.assertEqual((diff['stale'], diff['evaluate'], diff['keep']), ([], ['b', 'c', 'd'], ['a']))
        self.assertEqual(reevaluation_diff({}, {}, {})['evaluate'], [])

    def test_pending_results_are_re_evaluated_and_a_changed_plan_input_makes_everything_stale(self):
        for status in ('queued', 'running', 'stale'):
            diff = reevaluation_diff({'a': 'd'}, {'a': 'd'}, {'a': res(status, 'd')})
            self.assertEqual((diff['keep'], diff['pending'], diff['evaluate']), ([], ['a'], ['a']), status)
        same = reevaluation_diff({'a': 'd'}, {'a': 'd'}, {'a': res('reviewed', 'd')}, 'in1', 'in1')
        self.assertEqual((same['keep'], same['inputsChanged']), (['a'], False))
        moved = reevaluation_diff({'a': 'd'}, {'a': 'd'}, {'a': res('reviewed', 'd')}, 'in1', 'in2')
        self.assertEqual((moved['stale'], moved['keep'], moved['evaluate'], moved['inputsChanged']), (['a'], [], ['a'], True))

    def test_inconsistent_inputs_are_rejected(self):
        for status in ('reveiwed', None, ['x'], 5):
            with self.assertRaises(ValueError, msg=status):
                reevaluation_diff({'a': 'd'}, {'a': 'd'}, {'a': res(status, 'd')})
        for old, new, results in (({'a': 'd'}, {'a': 'd'}, {'z': res('proposed', 'd')}),
                                  ({'a': 'd'}, {'a': 'd'}, {'a': res('proposed', 'other')}),
                                  ({'a': 'd'}, {'a': 'd'}, {'a': 'proposed'}),
                                  ({'a': 'd'}, {'a': 5}, {}), ([], {}, {}), ({}, {}, [])):
            with self.assertRaises(ValueError, msg=(old, new, results)):
                reevaluation_diff(old, new, results)


class CompletionTests(unittest.TestCase):
    def test_empty_scope_has_no_evaluation_or_review_evidence(self):
        result = completion(0, 0, True, {})
        self.assertTrue(result['enumerationComplete'])
        self.assertFalse(result['evaluationComplete'])
        self.assertFalse(result['reviewComplete'])
        with self.assertRaises(ValueError):
            completion(1, 1, 'false', {'a': 'reviewed'})

    def test_exp_at_10_three_stages_are_separate(self):
        done = {str(i): 'proposed' for i in range(4)}
        got = completion(4, 4, True, done)
        self.assertEqual((got['state'], got['enumerationComplete'], got['evaluationComplete'], got['reviewComplete']),
                         ('evaluated', True, True, False))
        reviewed = completion(4, 4, True, {k: 'reviewed' for k in done})
        self.assertEqual((reviewed['state'], reviewed['reviewComplete']), ('reviewed', True))
        some = completion(4, 4, True, dict(done, **{'0': 'reviewed'}), reviewed_required=2)
        self.assertEqual((some['state'], some['reviewComplete']), ('evaluated', False))

    def test_blocked_failed_unknown_and_budget_stops_are_never_complete(self):
        for bad in ('blocked', 'failed', 'unknown', 'canceled'):
            got = completion(3, 3, True, {'a': 'proposed', 'b': 'proposed', 'c': bad})
            self.assertEqual((got['state'], got['evaluationComplete']), ('enumerated', False), bad)
        stopped = completion(3, 3, True, {'a': 'reviewed', 'b': 'reviewed', 'c': 'reviewed'}, budget_stopped=True)
        self.assertEqual((stopped['state'], stopped['enumerationComplete'], stopped['budgetStopped']), ('partial', False, True))
        stale = completion(2, 2, True, {'a': 'stale', 'b': 'proposed'})
        self.assertEqual((stale['evaluationComplete'], stale['stale']), (False, 1))

    def test_unknown_total_and_unexhausted_enumeration_stay_partial_with_honest_counts(self):
        got = completion(None, 5, False, {'a': 'proposed'})
        self.assertEqual((got['state'], got['totalKnown'], got['remaining'], got['enumerated']), ('partial', False, None, 5))
        self.assertFalse(completion(None, 5, True, {})['enumerationComplete'])   # exhausted without a known total
        short = completion(10, 6, True, {})                                       # producer stopped early
        self.assertEqual((short['enumerationComplete'], short['remaining']), (False, 4))

    def test_unknown_statuses_and_a_zero_review_requirement_are_refused(self):
        for status in ('weird', ['x'], None):
            with self.assertRaises(ValueError, msg=status):
                completion(1, 1, True, {'a': status})
        for required in (0, True, -1, '1'):
            with self.assertRaises(ValueError, msg=required):
                completion(2, 2, True, {'a': 'reviewed', 'b': 'proposed'}, reviewed_required=required)
        pending = completion(2, 2, True, {'a': 'queued', 'b': 'running'})
        self.assertEqual((pending['evaluated'], pending['state']), (0, 'enumerated'))

    def test_invalid_counts_are_rejected(self):
        for args in ((-1, 0, True, {}), (3, 4, True, {}), (3, -1, True, {}), (3, 1, True, {'a': 'x', 'b': 'y'}),
                     (True, 0, True, {}), (3, 3, True, [])):
            with self.assertRaises(ValueError, msg=args):
                completion(*args)


if __name__ == '__main__':
    unittest.main()
