from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from spec_completeness import (LedgerError, completion, dimension_rates, generation_status,
                               merge_scopes, target_key, viewpoint_denominator)

KEY = dict(requirementId='R', acceptanceId='A', profileId='p', viewpointId='FUNC', partitionId='P',
           caseId=None, expectationId=None, ruleVersion='1')


def full(**kw):
    d = dict(expectedCount='10', enumeratedCount='10', evaluatedCount='10', reviewedCount='10')
    return dict(d, **kw)


class Rates(unittest.TestCase):
    def test_d01_excluded_removed_from_denominator(self):
        r = dimension_rates(dict(expectedCount='100', excludedCount='10', evaluatedCount='60', enumeratedCount='100'))
        self.assertEqual(r['evaluation']['rate'], (60, 90))
        self.assertEqual(r['enumeration']['rate'], (100, 100))

    def test_d03_zero_and_unknown_have_no_rate(self):
        self.assertEqual(dimension_rates(dict(expectedCount='0'))['evaluation'],
                         dict(rate=None, reason='zero_denominator'))
        r = dimension_rates(dict(expectedCount=None, unknownCount='3'))
        self.assertEqual(r['evaluation']['reason'], 'denominator_unknown')
        self.assertEqual(r['undecided'], 3)

    def test_bad_counts_rejected(self):
        for bad in (dict(expectedCount='5', excludedCount='6'), dict(expectedCount=10), dict(expectedCount='01')):
            with self.assertRaises(LedgerError):
                dimension_rates(bad)

    def test_d06_scope_mixing_refused(self):
        with self.assertRaises(LedgerError):
            merge_scopes([dict(id='S1'), dict(id='S2')])


class Gate(unittest.TestCase):
    def scope(self, **dim):
        return dict(id='S', approvalState='approved', dimensions=dict(source=full(**dim)))

    def test_complete(self):
        self.assertEqual(completion(self.scope(), cursor_consumed=True), (True, []))

    def test_d04_missing_figure_caption_blocks(self):
        ok, why = completion(self.scope(), cursor_consumed=True, unavailable_artifacts=1)
        self.assertFalse(ok)
        self.assertIn('source_material_missing', why)

    def test_blockers(self):
        ok, why = completion(self.scope(unknownCount='1', failedCount='1', reviewedCount='9'), cursor_consumed=False)
        self.assertFalse(ok)
        for r in ('cursor_not_consumed', 'source:undecided', 'source:blocked_or_failed', 'source:not_reviewed'):
            self.assertIn(r, why)

    def test_unapproved_scope_and_unknown_denominator(self):
        s = self.scope()
        s['approvalState'] = 'draft'
        s['dimensions']['source']['expectedCount'] = None
        ok, why = completion(s, cursor_consumed=True)
        self.assertFalse(ok)
        self.assertIn('scope_not_fixed', why)
        self.assertIn('source:denominator_unknown', why)


class Targets(unittest.TestCase):
    def test_viewpoints_17(self):
        self.assertEqual(viewpoint_denominator(4, 2), 4 * 2 * 17)

    def test_key(self):
        self.assertEqual(len(target_key(**KEY)), 8)
        for bad in (dict(KEY, model='x'), dict(KEY, viewpointId='CDC/RDC'), dict(KEY, ruleVersion=None)):
            with self.assertRaises(LedgerError):
                target_key(**bad)
        missing = dict(KEY)
        del missing['partitionId']
        with self.assertRaises(LedgerError):
            target_key(**missing)

    def test_generation_examples(self):
        keys = [f'k{i}' for i in range(120)]
        s = generation_status(keys, [f'k{i % 40}' for i in range(50)])
        self.assertEqual((s['unprocessed'], s['planSatisfied']), (80, 0))
        s = generation_status(keys, [f'k{i}' for i in range(50)] + ['extra', 'k0'])
        self.assertEqual((s['unprocessed'], s['planSatisfied'], s['extraCandidates']), (70, 0, 1))
        self.assertEqual(generation_status(keys, ['k1'], ['k1', 'k9'])['planSatisfied'], 1)


if __name__ == '__main__':
    unittest.main()
