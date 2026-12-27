"""#334 docs/43 acceptance. Isolated tentative three-requester fixture.

Expected observations below are hand-written from the fixture rules:
scan after pointer with wrap, hold presentation until ready, update pointer
at acceptance, retain owner until last, and grant again after release.
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sael.core import arbitration_contract as product
from sael.analysis.arbitration_acceptance_navigation import build_navigation


def row(grant, pointer, owner):
    return dict(grant=grant, pointer=pointer, owner=owner)


CASES = {
    'D01': ([dict(req=7, ready=1)], [row(0, 2, None)]),
    'D02': ([dict(req=2, ready=0), dict(req=2, ready=0), dict(req=2, ready=1), dict(req=0, ready=0, last=1)],
            [row(1, 2, None), row(1, 2, None), row(1, 2, None), row(None, 1, 1)]),
    'D03': ([dict(req=4, ready=0), dict(req=5, ready=0), dict(req=5, ready=1)],
            [row(2, 2, None), row(2, 2, None), row(2, 2, None)]),
    'D04': ([dict(req=1, ready=1), dict(req=6, ready=0, last=0),
             dict(req=6, ready=1, last=1), dict(req=6, ready=1)],
            [row(0, 2, None), row(None, 0, 0), row(None, 0, 0), row(1, 0, None)]),
    'boundary': ([dict(req=4, ready=1)], [row(2, 2, None)]),
    'empty': ([dict(req=0, ready=0)], [row(None, 2, None)]),
}


def check(case, observed=None):
    inputs, expected = CASES[case]
    return product.check_trace(dict(requesters=3, pointer=2), inputs, expected if observed is None else observed)


def fault(case, cycle, field, value):
    observed = [dict(r) for r in CASES[case][1]]
    observed[cycle][field] = value
    return check(case, observed)


class ArbitrationScopedAcceptance(unittest.TestCase):
    def pair(self, case, cycle, field, value, rule):
        self.assertEqual(check(case)['findings'], [])
        findings = fault(case, cycle, field, value)['findings']
        match = [f for f in findings if f['rule'] == rule and f['cycle'] == cycle]
        self.assertTrue(match)
        self.assertTrue(match[0]['basis'])
        self.assertNotEqual(match[0]['expected'], match[0]['observed'])

    def test_ARB_D01(self):
        self.pair('D01', 0, 'grant', 2, 'ARB-D01')

    def test_ARB_D02(self):
        self.pair('D02', 1, 'pointer', 1, 'ARB-D02')

    def test_ARB_D03(self):
        self.pair('D03', 1, 'grant', 0, 'ARB-D03')

    def test_ARB_D04(self):
        self.pair('D04', 2, 'grant', 1, 'ARB-D04')

    def test_ARB_D05(self):
        fair = dict(bound=8, unit='cycle', scope='arb', assumptions=['request persists', 'downstream progresses'])
        self.assertEqual(product.judge_fairness(fair)['status'], 'assumed_holds')
        self.assertEqual(product.judge_fairness(dict(fair, assumptions=[]))['status'], 'unknown')
        self.assertEqual(product.judge_fairness(fair, finite_run_only=True)['status'], 'not_refuted_in_trace')

    def test_43_AT_01(self):
        for case in CASES:
            self.assertEqual(check(case)['findings'], [], case)
        self.pair('boundary', 0, 'grant', 0, 'ARB-D01')

    def test_43_AT_02(self):
        self.pair('D03', 1, 'grant', 0, 'ARB-D03')
        partial = check('D01', [dict(pointer=2, owner=None)])
        self.assertEqual(partial['unjudged'], [dict(cycle=0, key='grant')])

    def test_43_AT_03(self):
        states = [product.classify(v)['status'] for v in
                  (dict(defined=False), dict(defined=True, evaluated=False), dict(applicable=False))]
        self.assertEqual(states, ['undefined', 'unjudged', 'not_applicable'])

    def test_43_AT_04(self):
        base = ROOT / 'examples/axi_write_arbiter/.sael'
        records = [json.loads(p.read_text(encoding='utf8')) for p in base.rglob('*.json')]
        nav = build_navigation({'ARB-D01': 'REQ-AWA-001'}, records, profile='default', snapshot='fixture')
        links = nav['forward']['ARB-D01']
        self.assertIn('ANC-SPEC-001', links)
        self.assertIn('ANC-RTL-001-1', links)
        self.assertIn('ANC-TEST-01-2', links)
        for anchor in links:
            self.assertIn('ARB-D01', nav['reverse'][anchor])
        missing = build_navigation({'ARB-D01': 'REQ-MISSING'}, records, profile='default', snapshot='fixture')
        self.assertEqual(missing['forward']['ARB-D01'], [])

    def test_43_AT_05(self):
        evidence = dict(status='pass', profile='p1', snapshot='s1')
        self.assertEqual(product.current_status(evidence, 'p1', 's1'), 'pass')
        self.assertEqual(product.current_status(evidence, 'p2', 's1'), 'stale')
        self.assertEqual(product.current_status(evidence, 'p1', 's2'), 'stale')


if __name__ == '__main__':
    unittest.main()
