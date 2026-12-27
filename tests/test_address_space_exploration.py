from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from types import SimpleNamespace
from address_space_exploration import explore
from interaction_cases import register_address_space_candidates
from coverage_report import map_address_space_candidates

SPACE = dict(
    addressBits=16, accessWidths=[4],
    regions=[dict(id='A', base=0x1000, size=0x100, targetRef='T-A', permissions=dict(read=True, write=False), sourceAnchors=['S-A']),
             dict(id='B', base=0x1100, size=0x100, targetRef='T-B', permissions=dict(read=True), sourceAnchors=['S-B']),
             dict(id='TOP', base=0xFF00, size=0x100, targetRef='T-T', sourceAnchors=['S-T'])])


def find(result, kind, **scope):
    return [c for c in result['candidates'] if c['kind'] == kind and all(c['scope'].get(k) == v for k, v in scope.items())]


class ExploreTests(unittest.TestCase):
    def test_alignment_probes_are_inside_region_and_correctly_classified(self):
        s = dict(addressBits=8, unit='byte', accessWidths=[4], regions=[
            dict(id='A', base=3, size=10, targetRef='T', sourceAnchors=['S'])])
        result = explore(s)
        self.assertEqual(find(result, 'addr_alignment', alignment='aligned')[0]['scope']['address'], 4)
        self.assertEqual(find(result, 'addr_alignment', alignment='misaligned')[0]['scope']['address'], 3)

    def test_boundaries_of_adjacent_regions(self):
        r = explore(SPACE)
        self.assertEqual(find(r, 'addr_boundary', region='A', probe='end')[0]['expected'], 'B')
        self.assertEqual(find(r, 'addr_boundary', region='B', probe='base-1')[0]['expected'], 'A')
        self.assertEqual(find(r, 'addr_boundary', region='A', probe='base')[0]['expected'], 'T-A')
        self.assertEqual(find(r, 'addr_boundary', region='A', probe='end-1')[0]['scope']['address'], 0x10FF)

    def test_miss_without_policy_is_unknown_not_filled_in(self):
        miss = find(explore(SPACE), 'addr_decode_miss', region='A', probe='base-1')[0]
        self.assertEqual((miss['status'], miss['expected']), ('unknown', None))
        spaced = deepcopy(SPACE)
        spaced['decodeMissPolicy'] = 'DECERR'
        self.assertEqual(find(explore(spaced), 'addr_decode_miss', region='A', probe='base-1')[0]['expected'], 'DECERR')

    def test_top_of_space_end_is_not_applicable_not_unexplored(self):
        r = explore(SPACE)
        self.assertEqual(find(r, 'addr_boundary', region='TOP', probe='end'), [])
        self.assertTrue(any(s['scope'].get('region') == 'TOP' and s['scope']['probe'] == 'end'
                            and s['exploration'] == 'notApplicable' for s in r['notApplicable']))
        self.assertTrue(all(c['exploration'] == 'unexplored' for c in r['candidates']))
        self.assertTrue(any(s['kind'] == 'burst_cross' and s['scope']['region'] == 'TOP' for s in r['notApplicable']))

    def test_alignment_permission_and_burst(self):
        r = explore(SPACE)
        self.assertEqual(find(r, 'addr_alignment', region='A', alignment='aligned')[0]['expected'], 'accepted')
        self.assertEqual(find(r, 'addr_alignment', region='A', alignment='misaligned')[0]['status'], 'unknown')
        self.assertEqual(find(r, 'addr_permission', region='A', operation='read')[0]['expected'], 'allowed')
        self.assertEqual(find(r, 'addr_permission', region='A', operation='write')[0]['status'], 'unknown')
        self.assertEqual(find(r, 'addr_permission', region='B', operation='write')[0]['status'], 'unknown')
        burst = find(r, 'addr_burst_cross', region='A')[0]
        self.assertEqual((burst['scope']['address'], burst['scope']['crosses'], burst['status']), (0x10FF, 'into region B', 'unknown'))

    def test_alias_versus_unexplained_overlap(self):
        s = deepcopy(SPACE)
        s['regions'].append(dict(id='C', base=0x1080, size=0x100, targetRef='T-A'))
        r = explore(s)
        self.assertEqual({tuple(c['scope']['regions']) for c in find(r, 'addr_overlap_undefined')}, {('A', 'C'), ('B', 'C')})
        s['regions'][3]['aliasRef'] = 'A'
        r = explore(s)
        self.assertEqual([c['scope']['regions'] for c in find(r, 'addr_alias')], [['A', 'C']])
        self.assertEqual([c['scope']['regions'] for c in find(r, 'addr_overlap_undefined')], [['B', 'C']])

    def test_alias_same_target_needs_priority_and_resolved_translation(self):
        s = deepcopy(SPACE)
        s['regions'][0].update(priority=2)
        s['regions'].append(dict(id='C', base=0x1080, size=0x100, targetRef='T-A', aliasRef='A', priority=1,
                                 translationRef='R1', sourceAnchors=['S-C']))
        s['translations'] = [dict(id='R1', kind='remap', regionRef='B', offset=0x10)]
        self.assertEqual(find(explore(s), 'addr_alias')[0]['expected'], 'same_target')
        s['regions'][3]['translationRef'] = 'missing'
        self.assertIsNone(find(explore(s), 'addr_alias')[0]['expected'])
        s['regions'][3]['translationRef'] = 'R1'
        s['regions'][3]['priority'] = 2
        self.assertIsNone(find(explore(s), 'addr_alias')[0]['expected'])

    def test_remap_and_reset_need_sourced_values(self):
        s = deepcopy(SPACE)
        s['translations'] = [dict(id='R1', kind='remap', regionRef='A', offset=0x4000)]
        r = explore(s)
        self.assertEqual({c['status'] for c in find(r, 'addr_remap')}, {'unknown'})
        s['translations'][0].update(mode='static', sourceAnchors=['S-R'])
        r = explore(s)
        self.assertEqual([c['expected'] for c in find(r, 'addr_remap')], [0x5000, 0x50FF])
        self.assertEqual(find(r, 'addr_reset')[0]['status'], 'unknown')
        s['resetPolicy'] = 'default map'
        self.assertEqual(find(explore(s), 'addr_reset')[0]['expected'], 'default map')

    def test_candidates_are_unapproved_and_deterministic(self):
        r = explore(SPACE)
        self.assertTrue(all(c['reviewState'] == 'candidate' and c['generated'] and c['obligationKind'] == c['kind']
                            for c in r['candidates']))
        self.assertEqual(r, explore(deepcopy(SPACE)))
        self.assertEqual(len({c['id'] for c in r['candidates']}), len(r['candidates']))

    def test_invalid_input_is_rejected(self):
        for mutate in (lambda s: s.update(addressBits=0), lambda s: s['regions'][0].update(size=0),
                       lambda s: s['regions'][0].update(base=0xFF80, size=0x100), lambda s: s['regions'][1].update(id='A'),
                       lambda s: s['regions'][0].update(aliasRef='ZZ'), lambda s: s.update(unit='word'),
                       lambda s: s.update(regions=[]), lambda s: s['regions'][0].update(base=True)):
            s = deepcopy(SPACE)
            mutate(s)
            with self.assertRaises(ValueError):
                explore(s)


class RegistrationTests(unittest.TestCase):
    def explored(self, **extra):
        return explore(dict(deepcopy(SPACE), profileId='p', specVersion='v1', **extra))

    def model(self, *ids):
        return SimpleNamespace(profile='p', by_kind={'VerificationObligation': [dict(id=i, profileId='p') for i in ids]})

    def test_registration_and_09_mapping(self):
        r = self.explored()
        base = find(r, 'addr_boundary', region='A', probe='base')[0]['id']
        wperm = find(r, 'addr_permission', region='A', operation='write')[0]['id']
        top_end = r['notApplicable'][0]['id']
        reg = register_address_space_candidates(r, [dict(id='OB1', candidateRefs=[base])], 'p', 'v1')
        self.assertEqual(reg['rejected'], [])
        states = {c['id']: c for c in reg['registered']}
        self.assertEqual(len(states), len(r['candidates']) + len(r['notApplicable']))
        self.assertEqual(states[base]['explorationState'], 'unexplored')
        self.assertEqual(states[base]['obligationRefs'], ['OB1'])
        self.assertEqual(states[wperm]['explorationState'], 'unknown')
        self.assertEqual(states[top_end]['explorationState'], 'not_applicable')
        self.assertTrue(states[top_end]['reason'])
        self.assertTrue(all(c['reviewState'] == 'candidate' for c in states.values()))
        res = map_address_space_candidates(self.model('OB1', 'OB9'), reg['registered'])
        self.assertEqual(res['mapped'], {base: ['OB1']})
        self.assertIn(wperm, res['unknown'])
        self.assertNotIn(wperm, res['unmapped'])
        self.assertIn(top_end, res['outOfScope'])
        self.assertNotIn(top_end, res['unmapped'])
        self.assertEqual(res['obligationsWithoutCandidate'], ['OB9'])

    def test_profile_and_version_differences_are_rejected(self):
        r = self.explored()
        self.assertEqual(register_address_space_candidates(r, [], 'other', 'v1')['rejected'][0]['reason'], 'profile_mismatch')
        self.assertEqual(register_address_space_candidates(r, [], 'p', 'v2')['rejected'][0]['reason'], 'version_mismatch')
        self.assertEqual(register_address_space_candidates(explore(SPACE), [], 'p')['rejected'][0]['reason'], 'profile_mismatch')
        for bad in (register_address_space_candidates(r, [], 'other'), register_address_space_candidates(r, [], 'p', 'v2')):
            self.assertEqual(bad['registered'], [])

    def test_dangling_and_unknown_refs(self):
        r = self.explored()
        base = find(r, 'addr_boundary', region='A', probe='base')[0]['id']
        reg = register_address_space_candidates(r, [dict(id='OB1', candidateRefs=[base])], 'p')
        res = map_address_space_candidates(self.model(), reg['registered'])
        self.assertEqual(res['danglingRefs'], {base: ['OB1']})
        self.assertIn(base, res['unmapped'])
        with self.assertRaises(ValueError):
            register_address_space_candidates(r, [dict(id='OB1', candidateRefs=['ADDRX-NOPE'])], 'p')

    def test_changed_spec_changes_candidates(self):
        a = {c['id'] for c in self.explored()['candidates']}
        b = {c['id'] for c in self.explored(decodeMissPolicy='DECERR')['candidates']}
        self.assertEqual(a, b)
        moved = deepcopy(SPACE)
        moved['regions'][0]['base'] = 0x2000
        self.assertNotEqual(a, {c['id'] for c in explore(dict(moved, profileId='p'))['candidates']})


if __name__ == '__main__':
    unittest.main()
