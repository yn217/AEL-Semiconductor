from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from dft_contract_exploration import explore

SPEC = dict(
    profile='P1', snapshot='S1',
    testModes=[dict(id='SCAN', entryConditions=['test_mode=1'], exitConditions=['test_mode=0'], clockRefs=['clk', 'tck'],
                    resetRules=['rst_n'], scanEnableRule='se=1 shifts', allowedFunctionalOperations=['read'],
                    sourceAnchors=['A1'])],
    memoryTests=[dict(id='MB1', modeRef='SCAN', startEvent='bist_start', doneEvent='bist_done', resultRule='fail flag',
                      repairPolicy='repair on fail', sourceAnchors=['A2'])])


def by_family(r):
    out = {}
    for c in r['candidates']:
        out.setdefault(c['family'], []).append(c)
    return out


class DftExplorationTests(unittest.TestCase):
    def test_schema_markers_leave_combination_inputs_unknown(self):
        spec = deepcopy(SPEC)
        spec['testModes'][0]['clockRefs'] = dict(status='unknown')
        spec['testModes'][0]['allowedFunctionalOperations'] = dict(status='unreviewed')
        spec['memoryTests'][0]['modeRef'] = dict(status='unknown')
        families = by_family(explore(spec))
        self.assertEqual(families['mbist_start_functional'][0]['status'], 'unknown')
        self.assertTrue(any(c['status'] == 'unknown' for c in families['scan_enable_clock_reset']))

    def test_unknown_markers_and_invalid_evidence_are_not_completed(self):
        spec = deepcopy(SPEC)
        spec['memoryTests'][0]['repairPolicy'] = dict(status='unknown')
        self.assertEqual(by_family(explore(spec))['done_repair'][0]['status'], 'unknown')
        cid = explore(SPEC)['candidates'][0]['id']
        with self.assertRaises(ValueError):
            explore(dict(SPEC, dispositions=[dict(candidateId=cid, status='explored', evidenceRefs='RUN-1')]))

    def test_all_five_families_enumerated_as_unexplored_candidates(self):
        r = explore(SPEC)
        fam = by_family(r)
        self.assertEqual(sorted(fam), sorted(['mode_entry_exit', 'scan_enable_clock_reset', 'mbist_start_functional',
                                              'done_repair', 'fail_recovery']))
        self.assertEqual(len(fam['mode_entry_exit']), 2)
        self.assertEqual(len(fam['scan_enable_clock_reset']), 3)   # 2 clocks + 1 reset
        self.assertTrue(all(c['status'] == 'unexplored' and c['reviewState'] == 'candidate' for c in r['candidates']))
        self.assertFalse(r['complete'])
        self.assertEqual(len(r['unmappedCandidateIds']), len(r['candidates']))
        self.assertEqual(explore(deepcopy(SPEC)), r)

    def test_missing_spec_info_is_unknown_not_filled(self):
        spec = deepcopy(SPEC)
        del spec['memoryTests'][0]['repairPolicy']
        spec['testModes'][0]['scanEnableRule'] = None
        spec['testModes'][0]['allowedFunctionalOperations'] = None
        r = explore(spec)
        fam = by_family(r)
        self.assertEqual(fam['done_repair'][0]['status'], 'unknown')
        self.assertEqual(fam['done_repair'][0]['missing'], ['repairPolicy'])
        self.assertTrue(all(c['status'] == 'unknown' for c in fam['scan_enable_clock_reset']))
        self.assertEqual(fam['mbist_start_functional'][0]['missing'], ['allowedFunctionalOperations'])
        self.assertEqual(r['counts']['unknown'], 5)

    def test_empty_list_is_not_unknown_and_missing_mode_is(self):
        spec = deepcopy(SPEC)
        spec['testModes'][0]['allowedFunctionalOperations'] = []
        self.assertEqual(by_family(explore(spec))['mbist_start_functional'][0]['status'], 'unexplored')
        spec['testModes'][0]['allowedFunctionalOperations'] = ['read']
        spec['memoryTests'][0]['modeRef'] = None
        c = by_family(explore(spec))
        self.assertEqual(c['mbist_start_functional'][0]['missing'], ['allowedFunctionalOperations', 'modeRef'])
        self.assertEqual(c['fail_recovery'][0]['missing'], ['exitConditions'])

    def test_dispositions_and_obligation_links(self):
        ids = [c['id'] for c in explore(SPEC)['candidates']]
        spec = dict(deepcopy(SPEC), dispositions=[
            dict(candidateId=ids[0], status='explored', evidenceRefs=['RUN-1'], profile='P1', snapshot='S1'),
            dict(candidateId=ids[1], status='not_applicable', reason='no exit path in this profile', sourceAnchorRefs=['A9'],
                 profile='P1', snapshot='S1')],
            obligationLinks=[dict(candidateId=ids[0], obligationId='OB-1')])
        r = explore(spec, obligations=['OB-1'])
        self.assertEqual(r['counts']['explored'], 1)
        self.assertEqual(r['counts']['not_applicable'], 1)
        self.assertNotIn(ids[0], r['unmappedCandidateIds'])
        self.assertNotIn(ids[1], r['unmappedCandidateIds'])
        self.assertFalse(r['complete'])

    def test_completes_only_when_every_candidate_is_disposed(self):
        ids = [c['id'] for c in explore(SPEC)['candidates']]
        spec = dict(deepcopy(SPEC), dispositions=[dict(candidateId=i, status='explored', evidenceRefs=['R'], profile='P1',
                                                       snapshot='S1') for i in ids])
        self.assertTrue(explore(spec)['complete'])

    def test_stale_disposition_from_other_snapshot_or_profile_not_counted(self):
        cid = explore(SPEC)['candidates'][0]['id']
        for extra in (dict(profile='P1', snapshot='S0'), dict(profile='P0', snapshot='S1')):
            spec = dict(deepcopy(SPEC), dispositions=[dict(candidateId=cid, status='explored', evidenceRefs=['R'], **extra)])
            r = explore(spec)
            self.assertEqual(r['counts']['stale'], 1)
            self.assertEqual(r['counts']['explored'], 0)

    def test_disposition_without_version_is_unknown_not_current(self):
        cid = explore(SPEC)['candidates'][0]['id']
        spec = dict(deepcopy(SPEC), dispositions=[dict(candidateId=cid, status='explored', evidenceRefs=['R'])])
        r = explore(spec)
        self.assertEqual(r['counts']['explored'], 0)
        self.assertEqual(r['counts']['unknown'], 1)
        self.assertFalse(r['complete'])

    def test_profile_null_is_unknown_not_stale(self):
        cid = explore(SPEC)['candidates'][0]['id']
        spec = dict(deepcopy(SPEC), dispositions=[dict(candidateId=cid, status='explored', evidenceRefs=['R'], profile=None,
                                                       snapshot='S1')])
        r = explore(spec)
        self.assertEqual(r['candidates'][0]['status'], 'unknown')
        self.assertEqual(r['counts']['stale'], 0)

    def test_reachability_and_expectation_are_independent_axes(self):
        cid = explore(SPEC)['candidates'][0]['id']
        base = dict(candidateId=cid, status='explored', evidenceRefs=['R'], profile='P1', snapshot='S1')
        axes = explore(dict(SPEC, dispositions=[dict(base, reachability='reachable', expectation='pass after shift')]))
        self.assertEqual(axes['candidates'][0]['axes'],
                         dict(applicability='applicable', reachability='reachable', expectation='defined',
                              obligation='unmapped', evidence='recorded'))
        blank = explore(dict(SPEC, dispositions=[dict(base, expectation='  ')]))['candidates'][0]['axes']
        self.assertEqual((blank['reachability'], blank['expectation']), ('unknown', 'unknown'))

    def test_reachability_exclusion_needs_source_and_valid_value(self):
        cid = explore(SPEC)['candidates'][0]['id']
        base = dict(candidateId=cid, status='explored', evidenceRefs=['R'], profile='P1', snapshot='S1')
        with self.assertRaises(ValueError):
            explore(dict(SPEC, dispositions=[dict(base, reachability='unreachable')]))
        with self.assertRaises(ValueError):
            explore(dict(SPEC, dispositions=[dict(base, reachability='maybe')]))
        ok = explore(dict(SPEC, dispositions=[dict(base, reachability='unreachable', sourceAnchorRefs=['A9'])]))
        self.assertEqual(ok['candidates'][0]['axes']['reachability'], 'unreachable')

    def test_invalid_input_rejected(self):
        cid = explore(SPEC)['candidates'][0]['id']
        good = dict(candidateId=cid, status='explored', evidenceRefs=['R'])
        bad = [
            dict(SPEC, profile=''), dict(SPEC, snapshot=None),
            dict(SPEC, dispositions=[dict(good, candidateId='nope')]),
            dict(SPEC, dispositions=[dict(candidateId=cid, status='not_applicable', reason='x')]),
            dict(SPEC, dispositions=[dict(candidateId=cid, status='not_applicable', sourceAnchorRefs=['A'])]),
            dict(SPEC, dispositions=[dict(candidateId=cid, status='explored')]),
            dict(SPEC, dispositions=[dict(candidateId=cid, status='unknown')]),
            dict(SPEC, dispositions=[good, good]),
            dict(SPEC, testModes=SPEC['testModes'] * 2),
            dict(SPEC, memoryTests=[dict(SPEC['memoryTests'][0], modeRef='NOPE')]),
            dict(SPEC, obligationLinks=[dict(candidateId=cid, obligationId='OB-X')]),
            dict(SPEC, testModes=[dict(SPEC['testModes'][0], clockRefs='clk')]),
        ]
        for spec in bad:
            with self.assertRaises(ValueError, msg=spec):
                explore(spec, obligations=['OB-1'])


OB_DIR = Path(__file__).resolve().parents[2] / 'examples' / 'axi_write_arbiter' / '.sael' / 'obligations'


def real_obligations():
    return [json.loads(p.read_text(encoding='utf8')) for p in sorted(OB_DIR.glob('*.json'))]


class RegistrationTests(unittest.TestCase):
    def test_registers_unexplored_and_stale_only_and_splits_interaction_families(self):
        from decision_table import dft_candidate_rows
        from interaction_cases import dft_interaction_candidates, DFT_INTERACTION_FAMILIES
        base = explore(SPEC)
        ids = [c['id'] for c in base['candidates']]
        spec = dict(deepcopy(SPEC), dispositions=[
            dict(candidateId=ids[0], status='explored', evidenceRefs=['R'], profile='P1', snapshot='S1'),
            dict(candidateId=ids[2], status='not_applicable', reason='n/a', sourceAnchorRefs=['A9'], profile='P1',
                 snapshot='S1'),
            dict(candidateId=ids[3], status='explored', evidenceRefs=['R'], profile='P1', snapshot='S0')])
        r = explore(spec)
        rows, reg = dft_candidate_rows('T1', 'P1', r)
        self.assertEqual(set(reg), set(ids) - {ids[0], ids[2]})
        self.assertTrue(all(x['verified'] is False and x['specificationState'] == 'unknown' for x in rows))
        inter, ireg = dft_interaction_candidates('T1', 'P1', r)
        fam = {c['id']: c['family'] for c in r['candidates']}
        self.assertTrue(ireg and all(fam[k] in DFT_INTERACTION_FAMILIES for k in ireg))
        self.assertTrue(any(fam[k] == 'mode_entry_exit' for k in reg))
        self.assertFalse(any(fam[k] == 'mode_entry_exit' for k in ireg))
        self.assertTrue(all(c['behaviorVerified'] is False and c['timing'] == 'unknown' for c in inter))

    def test_unknown_candidates_are_not_registered(self):
        from decision_table import dft_candidate_rows
        spec = deepcopy(SPEC)
        del spec['memoryTests'][0]['repairPolicy']
        r = explore(spec)
        unknown = {c['id'] for c in r['candidates'] if c['status'] == 'unknown'}
        self.assertTrue(unknown)
        self.assertFalse(unknown & set(dft_candidate_rows('T1', 'P1', r)[1]))

    def test_registration_ids_depend_on_table_and_profile(self):
        from decision_table import dft_candidate_rows
        r = explore(SPEC)
        a = dft_candidate_rows('T1', 'P1', r)[1]
        self.assertNotEqual(a, dft_candidate_rows('T2', 'P1', r)[1])
        self.assertNotEqual(a, dft_candidate_rows('T1', 'P2', r)[1])


class RealObligationMappingTests(unittest.TestCase):
    def setUp(self):
        from decision_table import dft_candidate_rows
        self.r = explore(SPEC)
        self.regs = dft_candidate_rows('T1', 'default', self.r)[1]
        self.obs = real_obligations()
        self.ids = sorted(self.regs)

    def test_maps_to_real_09_obligations_and_leaves_rest_unmapped(self):
        from coverage_report import map_dft_candidates_to_obligations as m
        result = m(self.regs, {self.ids[0]: ['OB-AWA-01']}, self.obs, 'default')
        self.assertEqual(result['counts']['mapped'], 1)
        self.assertEqual(result['counts']['unmapped'], len(self.ids) - 1)
        self.assertEqual((result['counts']['evaluated'], result['counts']['passed']), (0, 0))

    def test_unknown_other_profile_deprecated_and_unregistered_stay_unmapped(self):
        from coverage_report import map_dft_candidates_to_obligations as m
        self.assertEqual(m(self.regs, {self.ids[0]: ['OB-AWA-99']}, self.obs, 'default')['counts']['mapped'], 0)
        self.assertEqual(m(self.regs, {self.ids[0]: ['OB-AWA-01']}, self.obs, 'other')['counts']['mapped'], 0)
        dep = [dict(o, lifecycle='deprecated') for o in self.obs]
        self.assertEqual(m(self.regs, {self.ids[0]: ['OB-AWA-01']}, dep, 'default')['counts']['mapped'], 0)
        with self.assertRaises(ValueError):
            m(self.regs, {'DFTX-NOPE': ['OB-AWA-01']}, self.obs, 'default')


if __name__ == '__main__':
    unittest.main()
