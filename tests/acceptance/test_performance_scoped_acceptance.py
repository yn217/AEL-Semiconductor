"""#359: independent arithmetic and actual view callback checks for docs/48."""
import subprocess
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests/acceptance'))
from test_performance_contract_acceptance import METRIC, MEAS, check, budget, measured
from sael.core import performance_contract as perf
from sael.analysis import performance_view as view


class PerformanceScopedAcceptance(unittest.TestCase):
    def test_48_AT_01(self):
        expected = Decimal(256) * Decimal(10**9) / 8 / Decimal(10**9)
        self.assertEqual(expected, 32)
        self.assertEqual(Decimal(str(perf.theoretical_bandwidth_gbps(256, 10**9, 1))), expected)
        self.assertEqual(Decimal(str(perf.measured_bandwidth_gbps(256 * 500, 1000))), expected / 2)

    def test_48_AT_02(self):
        row = view.budget_vs_measured([budget()], [measured('8')], 'S1', 'P1')[0]
        self.assertEqual((row['status'], row['measurementId'], row['limit'], row['value']),
                         ('fail', 'X1', '16', '8'))
        self.assertEqual(view.budget_vs_measured([budget()], [measured('16')], 'S1', 'P1')[0]['status'], 'pass')

    def test_48_AT_03(self):
        states = ['unknown', 'undefined', 'notApplicable', 'unjudged']
        messages = [check(dict(MEAS, value={'state': s}), METRIC)['X1']['errors'] for s in states]
        self.assertEqual(len({tuple(m) for m in messages}), len(states))
        self.assertEqual(check(MEAS, METRIC)['X1']['status'], 'valid')

    def test_48_AT_04(self):
        subprocess.run(['node', str(ROOT / 'tests/fixtures/performance_navigation_359.mjs')], check=True, cwd=ROOT)

    def test_48_AT_05(self):
        self.assertEqual(check(METRIC, MEAS)['X1']['status'], 'valid')
        for kw in (dict(profile='P2'), dict(snap='S2')):
            self.assertEqual(check(METRIC, MEAS, **kw)['X1']['status'], 'stale')
        self.assertEqual(view.budget_vs_measured([budget()], [measured('16')], 'S2', 'P1')[0]['status'], 'unknown')

    def test_PERF_D01(self):
        self.assertEqual(perf.theoretical_bandwidth_gbps(256, 10**9, 1), 32)
        self.assertNotEqual(perf.theoretical_bandwidth_gbps(128, 10**9, 1), 32)

    def test_PERF_D02(self):
        self.assertEqual(perf.measured_bandwidth_gbps(128000, 1000), 16)
        self.assertNotEqual(perf.measured_bandwidth_gbps(128000, 1000), 32)

    def test_PERF_D03(self):
        rows = view.budget_vs_measured([budget('max')], [measured('16', 'mean'), measured('16', 'max')], 'S1', 'P1')
        self.assertEqual((rows[0]['status'], rows[0]['reason'], rows[1]['status']),
                         ('unknown', 'aggregation_mismatch', 'pass'))

    def test_PERF_D04(self):
        self.assertEqual(perf.measured_bandwidth_gbps(128000, 1000), 16)
        self.assertEqual(perf.measured_bandwidth_gbps(128000, None)['state'], 'unknown')
        self.assertEqual(perf.measured_bandwidth_gbps(128000, 0)['state'], 'unknown')

    def test_PERF_D05(self):
        clocks = {'A': 10**9, 'B': 5 * 10**8}
        self.assertEqual(Decimal(perf.add_cycles([(3, 'A'), (4, 'A')], clocks)['seconds']), Decimal(7) / 10**9)
        bad = perf.add_cycles([(3, 'A'), (4, 'B')], clocks)
        self.assertEqual((bad['status'], bad['reasons']), ('unknown', ['cross-domain-cycle-sum']))


if __name__ == '__main__':
    unittest.main()
