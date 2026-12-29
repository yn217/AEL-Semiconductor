"""Synthetic report fixtures test rejection only; they are not RTL evidence."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests'))
from fifo_decision_comparison import ORACLE, rtl_rows
from run_fifo_decisions import decision_basis, input_digests


class DecisionReportBindingTests(unittest.TestCase):
    def setUp(self):
        self.project = ROOT / 'examples/sync_fifo'
        source = (self.project / 'rtl/sync_fifo.sv').read_text(encoding='utf8')
        rows = [dict(**r, observed=deepcopy(r['expected'])) for r in ORACLE['rows']]
        self.report = dict(passed=True, tool='Verilator synthetic test fixture', svaEnabled=False,
                           inputSha256=input_digests(), decisionBasis=decision_basis(), decisionRows=rows,
                           results=[dict(mode='baseline', passed=True, exitCode=0,
                                         compiledRtlSha256=sha256(source.encode('utf8')).hexdigest(),
                                         dataOrderAssessment=dict(status='conformant'),
                                         observations=['ROW_PASS ' + r['id'] for r in rows])])

    def test_bound_complete_report(self):
        self.assertEqual(len(rtl_rows(self.report, self.project)), 24)

    def test_rejects_stale_runner_failed_baseline_and_changed_measurement(self):
        mutations = (
            lambda r: r['inputSha256'].pop(next(iter(r['inputSha256']))),
            lambda r: r['results'][0].update(exitCode=1),
            lambda r: r['results'][0]['observations'].pop(),
            lambda r: r['decisionRows'][0]['observed'].update(wr_accept=99),
            lambda r: r['results'].append(deepcopy(r['results'][0])),
        )
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                report = deepcopy(self.report)
                mutate(report)
                with self.assertRaises(ValueError):
                    rtl_rows(report, self.project)


if __name__ == '__main__':
    unittest.main()
