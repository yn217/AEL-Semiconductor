"""#354: exercise the product analysis path with an isolated power sequence."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sael.core import power_contract as power
from sael.analysis.power_order import split_retention, check_sequence


def fixture():
    # Tentative specification: isolate before off, restore before accepting.
    return dict(snapshot='S1', profile='P1',
                events=[dict(id='I', role='isolation'), dict(id='O', role='power_off'),
                        dict(id='R', role='restore'), dict(id='A', role='accept_resume')],
                order=[dict(before='I', after='O', anchorRef='ANC-ISO'),
                       dict(before='R', after='A', anchorRef='ANC-RESTORE')],
                inFlight=[dict(id='TX', expect=None)],
                evidence={'upf': [dict(id='UPF-1', snapshot='S1', profile='P1')], 'measured': []})


def edges(result):
    return {(c['beforeRole'], c['afterRole']) for c in result['constraints']}


def compare_order(result, ids):
    # Feed the product's extracted constraints into the sequence checker.
    rules = dict(before=[(c['before'], c['after']) for c in result['constraints']])
    return check_sequence([dict(id=i) for i in ids], rules)['findings']


class PowerScopedAcceptance(unittest.TestCase):
    def test_47_AT_01(self):
        result = power.analyze(fixture())
        self.assertEqual(edges(result), {('isolation', 'power_off'), ('restore', 'accept_resume')})
        self.assertEqual(result['cycles'], [])

    def test_47_AT_02(self):
        spec = fixture()
        spec['order'].append(dict(before='O', after='I', anchorRef='ANC-CONFLICT'))
        result = power.analyze(spec)
        self.assertEqual(result['status'], 'conflict')
        self.assertTrue(result['cycles'])
        self.assertIn('ANC-CONFLICT', [e.get('anchorRef') for e in result['constraints']])
        findings = compare_order(power.analyze(fixture()), ['O', 'I', 'R', 'A'])
        self.assertEqual(findings[0]['code'], 'ORDER_VIOLATION')
        self.assertEqual(findings[0]['basis'], dict(before='I', after='O'))

    def test_47_AT_03(self):
        spec = fixture()
        self.assertEqual(power.analyze(spec)['inFlight'][0]['expect'], 'unknown')
        self.assertEqual(power.unknown_facts(dict(a={'status': 'unknown'}, b={'status': 'not_applicable'})),
                         [('a', 'unknown'), ('b', 'not_applicable')])

    def test_47_AT_04(self):
        subprocess.run(['node', str(ROOT / 'tests/fixtures/power_navigation_354.mjs')], check=True, cwd=ROOT)

    def test_47_AT_05(self):
        for snapshot, profile in (('S2', 'P1'), ('S1', 'P2')):
            spec = fixture()
            spec.update(snapshot=snapshot, profile=profile)
            evidence = power.analyze(spec)['evidence']
            self.assertEqual(evidence['upf'][0]['status'], 'stale')
            self.assertEqual(evidence['measured'], [])

    def test_PWR_D01(self):
        spec = fixture()
        self.assertIn(('isolation', 'power_off'), edges(power.analyze(spec)))
        self.assertEqual(compare_order(power.analyze(spec), ['I', 'O', 'R', 'A']), [])
        self.assertEqual(compare_order(power.analyze(spec), ['O'])[0]['code'], 'MISSING_BEFORE')
        spec['order'] = spec['order'][1:]
        result = power.analyze(spec)
        self.assertNotIn(('isolation', 'power_off'), edges(result))
        self.assertIn('isolation', result['unorderedRoles'])

    def test_PWR_D02(self):
        spec = fixture()
        self.assertIn(('restore', 'accept_resume'), edges(power.analyze(spec)))
        self.assertEqual(compare_order(power.analyze(spec), ['I', 'O', 'R', 'A']), [])
        self.assertIn(dict(code='ORDER_VIOLATION', basis=dict(before='R', after='A')),
                      compare_order(power.analyze(spec), ['I', 'O', 'A', 'R']))
        spec['order'].append(dict(before='A', after='R', anchorRef='ANC-FAULT'))
        self.assertEqual(power.analyze(spec)['status'], 'conflict')

    def test_PWR_D03(self):
        records = [dict(kind='Retention', targetRef='CTX')]
        good = split_retention(records, retained=['CTX'], non_retained=['TMP'])
        self.assertEqual((good['retained'], good['non_retained'], good['findings']), (['CTX'], ['TMP'], []))
        bad = split_retention(records, retained=['CTX'], non_retained=['CTX'])
        self.assertIn('RETENTION_CONFLICT', [f['code'] for f in bad['findings']])

    def test_PWR_D04(self):
        spec = fixture()
        self.assertEqual(power.analyze(spec)['inFlight'][0]['expect'], 'unknown')
        spec['inFlight'][0]['expect'] = 'drain'
        self.assertEqual(power.analyze(spec)['inFlight'][0]['expect'], 'drain')

    def test_PWR_D05(self):
        spec = fixture()
        self.assertEqual(power.analyze(spec)['evidence']['upf'][0]['status'], 'current')
        spec['snapshot'] = 'S2'
        self.assertEqual(power.analyze(spec)['evidence']['upf'][0]['status'], 'stale')


if __name__ == '__main__':
    unittest.main()
