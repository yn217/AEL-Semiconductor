"""Acceptance tests for docs/60 (V60-AT-01..05, FORM-D01..D06).

Expectations are written by hand from docs/60 and tests/contracts/*.json, not copied from
formal_report output. Items the product does not implement yet fail on purpose (no skip/xfail).
"""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import formal_report  # noqa: E402
from formal_report import normalize_report  # noqa: E402
import formal_verification_model as fv  # noqa: E402

ORACLES = json.loads((ROOT / 'tests/contracts/verification-evidence-oracles.json').read_text(encoding='utf-8'))
DETAIL = json.loads((ROOT / 'tests/contracts/verification-domain-detail-cases.json').read_text(encoding='utf-8'))

GOOD = dict(taskRef='T', propertyRef='P', toolStatus='proven', provenance='tool', vacuous=False,
            coverReached=True, assumptions=[dict(id='A1', satisfiable=True)])


def one(**kw):
    entry = dict(GOOD, **kw)
    rep = dict(kind='formal', snapshotId='S', profileId='d', results=[entry])
    return normalize_report(rep, 'S', 'd')['results'][0]


def cases(doc):
    if isinstance(doc, dict):
        for value in doc.values():
            if isinstance(value, list) and value and isinstance(value[0], dict) and 'id' in value[0]:
                return value
        return []
    return doc


def oracle(case_id):
    for case in cases(ORACLES):
        if case.get('id') == case_id:
            return case
    raise AssertionError('oracle case missing: ' + case_id)


def gate_of(result, required_scope):
    gate = getattr(formal_report, 'gate', None)
    if gate is None:
        raise AssertionError('formal_report.gate(result, requiredScope) is not implemented')
    return gate(result, required_scope)


class FormD01(unittest.TestCase):
    def test_depth32_no_cex_is_not_unbounded_proof(self):
        bounded = one(toolStatus='bounded_pass', depth=32)
        self.assertEqual((bounded['normalizedStatus'], bounded['proofScope']), ('bounded_no_cex', 'bounded'))
        self.assertFalse(fv.is_unbounded_proof(dict(taskRef='T', toolStatus='x', normalizedStatus='bounded_no_cex',
                                                    proofScope='depth', depth=32, diagnostics=[])))

    def test_proven_without_depth_is_unbounded(self):
        got = one()
        self.assertEqual((got['normalizedStatus'], got['proofScope']), ('proven', 'unbounded'))

    def test_oracle_gate_incomplete_when_unbounded_required(self):
        case = oracle('FORM-D01')
        self.assertEqual(case['expected']['gate'], 'incomplete')
        result = one(toolStatus='bounded_pass', depth=case['input']['depth'])
        self.assertEqual(gate_of(result, case['input']['requiredScope']), 'incomplete')
        self.assertNotEqual(gate_of(one(), 'unbounded'), 'incomplete')


class FormD02(unittest.TestCase):
    def test_contradictory_assumption_blocks(self):
        bad = one(assumptions=[dict(id='A1', satisfiable=True), dict(id='A2', satisfiable=False)])
        self.assertEqual(bad['acceptance'], 'blocked')
        self.assertEqual(bad['blocking'], ['contradictory_assumption:A2'])

    def test_satisfiable_assumptions_are_not_blocked(self):
        self.assertEqual(one()['acceptance'], 'reviewable')

    def test_vacuous_blocks_unchecked_is_incomplete(self):
        self.assertEqual(one(vacuous=True)['acceptance'], 'blocked')
        self.assertEqual(one(vacuous=None)['acceptance'], 'incomplete')


class FormD03(unittest.TestCase):
    def test_cover_unreached_shown_independently_of_proof(self):
        got = one(coverReached=False)
        self.assertEqual(got['normalizedStatus'], 'proven')
        self.assertIs(got['coverReached'], False)
        self.assertNotEqual(got['acceptance'], 'reviewable')
        self.assertIn('antecedent_not_reached', [i['kind'] for i in got['outOfScope']])

    def test_cover_reached_has_no_flag(self):
        got = one(coverReached=True)
        self.assertIs(got['coverReached'], True)
        self.assertEqual(got['acceptance'], 'reviewable')
        self.assertEqual(got['outOfScope'], [])


class FormD04(unittest.TestCase):
    def test_blackbox_listed_in_scope_limits(self):
        got = one(blackboxes=['u_mem'])
        self.assertEqual(got['blackboxes'], ['u_mem'])
        self.assertEqual(got['outOfScope'], [dict(kind='blackbox', ref='u_mem')])

    def test_no_blackbox_no_limit(self):
        self.assertEqual(one()['blackboxes'], [])
        self.assertEqual(one()['outOfScope'], [])


class FormD05(unittest.TestCase):
    def test_timeout_is_undecided(self):
        got = one(toolStatus='timeout')
        self.assertEqual(got['normalizedStatus'], 'timeout')
        self.assertEqual(got['proofScope'], 'none')
        self.assertEqual(got['acceptance'], 'incomplete')
        self.assertIn('undecided', got['incomplete'])

    def test_decided_result_is_not_undecided(self):
        self.assertNotIn('undecided', one()['incomplete'])


class FormD06(unittest.TestCase):
    def test_counterexample_origin_is_formal(self):
        got = one(toolStatus='fail', counterexample=dict(steps=[dict(step=0, domain='clk', signals=[dict(symbol='a', value=0)])]))
        self.assertEqual(got['counterexample']['origin'], 'formal')
        self.assertEqual(got['provenance'], 'formal')

    def test_sim_label_cannot_be_forged_by_input(self):
        got = one(toolStatus='fail', counterexample=dict(origin='simulation', steps=[]))
        self.assertEqual(got['counterexample']['origin'], 'formal')


class V60AT01(unittest.TestCase):
    def test_contract_cases_are_declared_for_every_form_item(self):
        ids = {c['id'] for c in cases(DETAIL)}
        for n in range(1, 7):
            self.assertIn('FORM-D0%d' % n, ids)

    def test_every_oracle_expected_is_checked(self):
        oracle_ids = {c['id'] for c in cases(ORACLES) if c.get('id', '').startswith('FORM-')}
        self.assertEqual(oracle_ids, {'FORM-D01'})  # D02-D06 have no oracle expected yet; adding one needs a spec decision
        case = oracle('FORM-D01')
        result = one(toolStatus='bounded_pass', depth=case['input']['depth'])
        self.assertEqual(result['normalizedStatus'], case['input']['normalizedStatus'])
        self.assertEqual(gate_of(result, case['input']['requiredScope']), case['expected']['gate'])

    def test_statuses_match_independent_table(self):
        table = {'proved': 'proven', 'cex': 'falsified', 'timeout': 'timeout', 'cancelled': 'canceled', 'weird': 'unknown'}
        for raw, expected in table.items():
            self.assertEqual(one(toolStatus=raw)['normalizedStatus'], expected, raw)


class V60AT02(unittest.TestCase):
    def test_missing_mismatch_unknown_are_distinct(self):
        missing = one(assumptions=[])
        unknown = one(toolStatus='weird')
        self.assertIn('assumptions_not_listed', missing['incomplete'])
        self.assertNotIn('undecided', missing['incomplete'])
        self.assertEqual(unknown['normalizedStatus'], 'unknown')
        self.assertIn('undecided', unknown['incomplete'])
        rep = dict(kind='formal', snapshotId='S', profileId='d', results=[dict(GOOD, snapshotId='X')])
        mismatch = normalize_report(rep, 'S', 'd')
        self.assertEqual(mismatch['results'], [])
        self.assertEqual(mismatch['rejected'][0]['reason'], 'snapshot_or_profile_mismatch')

    def test_task_ref_mismatch_is_unknown_not_decided(self):
        task = dict(propertyRef='P1', instanceRef='i', snapshotId='S', profileId='d', engine='e', modelDigest='m',
                    assumptionRefs=[], cutpointRefs=[], blackboxRefs=[], initialStateRef='r', timeLimit=1)
        res = dict(taskRef='T2', toolStatus='PASS', normalizedStatus='proven', proofScope='u', diagnostics=[])
        self.assertEqual(fv.effective_status(task, 'T1', res), 'unknown')
        self.assertEqual(fv.effective_status(task, 'T2', res), 'proven')


class V60AT03(unittest.TestCase):
    def _load(self, entries):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'report.json'
            path.write_text(json.dumps(dict(kind='formal', snapshotId='S', profileId='d', results=entries)), encoding='utf-8')
            rep = json.loads(path.read_text(encoding='utf-8'))
        return normalize_report(rep, 'S', 'd')['results']

    def test_bidirectional_navigation_between_source_code_and_evidence(self):
        out = formal_report.navigation_links(self._load([dict(GOOD, anchorRef='spec#3.2', codeRef='rtl/a.sv:10')]))
        pairs = {(l['from']['kind'], l['from']['ref'], l['to']['kind'], l['to']['ref']) for l in out['links']}
        expected = {('spec', 'spec#3.2', 'evidence', 'T'), ('evidence', 'T', 'spec', 'spec#3.2'),
                    ('code', 'rtl/a.sv:10', 'evidence', 'T'), ('evidence', 'T', 'code', 'rtl/a.sv:10'),
                    ('spec', 'spec#3.2', 'code', 'rtl/a.sv:10'), ('code', 'rtl/a.sv:10', 'spec', 'spec#3.2')}
        self.assertEqual(pairs, expected)
        self.assertEqual(out['unresolved'], [])

    def test_missing_end_is_unresolved_not_guessed(self):
        out = formal_report.navigation_links(self._load([dict(GOOD, anchorRef='spec#3.2')]))
        self.assertEqual(out['unresolved'], [dict(taskRef='T', missing=['code'])])
        self.assertEqual({(l['from']['kind'], l['to']['kind']) for l in out['links']},
                         {('spec', 'evidence'), ('evidence', 'spec')})
        none = formal_report.navigation_links(self._load([GOOD]))
        self.assertEqual(none['links'], [])
        self.assertEqual(none['unresolved'], [dict(taskRef='T', missing=['spec', 'code'])])


class V60AT04(unittest.TestCase):
    def test_other_snapshot_profile_kind_refused(self):
        rep = dict(kind='formal', snapshotId='S', profileId='d', results=[GOOD])
        self.assertEqual(len(normalize_report(rep, 'S', 'd')['results']), 1)
        for change in (dict(snapshotId='S2'), dict(profileId='p2'), dict(kind='coverage')):
            with self.assertRaises(ValueError):
                normalize_report(dict(rep, **change), 'S', 'd')

    def test_mixed_entries_are_not_merged(self):
        rep = dict(kind='formal', snapshotId='S', profileId='d',
                   results=[GOOD, dict(GOOD, taskRef='O', profileId='p2')])
        out = normalize_report(rep, 'S', 'd')
        self.assertEqual([r['taskRef'] for r in out['results']], ['T'])
        self.assertEqual(out['counts'], {'proven': 1})


class V60AT05(unittest.TestCase):
    def test_demo_and_not_run_are_not_counted(self):
        for src in ('demo', 'DEMO', 'synthetic', 'not_run', None, ''):
            self.assertFalse(one(provenance=src)['countable'], src)
        self.assertTrue(one(provenance='tool')['countable'])

    def test_counts_exclude_uncounted_and_report_is_unverified(self):
        rep = dict(kind='formal', snapshotId='S', profileId='d',
                   results=[GOOD, dict(GOOD, taskRef='D', provenance='demo')])
        out = normalize_report(rep, 'S', 'd')
        self.assertEqual((out['counts'], out['notCounted'], out['verified']), ({'proven': 1}, 1, False))


if __name__ == '__main__':
    unittest.main()
