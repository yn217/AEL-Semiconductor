from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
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
            dict(candidateId=ids[0], status='explored', evidenceRefs=['RUN-1']),
            dict(candidateId=ids[1], status='not_applicable', reason='no exit path in this profile', sourceAnchorRefs=['A9'])],
            obligationLinks=[dict(candidateId=ids[0], obligationId='OB-1')])
        r = explore(spec, obligations=['OB-1'])
        self.assertEqual(r['counts']['explored'], 1)
        self.assertEqual(r['counts']['not_applicable'], 1)
        self.assertNotIn(ids[0], r['unmappedCandidateIds'])
        self.assertNotIn(ids[1], r['unmappedCandidateIds'])
        self.assertFalse(r['complete'])

    def test_completes_only_when_every_candidate_is_disposed(self):
        ids = [c['id'] for c in explore(SPEC)['candidates']]
        spec = dict(deepcopy(SPEC), dispositions=[dict(candidateId=i, status='explored', evidenceRefs=['R']) for i in ids])
        self.assertTrue(explore(spec)['complete'])

    def test_stale_disposition_from_other_snapshot_or_profile_not_counted(self):
        cid = explore(SPEC)['candidates'][0]['id']
        for extra in (dict(snapshot='S0'), dict(profile='P0')):
            spec = dict(deepcopy(SPEC), dispositions=[dict(candidateId=cid, status='explored', evidenceRefs=['R'], **extra)])
            r = explore(spec)
            self.assertEqual(r['counts']['stale'], 1)
            self.assertEqual(r['counts']['explored'], 0)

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


if __name__ == '__main__':
    unittest.main()
