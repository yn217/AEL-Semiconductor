from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from formal_report import normalize_report

GOOD = dict(taskRef='T', propertyRef='P', toolStatus='proven', provenance='tool', vacuous=False, coverReached=True,
            assumptions=[dict(id='A1', satisfiable=True)])


def report(*entries, **extra):
    return dict(kind='formal', snapshotId='S', profileId='default', tool='fv', results=list(entries), **extra)


def one(entry):
    return normalize_report(report(entry), 'S', 'default')['results'][0]


class FormalReportTests(unittest.TestCase):
    def test_form_d01_a_depth_limited_pass_is_not_an_unbounded_proof(self):
        proven = one(GOOD)
        self.assertEqual((proven['normalizedStatus'], proven['proofScope'], proven['acceptance']), ('proven', 'unbounded', 'reviewable'))
        bounded = one(dict(GOOD, depth=32))
        self.assertEqual((bounded['normalizedStatus'], bounded['proofScope'], bounded['depth']), ('bounded_no_cex', 'bounded', 32))
        self.assertIn('bounded_result_not_proof', bounded['diagnostics'])
        self.assertEqual(one(dict(GOOD, toolStatus='no_cex'))['diagnostics'], ['bound_missing'])  # bound unknown: said so
        self.assertEqual(one(dict(GOOD, toolStatus='PROVEN'))['toolStatus'], 'PROVEN')  # the raw status is kept verbatim

    def test_form_d02_contradictory_or_vacuous_proofs_are_blocked_and_unchecked_ones_incomplete(self):
        bad = one(dict(GOOD, assumptions=[dict(id='A1', satisfiable=True), dict(id='A2', satisfiable=False)]))
        self.assertEqual((bad['acceptance'], bad['blocking']), ('blocked', ['contradictory_assumption:A2']))
        self.assertEqual(one(dict(GOOD, vacuous=True))['acceptance'], 'blocked')
        for change, marker in ((dict(assumptions=[]), 'assumptions_not_listed'), (dict(vacuous=None), 'vacuity_unchecked'),
                               (dict(assumptions=[dict(id='A', satisfiable=None)]), 'assumption_unchecked:A'),
                               (dict(coverReached=None), 'cover_unchecked')):
            got = one(dict(GOOD, **change))
            self.assertEqual(got['acceptance'], 'incomplete', change)
            self.assertIn(marker, got['incomplete'])

    def test_form_d03_unreached_cover_is_shown_beside_the_proof_not_folded_into_it(self):
        got = one(dict(GOOD, coverReached=False))
        self.assertEqual((got['normalizedStatus'], got['acceptance'], got['coverReached']), ('proven', 'incomplete', False))
        self.assertIn('antecedent_cover_unreached', got['incomplete'])

    def test_form_d04_blackboxes_and_d05_undecided_results_and_d06_counterexample_origin(self):
        self.assertEqual(one(dict(GOOD, blackboxes=['u_mem']))['blackboxes'], ['u_mem'])
        for status in ('timeout', 'error', 'canceled', 'something_new', None, 5):
            got = one(dict(GOOD, toolStatus=status))
            self.assertNotIn(got['normalizedStatus'], ('proven', 'bounded_no_cex', 'falsified'), status)
            self.assertEqual(got['acceptance'], 'incomplete')
            self.assertIn('undecided', got['incomplete'])
        self.assertEqual(one(dict(GOOD, toolStatus='something_new'))['normalizedStatus'], 'unknown')
        falsified = one(dict(GOOD, toolStatus='fail', counterexample=dict(steps=[1, 2])))
        self.assertEqual((falsified['normalizedStatus'], falsified['acceptance']), ('falsified', 'falsified'))
        self.assertEqual(falsified['counterexample']['origin'], 'formal')  # never simulation evidence

    def test_v60_at_04_05_other_snapshots_profiles_kinds_and_uncounted_provenance(self):
        for header in (dict(snapshotId='S2'), dict(profileId='other'), dict(kind='coverage')):
            with self.assertRaises(ValueError, msg=header):
                normalize_report(dict(report(GOOD), **header), 'S', 'default')
        for bad in (None, [], 'formal'):
            with self.assertRaises(ValueError):
                normalize_report(bad, 'S', 'default')
        mixed = normalize_report(report(GOOD, dict(GOOD, taskRef='T2', profileId='other'), dict(GOOD, taskRef='T3', snapshotId='S9')),
                                 'S', 'default')
        self.assertEqual([r['taskRef'] for r in mixed['results']], ['T'])
        self.assertEqual([x['reason'] for x in mixed['rejected']], ['snapshot_or_profile_mismatch'] * 2)
        out = normalize_report(report(GOOD, dict(GOOD, taskRef='D', provenance='demo'), dict(GOOD, taskRef='N', provenance=None),
                                      dict(GOOD, taskRef='Z', provenance='synthetic'), dict(GOOD, taskRef='B', depth=-1)),
                               'S', 'default')
        self.assertEqual(out['counts'], {'proven': 1})  # demo / synthetic / unstated provenance never count
        self.assertEqual(out['notCounted'], 3)
        self.assertEqual([x['taskRef'] for x in out['rejected']], ['B'])
        self.assertEqual((out['verified'], out['kind']), (False, 'formal'))

    def test_malformed_entries_are_rejected_never_crash_and_loose_types_do_not_pass_as_booleans(self):
        out = normalize_report(report(5, 'x', None, dict(GOOD, taskRef='ok')), 'S', 'default')
        self.assertEqual([r['taskRef'] for r in out['results']], ['ok'])
        self.assertEqual([x['reason'] for x in out['rejected']], ['entry_not_an_object'] * 3)
        for bad in (dict(assumptions=5), dict(assumptions=[1]), dict(counterexample=5), dict(blackboxes=5),
                    dict(assumptions=[dict(id='a', satisfiable='false')]), dict(assumptions=[dict(id='a', satisfiable=0)]),
                    dict(vacuous='false'), dict(vacuous=0), dict(coverReached='true'), dict(depth=True), dict(depth=1.5)):
            out = normalize_report(report(dict(GOOD, taskRef='B', **bad)), 'S', 'default')
            self.assertEqual((out['results'], [x['taskRef'] for x in out['rejected']]), ([], ['B']), bad)
        with self.assertRaises(ValueError):
            normalize_report(dict(report(), results=5), 'S', 'default')

    def test_zero_depth_bound_and_provenance_spelling(self):
        zero = one(dict(GOOD, toolStatus='bounded_pass', depth=0))
        self.assertEqual((zero['normalizedStatus'], zero['acceptance']), ('bounded_no_cex', 'incomplete'))
        self.assertIn('zero_depth_bound', zero['incomplete'])
        for source in ('DEMO', ' demo ', 'Synthetic', 'NOT_RUN', 'unverified', 'tooI', '', '   ', 7):
            self.assertFalse(one(dict(GOOD, provenance=source))['countable'], repr(source))
        # Blackboxes are listed (FORM-D04 asks to show them); they do not by themselves block review.
        self.assertEqual(one(dict(GOOD, blackboxes=['u_mem']))['acceptance'], 'reviewable')

    def test_the_input_is_not_modified(self):
        source = report(deepcopy(GOOD), deepcopy(GOOD))
        snapshot = deepcopy(source)
        normalize_report(source, 'S', 'default')
        self.assertEqual(source, snapshot)


if __name__ == '__main__':
    unittest.main()
