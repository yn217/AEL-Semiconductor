"""Acceptance tests for docs/42 (42-AT-01..05, MEM-D01..05) against a provisional fixture.

The fixture is a provisional evaluation spec, not a product run. Expected values come from the
independent oracle below (written from the doc text), never from product output. Behaviour the
product does not have yet fails here on purpose; nothing is skipped or xfailed.
"""
from copy import deepcopy
import importlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fsm_memory_obligations import memory_obligations

CONTRACT = ROOT / 'tests' / 'contracts' / 'hardware-domain-detail-part1.json'
FIXTURE_DIR = ROOT / 'examples' / 'memory_sram'

MEM = dict(depth=8, width=8, sourceAnchors=['A-MEM'], byteMask=False,
           ports=[dict(id='w0', kind='w', domainRef='clkA'), dict(id='r0', kind='r', domainRef='clkA')])


def oracle_read(policy, old, new, previous_output):
    """Read data of a same-address read/write in one cycle (doc 42 9.2, MEM-D01..03)."""
    return {'old': old, 'new': new, 'no_change': previous_output}[policy]


def product(name):
    """Import a product module; absence is a test failure, not a skip."""
    try:
        return importlib.import_module(name)
    except ImportError as exc:
        raise AssertionError('product module %s is not implemented: %s' % (name, exc))


def of_kind(items, kind):
    return [r for r in items if r['kind'] == kind]


class OracleSelfCheck(unittest.TestCase):
    def test_oracle_matches_the_documented_values(self):
        self.assertEqual(oracle_read('old', 0x12, 0x34, 0x56), 0x12)
        self.assertEqual(oracle_read('new', 0x12, 0x34, 0x56), 0x34)
        self.assertEqual(oracle_read('no_change', 0x12, 0x34, 0x56), 0x56)

    def test_contract_lists_all_memory_cases_as_not_run(self):
        cases = {c['id']: c for c in json.loads(CONTRACT.read_text(encoding='utf-8'))['cases'] if c['id'].startswith('MEM-')}
        self.assertEqual(sorted(cases), ['MEM-D01', 'MEM-D02', 'MEM-D03', 'MEM-D04', 'MEM-D05'])
        self.assertTrue(all(c['status'] == 'not_run' for c in cases.values()))


class AT01Boundaries(unittest.TestCase):
    def test_core_cycle_address_and_mask_boundaries_against_word_oracle(self):
        core = product('memory_contract')
        memory = dict(depth=8, width=8, bankCount=1, ports=[
            dict(id='R', kind='r', domainRef='A'),
            dict(id='W', kind='w', domainRef='A', writeMaskGranularity=4)], collisionRules=[
                dict(portPair=['R', 'W'], operationPair=['read', 'write'], addressRelation='same_address',
                     maskRelation='not_applicable', timingRelation='same_cycle', readResult='new',
                     writeResult='written', sourceAnchors=['A-MEM'])])
        for address in (0, 7):
            for mask, expected in ((0, 0x12), (1, 0x14), (2, 0x32), (3, 0x34)):
                with self.subTest(address=address, mask=mask):
                    cycle = core.expected_cycle(memory, {address: 0x12}, [
                        dict(port='W', op='write', address=address, data=0x34, mask=mask),
                        dict(port='R', op='read', address=address)])
                    self.assertEqual(cycle['post'][address], ('value', expected))
                    self.assertEqual(cycle['reads']['R'], ('value', expected))
        with self.assertRaises(ValueError):
            core.expected_cycle(memory, {}, [dict(port='R', op='read', address=8)])
        with self.assertRaises(ValueError):
            core.expected_cycle(memory, {}, [dict(port='W', op='write', address=0, data=0, mask=4)])

    def test_normal_and_boundary_obligations_match_the_oracle(self):
        items = memory_obligations(dict(MEM, outOfRangePolicy='error'))
        self.assertEqual(sorted(r['scope']['address'] for r in of_kind(items, 'mem_boundary')), [0, 7, 8])
        self.assertEqual([r['expected'] for r in of_kind(items, 'mem_boundary') if r['scope']['address'] == 8], ['error'])

    def test_fault_a_wrong_depth_moves_the_boundary_and_is_distinguishable(self):
        wrong = memory_obligations(dict(MEM, depth=7))
        self.assertNotEqual(sorted(r['scope']['address'] for r in of_kind(wrong, 'mem_boundary')), [0, 7])

    def test_expected_read_values_come_from_the_policy_in_the_product(self):
        mod = product('memory_contract')
        self.assertEqual(mod.read_result('old', old=0x12, new=0x34, previous=0x56), oracle_read('old', 0x12, 0x34, 0x56))


class AT02FaultDetection(unittest.TestCase):
    def test_missing_same_address_rule_is_detected_with_its_source(self):
        items = memory_obligations(MEM)
        gap = of_kind(items, 'mem_same_address_undefined')
        self.assertEqual(len(gap), 1)
        self.assertEqual(gap[0]['sourceAnchorRefs'], ['A-MEM'])
        self.assertIsNone(gap[0]['expected'])

    def test_stated_rule_removes_the_gap(self):
        items = memory_obligations(dict(MEM, sameAddressPolicy='old'))
        self.assertFalse(of_kind(items, 'mem_same_address_undefined'))

    def test_injected_wrong_read_data_is_reported_with_evidence(self):
        mod = product('memory_contract')
        verdict = mod.check_read(policy='old', old=0x12, new=0x34, previous=0x56, observed=0x34)
        self.assertEqual(verdict['result'], 'fail')
        self.assertTrue(verdict['evidence'])
        self.assertEqual(mod.check_read(policy='old', old=0x12, new=0x34, previous=0x56, observed=0x12)['result'], 'pass')


class AT03UndefinedNotConfused(unittest.TestCase):
    def test_undefined_is_a_gap_and_stated_is_an_obligation(self):
        undefined = memory_obligations(MEM)
        stated = memory_obligations(dict(MEM, sameAddressPolicy='no_change', outOfRangePolicy='error'))
        self.assertTrue(all(r['expected'] is None for r in undefined if r['group'] == 'gap'))
        self.assertEqual([r['group'] for r in of_kind(undefined, 'mem_same_address_undefined')], ['gap'])
        self.assertEqual([r['group'] for r in of_kind(stated, 'mem_same_address')], ['obligation'])
        self.assertFalse([r for r in stated if r['group'] == 'gap'])

    def test_write_only_memory_has_no_same_address_item_at_all(self):
        items = memory_obligations(dict(MEM, ports=[dict(id='w0', kind='w')]))
        self.assertFalse([r for r in items if r['kind'].startswith('mem_same_address')])

    def test_unknown_policy_value_is_not_treated_as_stated(self):
        items = memory_obligations(dict(MEM, sameAddressPolicy='0'))
        self.assertTrue(of_kind(items, 'mem_same_address_undefined'))


class AT04Navigation(unittest.TestCase):
    def anchors(self):
        return json.loads((FIXTURE_DIR / 'anchors.json').read_text(encoding='utf-8'))

    def resolves(self, anchor):
        lines = (FIXTURE_DIR / anchor['file']).read_text(encoding='utf-8').splitlines()
        return anchor['line'] <= len(lines) and anchor['contains'] in lines[anchor['line'] - 1]

    def test_fixture_with_spec_rtl_and_pattern_anchors_exists(self):
        data = self.anchors()
        self.assertEqual({a['kind'] for a in data['anchors']}, {'spec', 'rtl', 'pattern'})
        self.assertTrue(all(self.resolves(a) for a in data['anchors']))

    def test_fault_shifted_anchor_is_detected(self):
        anchor = dict(self.anchors()['anchors'][0], line=1)
        self.assertFalse(self.resolves(anchor))

    def test_links_are_bidirectional_between_spec_and_rtl_and_pattern(self):
        links = {(l['from'], l['to']) for l in self.anchors()['links']}
        for other in ('A-RTL-READ', 'A-VP-SAME'):
            self.assertIn(('A-MEM-SAME', other), links)
            self.assertIn((other, 'A-MEM-SAME'), links)

    def test_gui_scenario_for_memory_navigation_is_defined(self):
        data = json.loads((ROOT / 'tests' / 'contracts' / 'workbench-scenarios.json').read_text(encoding='utf-8'))
        scenario = next(s for s in data['scenarios'] if s['id'] == 'E2E-MEM-02')
        anchors = {a['id'] for a in self.anchors()['anchors']}
        for step in scenario['steps']:
            ref = step.get('anchor') or step.get('assert', '').partition(':')[2]
            if ref:
                self.assertIn(ref, anchors)
        self.assertIn('42-AT-04', scenario['covers'])

    def missing_anchor_ids(self, source):
        return [a['id'] for a in self.anchors()['anchors'] if a['id'] not in source]

    def test_anchor_check_passes_when_source_names_every_anchor(self):
        source = ' '.join(a['id'] for a in self.anchors()['anchors'])
        self.assertEqual(self.missing_anchor_ids(source), [])

    def test_anchor_check_reports_anchor_absent_from_source(self):
        self.assertEqual(self.missing_anchor_ids(''), [a['id'] for a in self.anchors()['anchors']])

    def test_viewer_navigates_fixture_anchors(self):
        import subprocess
        subprocess.run(['node', 'tests/memory_anchor_navigation.test.mjs'], cwd=ROOT, check=True, capture_output=True, text=True)



class AT05Staleness(unittest.TestCase):
    def test_old_evidence_is_not_current_after_profile_or_snapshot_change(self):
        mod = product('memory_contract')
        run = dict(profile='P1', snapshot='S1', result='pass')
        self.assertEqual(mod.evidence_state(run, profile='P1', snapshot='S1'), 'current')
        self.assertEqual(mod.evidence_state(run, profile='P2', snapshot='S1'), 'stale')
        self.assertEqual(mod.evidence_state(run, profile='P1', snapshot='S2'), 'stale')


class MemD01toD03SameAddress(unittest.TestCase):
    def check(self, policy, expected):
        items = memory_obligations(dict(MEM, sameAddressPolicy=policy))
        self.assertEqual(of_kind(items, 'mem_same_address')[0]['expected'], policy)
        mod = product('memory_contract')
        self.assertEqual(mod.read_result(policy, old=0x12, new=0x34, previous=0x56), expected)

    def test_d01_old_data(self):
        self.check('old', 0x12)

    def test_d02_new_data(self):
        self.check('new', 0x34)

    def test_d03_no_change_keeps_previous_output(self):
        self.check('no_change', 0x56)

    def test_fault_policies_are_not_interchangeable(self):
        self.assertEqual(len({oracle_read(p, 0x12, 0x34, 0x56) for p in ('old', 'new', 'no_change')}), 3)


class MemD04WriteCollision(unittest.TestCase):
    TWO = dict(MEM, ports=[dict(id='w0', kind='w', domainRef='clkA'), dict(id='w1', kind='w', domainRef='clkA')])

    def test_missing_priority_is_diagnosed(self):
        items = memory_obligations(self.TWO)
        gap = of_kind(items, 'mem_write_collision_undefined')
        self.assertEqual([g['scope']['writePorts'] for g in gap], [['w0', 'w1']])
        self.assertFalse(of_kind(items, 'mem_write_collision'))

    def test_stated_priority_is_an_obligation_not_a_gap(self):
        items = memory_obligations(dict(self.TWO, writeCollisionPolicy='w1_wins'))
        self.assertEqual(of_kind(items, 'mem_write_collision')[0]['expected'], 'w1_wins')
        self.assertFalse(of_kind(items, 'mem_write_collision_undefined'))

    def test_single_write_port_has_no_collision_item(self):
        self.assertFalse([r for r in memory_obligations(MEM) if 'collision' in r['kind']])


class MemD05CrossDomain(unittest.TestCase):
    CROSS = dict(MEM, ports=[dict(id='w0', kind='w', domainRef='clkA'), dict(id='r0', kind='r', domainRef='clkB')],
                 sameAddressPolicy='old')

    def test_different_domain_collision_time_is_undefined_even_with_a_policy(self):
        items = memory_obligations(self.CROSS)
        self.assertTrue(of_kind(items, 'mem_cross_domain_collision_undefined'))

    def test_same_domain_does_not_get_the_cross_domain_gap(self):
        same = deepcopy(self.CROSS)
        same['ports'][1]['domainRef'] = 'clkA'
        self.assertFalse(of_kind(memory_obligations(same), 'mem_cross_domain_collision_undefined'))


if __name__ == '__main__':
    unittest.main()
