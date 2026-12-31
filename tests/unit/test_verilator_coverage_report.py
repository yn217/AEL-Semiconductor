from pathlib import Path
import unittest

from sael.verification.evidence_adapters import normalize_coverage


class VerilatorCoverageReportTests(unittest.TestCase):
    def test_captured_user_counter_is_not_functional_proof(self):
        root = Path(__file__).resolve().parents[2]
        raw = (root / 'evidence/core/fifo-c143/fifo_sva_coverage.dat').read_text(encoding='utf8')
        native = 'TOP.sync_fifo.u_fifo_sva.c_sael_a_full_reject'
        report = dict(kind='coverage', sourceFormat='verilator-coverage-3', snapshotId='S', profileId='P',
                      runId='R', definitionDigest='D', instanceRef='I', coverageText=raw,
                      bindings={native: 'full_reject', 'missing': 'missing'})
        result = normalize_coverage(report, 'S', 'P')
        self.assertEqual(result['observations'][0]['hitCount'], 6)
        self.assertEqual(result['observations'][1]['status'], 'not_collected')
        self.assertFalse(result['provesProperty'])
        self.assertIsNone(result['functionalCoverage'])
        with self.assertRaises(ValueError):
            normalize_coverage(report, 'other', 'P')
