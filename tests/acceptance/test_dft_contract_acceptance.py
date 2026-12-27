"""#364: docs/49 acceptance (49-AT-01..05, DFT-D01..D05) on isolated fixtures with hand-written oracles.
Each item has a normal case and a fault-injected case. Unimplemented items are marked expectedFailure, never skipped.
The fixture is a provisional spec; it is not a product execution result."""
import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import dft_contract as d
from dft_contract_exploration import explore

SPEC = dict(
    profile='P1', snapshot='S1',
    testModes=[dict(id='SCAN', entryConditions=['test_mode=1'], exitConditions=['test_mode=0'], clockRefs=['clk', 'tck'],
                    resetRules=['rst_n'], scanEnableRule='se=1 shifts', allowedFunctionalOperations=['read'],
                    sourceAnchors=['SPEC#scan'])],
    memoryTests=[dict(id='MB1', modeRef='SCAN', startEvent='bist_start', doneEvent='bist_done', resultRule='fail flag',
                      repairPolicy='repair on fail', sourceAnchors=['SPEC#mbist'])])
# Hand-counted: mode entry/exit 2, scan enable x (2 clocks + 1 reset) 3, mbist start x 1 op 1, done/repair 1, fail/recovery 1.
EXPECTED_FAMILY_COUNTS = {'mode_entry_exit': 2, 'scan_enable_clock_reset': 3, 'mbist_start_functional': 1,
                          'done_repair': 1, 'fail_recovery': 1}


def family_counts(result):
    out = {}
    for c in result['candidates']:
        out[c['family']] = out.get(c['family'], 0) + 1
    return out


def mbist_statuses(spec):
    return [c['status'] for c in explore(spec)['candidates'] if c['family'] == 'mbist_start_functional']


class At(unittest.TestCase):
    def test_at01_normal_and_boundary_vs_oracle(self):
        r = explore(SPEC)
        self.assertEqual(family_counts(r), EXPECTED_FAMILY_COUNTS)
        self.assertEqual(r['counts']['unexplored'], 8)
        spec = deepcopy(SPEC)
        spec['testModes'][0]['allowedFunctionalOperations'] = ['read', 'write']
        self.assertEqual(family_counts(explore(spec))['mbist_start_functional'], 2)
        empty = explore(dict(profile='P1', snapshot='S1'))
        self.assertEqual(empty['candidates'], [])
        self.assertFalse(empty['complete'])

    def test_at02_fault_injection_detected_with_evidence(self):
        ok = [dict(memoryRef='m0', algorithmRef='march'), dict(memoryRef='m1', algorithmRef='march')]
        self.assertEqual(d.check_memory_assignment(['m0', 'm1'], ok)['findings'], [])
        r = d.check_memory_assignment(['m0', 'm1', 'm2'], ok)
        self.assertEqual(r['status'], 'violation')
        self.assertEqual(r['findings'], [dict(code='UNASSIGNED_MEMORY', memoryRef='m2')])
        both = d.check_mode_exclusion([dict(id='F', kind='functional', active=True), dict(id='T', kind='test', active=True)])
        self.assertEqual(both['findings'], [dict(code='MODE_NOT_EXCLUSIVE', functional=['F'], test=['T'])])
        one = d.check_mode_exclusion([dict(id='F', kind='functional', active=True), dict(id='T', kind='test', active=False)])
        self.assertEqual(one['findings'], [])

    def test_at02_view_finding_carries_source_anchor(self):
        anchored = dict(profile='P1', snapshot='S1', modes=[], chains=[], memoryTests=[],
                        memories=[dict(id='m2', anchorRef='SPEC#m2', span=dict(startLine=3, endLine=4))])
        f = d.build_view(anchored, None, 'P1', 'S1')['memories']['findings']
        self.assertEqual(f, [dict(code='MEMORY_UNASSIGNED', id='m2', anchorRef='SPEC#m2', span=dict(startLine=3, endLine=4))])
        bare = dict(anchored, memories=[dict(id='m2')])
        f = d.build_view(bare, None, 'P1', 'S1')['memories']['findings']
        self.assertEqual(f, [dict(code='MEMORY_UNASSIGNED', id='m2')])

    def test_at03_unknown_undefined_not_applicable_kept_apart(self):
        full = dict(start='s', done='d', fail='f', repair='r', recovery_init='i')
        ev = lambda e, p=None: d.check_memory_test_expectations(e, p)['events']
        self.assertEqual(ev(full, 'repair')['recovery_init'], 'ok')
        self.assertEqual(ev(dict(full, recovery_init=None), 'repair')['recovery_init'], 'unknown')
        self.assertEqual(ev(dict(full, repair=None), 'none')['repair'], 'not_applicable')
        self.assertEqual(ev(dict(full, repair=None))['repair'], 'unknown')
        spec = deepcopy(SPEC)
        spec['testModes'][0]['allowedFunctionalOperations'] = []
        self.assertEqual(mbist_statuses(spec), ['unexplored'])
        spec['testModes'][0]['allowedFunctionalOperations'] = None
        self.assertEqual(mbist_statuses(spec), ['unknown'])
        cid = explore(SPEC)['candidates'][0]['id']
        with self.assertRaises(ValueError):
            explore(dict(SPEC, dispositions=[dict(candidateId=cid, status='not_applicable', reason='x')]))

    def test_at04_gui_bidirectional_navigation(self):
        # Covers the source side only: the version-pinned route and the viewer wiring exist and selection yields
        # anchorRef/span. Jumping to RTL/pattern is not implemented (no anchor data in the candidate contract).
        root = Path(__file__).resolve().parents[2]
        api = json.loads((root / 'contracts' / 'api' / 'openapi.json').read_text(encoding='utf-8'))
        params = {p['name'] for p in api['paths']['/api/v1/dft-contract']['get']['parameters']}
        self.assertTrue({'snapshot', 'profile', 'contract'} <= params)
        self.assertIn("features/contracts/dft-contract.mjs", (root / 'viewer' / 'app' / 'app.js').read_text(encoding='utf-8'))

    def test_at04_source_anchor_normal_and_fault(self):
        base = dict(profile='P1', snapshot='S1', modes=[], chains=[], memoryTests=[])
        with_anchor = dict(base, memories=[dict(id='m0', anchorRef='SPEC#m0', span=dict(startLine=3, endLine=4))])
        row = d.build_view(with_anchor, None, 'P1', 'S1')['memories']['rows'][0]
        self.assertEqual((row['anchorRef'], row['span']), ('SPEC#m0', dict(startLine=3, endLine=4)))
        without_anchor = dict(base, memories=[dict(id='m0')])
        self.assertNotIn('anchorRef', d.build_view(without_anchor, None, 'P1', 'S1')['memories']['rows'][0])

    # Not implemented: docs/49 defines RTL extraction and verification plan as separate records, but does not name
    # the RTL/pattern anchor fields, so the view cannot expose a jump target for them without a spec decision.
    @unittest.expectedFailure
    def test_at04_rtl_pattern_navigation_not_implemented(self):
        contract = dict(profile='P1', snapshot='S1', modes=[], chains=[], memories=[dict(id='m0', anchorRef='SPEC#m0')],
                        memoryTests=[dict(id='MB1', memoryRef='m0', algorithmRef='march', startEvent='s', doneEvent='d',
                                          resultRule='r', rtlAnchorRef='RTL#mb1', patternAnchorRef='PAT#mb1')])
        row = d.build_view(contract, None, 'P1', 'S1')['memories']['rows'][0]
        self.assertEqual((row.get('rtlAnchorRef'), row.get('patternAnchorRef')), ('RTL#mb1', 'PAT#mb1'))

    def test_at05_stale_after_profile_or_snapshot_change(self):
        cid = explore(SPEC)['candidates'][0]['id']
        disp = dict(candidateId=cid, status='explored', evidenceRefs=['RUN-1'], profile='P1', snapshot='S1')
        cur = explore(dict(SPEC, dispositions=[disp]))
        self.assertEqual((cur['counts']['explored'], cur['counts']['stale']), (1, 0))
        for change in (dict(snapshot='S2'), dict(profile='P2')):
            r = explore(dict(SPEC, dispositions=[dict(disp, **change)]))
            self.assertEqual((r['counts']['explored'], r['counts']['stale']), (0, 1))
        r = explore(dict(SPEC, snapshot='S2', dispositions=[dict(disp, snapshot='S1')]))
        self.assertEqual((r['counts']['explored'], r['counts']['stale']), (0, 1))


class Dft(unittest.TestCase):
    def test_d01_unassigned_memory(self):
        a = [dict(memoryRef='m0', algorithmRef='march')]
        self.assertEqual(d.check_memory_assignment(['m0'], a)['status'], 'ok')
        r = d.check_memory_assignment(['m0', 'm9'], a)
        self.assertEqual((r['status'], r['findings']), ('violation', [dict(code='UNASSIGNED_MEMORY', memoryRef='m9')]))

    def test_d02_post_test_init_undefined(self):
        full = dict(start='s', done='d', fail='f', repair='r', recovery_init='init-all-regs')
        self.assertEqual(d.check_memory_test_expectations(full, 'repair')['status'], 'ok')
        r = d.check_memory_test_expectations(dict(full, recovery_init=None), 'repair')
        self.assertEqual(r['status'], 'unknown')
        self.assertEqual(r['unknowns'], [dict(code='EXPECTATION_MISSING', event='recovery_init')])

    def test_d03_shift_capture(self):
        self.assertEqual((d.scan_phase(True), d.scan_phase(False, True)), ('shift', 'capture'))
        self.assertEqual(d.check_scan_phases(dict(shift='shift out', capture='capture response'))['status'], 'ok')
        self.assertEqual(d.check_scan_phases(dict(shift='same', capture='same'))['status'], 'violation')

    def test_d04_fail_vs_not_run(self):
        self.assertEqual(d.memory_result(True, True, True), 'fail')
        self.assertEqual(d.memory_result(False, None, None), 'not_run')
        self.assertEqual(d.memory_result(True, True, False), 'pass')

    def test_d05_old_atpg_config(self):
        self.assertEqual(d.check_atpg_config('cfg-v1', 'cfg-v1'), 'ok')
        self.assertEqual(d.check_atpg_config('cfg-v1', 'cfg-v2'), 'stale')
        self.assertEqual(d.check_atpg_config(None, 'cfg-v2'), 'unknown')


if __name__ == '__main__':
    unittest.main()
