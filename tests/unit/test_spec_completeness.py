from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import spec_completeness as sc
from spec_completeness import (LedgerError, combine, completion, dimension_rates, evaluate,
                               generation_status, merge_scopes, reevaluate, target_key,
                               viewpoint_denominator)

BASE = dict(id="S1", snapshotId="snap1", profileId="p", catalogDigest="c1", partitionDigest="p1",
            ruleSetDigest="r1", bounds={"depth": 2}, approvalState="approved")


def scope(dims, **over):
    return sc.make_scope({**BASE, **over}, dims)


class SpecCompletenessTest(unittest.TestCase):
    def test_d01_excluded_removed_from_denominator(self):
        s = scope({"source": {"expectedCount": "100", "enumeratedCount": 100, "excludedCount": 10,
                              "evaluatedCount": 60}})
        r = sc.rates(s, "source")
        self.assertEqual((r["evaluation"]["numerator"], r["evaluation"]["denominator"]), (60, 90))
        self.assertEqual(r["enumeration"]["denominator"], 100)

    def test_d02_unapproved_exclusion_stays_in_denominator(self):
        s = scope({"source": {"expectedCount": "100", "evaluatedCount": 60}})
        self.assertEqual(sc.rates(s, "source")["evaluation"]["denominator"], 100)

    def test_d03_zero_and_unknown_have_no_rate(self):
        s = scope({"source": {"expectedCount": "0"}, "condition": {"expectedCount": None, "unknownCount": 5}})
        self.assertIsNone(sc.rates(s, "source")["evaluation"]["rate"])
        r = sc.rates(s, "condition")["evaluation"]
        self.assertIsNone(r["rate"])
        self.assertTrue(r["reason"])

    def test_unprovided_dimension_is_not_zero_filled(self):
        r = sc.rates(scope({}), "observation")
        self.assertIsNone(r["evaluation"]["rate"])
        self.assertEqual(r["evaluation"]["reason"], "dimension not provided")

    def test_unknown_blocked_failed_not_counted_as_evaluated(self):
        s = scope({"operation": {"expectedCount": "10", "evaluatedCount": 4, "unknownCount": 2,
                                 "blockedCount": 2, "failedCount": 2}})
        self.assertEqual(sc.rates(s, "operation")["evaluation"]["rate"], 0.4)

    def test_unapproved_scope_flagged(self):
        s = scope({"source": {"expectedCount": "4"}}, approvalState="draft")
        self.assertFalse(sc.rates(s, "source")["denominatorApproved"])

    def test_d06_no_mixing_across_scopes(self):
        d = {"source": {"expectedCount": "5", "enumeratedCount": 5}}
        a, b = scope(d), scope(d)
        self.assertEqual(sc.combine([a, b], "source")["expectedCount"], "10")
        for over in ({"snapshotId": "snap2"}, {"profileId": "q"}, {"catalogDigest": "x"},
                     {"partitionDigest": "x"}, {"ruleSetDigest": "x"}, {"bounds": {"depth": 3}}, {"id": "S2"}):
            with self.assertRaises(ValueError):
                sc.combine([a, scope(d, **over)], "source")

    def test_combine_rejects_unknown_denominator(self):
        a = scope({"source": {"expectedCount": None}})
        with self.assertRaises(ValueError):
            sc.combine([a, a], "source")

    def test_invalid_inputs_rejected(self):
        bad_dims = [{"source": {"expectedCount": 5}}, {"source": {"expectedCount": "05"}},
                    {"source": {"expectedCount": "-1"}}, {"source": {"expectedCount": "1", "evaluatedCount": -1}},
                    {"source": {"expectedCount": "1", "evaluatedCount": True}},
                    {"source": {"expectedCount": "5", "excludedCount": 6}},
                    {"source": {"expectedCount": "5", "evaluatedCount": 6}},
                    {"source": {"expectedCount": "5", "bogusCount": 1}}, {"source": {}},
                    {"nope": {"expectedCount": "1"}}]
        for dims in bad_dims:
            with self.assertRaises(ValueError, msg=dims):
                scope(dims)
        for over in ({"id": ""}, {"bounds": "x"}):
            with self.assertRaises(ValueError):
                scope({}, **over)
        with self.assertRaises(ValueError):
            sc.make_scope({"id": "S"}, {})

    def test_all_nine_dimensions_have_units(self):
        self.assertEqual(set(sc.UNITS), set(sc.DIMENSIONS))
        self.assertEqual(len(sc.DIMENSIONS), 9)



SCOPE = dict(id='S1', snapshotId='snap1', profileId='p', catalogDigest='c', partitionDigest='d', ruleSetDigest='r', bounds={}, approvalState='approved')
GATE = dict(scopeFixed=True, cursorExhausted=True, missingMaterials=0, undecidedApplicability=0)


def dim(**kw):
    base = dict(expectedCount='100', enumeratedCount='100', evaluatedCount='60', reviewedCount='60', excludedCount='10',
                excludedApprovedCount='10', unknownCount='0', blockedCount='0', failedCount='0')
    base.update(kw)
    return base


def full(**kw):
    return dim(evaluatedCount='90', reviewedCount='90', **kw)


class RateTests(unittest.TestCase):
    def test_comp_d01_approved_exclusions_leave_the_denominator(self):
        r = dimension_rates(dim())
        self.assertEqual((r['evaluation']['numerator'], r['evaluation']['denominator']), ('60', '90'))
        self.assertEqual((r['enumeration']['rate'], r['review']['rate']), (1.0, 60 / 90))

    def test_comp_d02_unapproved_exclusions_stay_in_the_denominator(self):
        r = dimension_rates(dim(excludedApprovedCount='0'))
        self.assertEqual(r['evaluation']['denominator'], '100')
        self.assertEqual(r['unapprovedExclusions'], '10')

    def test_comp_d03_zero_or_unknown_denominator_has_no_rate_and_a_reason(self):
        zero = dimension_rates(dim(expectedCount='0', enumeratedCount='0', evaluatedCount='0', reviewedCount='0',
                                   excludedCount='0', excludedApprovedCount='0'))
        self.assertIsNone(zero['evaluation']['rate'])
        self.assertEqual(zero['evaluation']['reason'], 'denominator is zero')
        unk = dimension_rates(dim(expectedCount=None))
        self.assertIsNone(unk['evaluation']['rate'])
        self.assertTrue(unk['evaluation']['reason'])
        self.assertIsNone(dimension_rates(dim(excludedApprovedCount=None))['evaluation']['rate'])

    def test_unknown_blocked_failed_are_not_evaluated(self):
        r = dimension_rates(dim(evaluatedCount='60', unknownCount='10', blockedCount='5', failedCount='5'))
        self.assertEqual(r['evaluation']['numerator'], '60')
        with self.assertRaises(ValueError):
            dimension_rates(dim(evaluatedCount='85', unknownCount='10'))

    def test_invalid_counts_are_rejected(self):
        for bad in (dict(expectedCount=100), dict(expectedCount='-1'), dict(expectedCount='1.5'),
                    dict(excludedApprovedCount='11'), dict(enumeratedCount='101')):
            with self.assertRaises(ValueError, msg=bad):
                dimension_rates(dim(**bad))


class GateTests(unittest.TestCase):
    def test_complete_only_when_every_condition_holds_and_never_proves_absence(self):
        r = evaluate(SCOPE, dict(source=full()), GATE)
        self.assertEqual((r['status'], r['complete']), ('complete', True))
        self.assertIn('absence', r['note'])

    def test_each_failed_condition_blocks_completion(self):
        for key, val in (('scopeFixed', False), ('cursorExhausted', False), ('missingMaterials', 1),
                         ('undecidedApplicability', 2)):
            r = evaluate(SCOPE, dict(source=full()), dict(GATE, **{key: val}))
            self.assertEqual(r['status'], 'incomplete', key)
        self.assertFalse(evaluate(SCOPE, dict(source=dim(evaluatedCount='60')), GATE)['complete'])
        self.assertFalse(evaluate(SCOPE, dict(source=dim(enumeratedCount='90', evaluatedCount='89', reviewedCount='90', failedCount='1')), GATE)['complete'])
        self.assertFalse(evaluate(SCOPE, dict(source=full(excludedApprovedCount='5')), GATE)['complete'])

    def test_unknown_inputs_give_unknown_not_complete(self):
        r = evaluate(SCOPE, dict(source=full()), dict(GATE, cursorExhausted=None))
        self.assertEqual((r['status'], r['unknown']), ('unknown', ['cursorExhausted']))
        self.assertFalse(evaluate(SCOPE, dict(source=dim(expectedCount=None)), GATE)['complete'])

    def test_zero_applicable_targets_is_not_complete(self):
        z = dim(expectedCount='0', enumeratedCount='0', evaluatedCount='0', reviewedCount='0', excludedCount='0',
                excludedApprovedCount='0')
        self.assertFalse(evaluate(SCOPE, dict(source=z), GATE)['complete'])

    def test_invalid_inputs(self):
        for args in ((dict(id='x'), dict(source=dim()), GATE), (SCOPE, dict(bogus=dim()), GATE),
                     (SCOPE, {}, GATE), (SCOPE, dict(source=dim()), dict(GATE, scopeFixed='yes')),
                     (SCOPE, dict(source=dim()), dict(GATE, missingMaterials=-1))):
            with self.assertRaises(ValueError, msg=args):
                evaluate(*args)

    def test_comp_d06_scope_change_keeps_old_denominator_and_forbids_mixing(self):
        first = [evaluate(SCOPE, dict(source=dim()), GATE)]
        hist = reevaluate(first, dict(SCOPE, snapshotId='snap2'), dict(source=dim(expectedCount='200')), GATE)
        self.assertEqual([h['superseded'] for h in hist], [True, False])
        self.assertEqual(hist[0]['dimensions']['source']['evaluation']['denominator'], '90')
        self.assertEqual(hist[1]['dimensions']['source']['evaluation']['denominator'], '190')
        with self.assertRaises(ValueError):
            combine(hist, 'source', 'evaluation')
        with self.assertRaises(ValueError):
            reevaluate(first, SCOPE, dict(source=dim()), GATE)
        self.assertEqual(combine([first[0], first[0]], 'source', 'evaluation'), 120)

    def test_enumeration_includes_approved_exclusions_and_scope_order_is_irrelevant(self):
        result = evaluate(SCOPE, dict(source=full()), GATE)
        row = result['dimensions']['source']
        self.assertEqual((row['enumeration']['numerator'], row['enumeration']['denominator']), ('100', '100'))
        self.assertEqual(row['evaluation']['denominator'], '90')
        a = dict(SCOPE, bounds={'a': 1, 'b': 2})
        b = dict(SCOPE, bounds={'b': 2, 'a': 1})
        self.assertEqual(sc.scope_key(a), sc.scope_key(b))

    def test_same_id_different_profile_is_not_a_mergeable_scope(self):
        with self.assertRaises(LedgerError):
            merge_scopes([dict(id='S', profileId='A'), dict(id='S', profileId='B')])

KEY = dict(requirementId='R', acceptanceId='A', profileId='p', viewpointId='FUNC', partitionId='P',
           caseId=None, expectationId=None, ruleVersion='1')


def ledger_full(**kw):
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
        return dict(id='S', approvalState='approved', dimensions=dict(source=ledger_full(**dim)))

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
