from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from address_space_exploration import explore

SPACE = dict(
    addressBits=16, accessWidths=[4],
    regions=[dict(id='A', base=0x1000, size=0x100, targetRef='T-A', permissions=dict(read=True, write=False), sourceAnchors=['S-A']),
             dict(id='B', base=0x1100, size=0x100, targetRef='T-B', permissions=dict(read=True), sourceAnchors=['S-B']),
             dict(id='TOP', base=0xFF00, size=0x100, targetRef='T-T', sourceAnchors=['S-T'])])


def find(result, kind, **scope):
    return [c for c in result['candidates'] if c['kind'] == kind and all(c['scope'].get(k) == v for k, v in scope.items())]


class ExploreTests(unittest.TestCase):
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


if __name__ == '__main__':
    unittest.main()
