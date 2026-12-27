from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence_adapters import register_reports, normalize_coverage

BINS = [dict(id='b1', kind='normal', atLeast=1), dict(id='b2', kind='normal', atLeast=1)]


def cov(tool='cov-a', profile='default', measurements=None, **extra):
    ms = [dict(definitionDigest='D', instanceRef='I', binRef='b1', status='measured', hitCount=3)] if measurements is None else measurements
    return dict(kind='coverage', snapshotId='S', profileId=profile, tool=tool, definitionDigest='D', instanceRef='I',
                bins=BINS, measurements=ms, provenance='tool', **extra)


FORMAL = dict(kind='formal', snapshotId='S', profileId='default', tool='fv', provenance='tool', results=[
    dict(taskRef='T', propertyRef='P', toolStatus='proven', provenance='tool', vacuous=False, coverReached=True,
         assumptions=[dict(id='A', satisfiable=True)])])


class AdapterTests(unittest.TestCase):
    def test_coverage_and_formal_register_separately_with_own_provenance(self):
        out = register_reports([cov(), FORMAL], 'S', 'default')
        c, f = out['registered']['coverage'][0], out['registered']['formal'][0]
        self.assertEqual((c['provenance'], f['kind'], f['results'][0]['provenance']), ('coverage', 'formal', 'formal'))
        self.assertFalse(out['merged'])
        self.assertFalse(c['provesProperty'])
        self.assertEqual(c['result']['normal']['rateStatus'], 'undetermined')
        self.assertEqual(c['result']['normal']['unmeasuredBins'], ['b2'])
        self.assertEqual(f['results'][0]['normalizedStatus'], 'proven')

    def test_different_tools_and_profiles_stay_apart(self):
        out = register_reports([cov('a'), cov('b'), cov('a', profile='other')], 'S', 'default')
        self.assertEqual([r['tool'] for r in out['registered']['coverage']], ['a', 'b'])
        self.assertEqual(len(out['rejected']), 1)
        self.assertIn('another snapshot or profile', out['rejected'][0]['reason'])

    def test_wrong_kind_and_malformed_reports_are_rejected_not_crashing(self):
        out = register_reports([dict(kind='sim'), 'x', None, dict(cov(), bins='no'), dict(cov(), definitionDigest='')],
                               'S', 'default')
        self.assertEqual(out['registered'], dict(coverage=[], formal=[], uvm=[]))
        self.assertEqual(len(out['rejected']), 5)
        with self.assertRaises(ValueError):
            normalize_coverage(FORMAL, 'S', 'default')

    def test_demo_provenance_is_not_counted(self):
        self.assertFalse(normalize_coverage(dict(cov(), provenance='DEMO'), 'S', 'default')['countable'])
        self.assertFalse(normalize_coverage({k: v for k, v in cov().items() if k != 'provenance'}, 'S', 'default')['countable'])


if __name__ == '__main__':
    unittest.main()
