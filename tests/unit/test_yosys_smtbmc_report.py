"""Synthetic log fixtures exercise import only; no Yosys execution is claimed."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from evidence_adapters import register_reports
from sael.verification.yosys_smtbmc_report import FORMAT

ROOT = Path(__file__).resolve().parents[2]


class SmtbmcImportTest(unittest.TestCase):
    def report(self, **changes):
        base = dict(kind='formal', sourceFormat=FORMAT, snapshotId='S', profileId='P', runId='R',
                    mode='bmc', depth=3, taskRef='T', propertyRef='A', provenance='synthetic',
                    log=(ROOT / 'tests/fixtures/yosys_smtbmc_bmc.log').read_text(encoding='utf8'))
        return dict(base, **changes)

    def test_bounded_claim_is_never_unbounded_or_verified(self):
        result = register_reports([self.report()], 'S', 'P')['registered']['formal'][0]
        self.assertFalse(result['verified'])
        self.assertFalse(result['record']['countable'])
        claim = result['results'][0]
        self.assertEqual((claim['normalizedStatus'], claim['proofScope'], claim['acceptance']),
                         ('bounded_no_cex', 'bounded', 'incomplete'))
        self.assertEqual(result['nativeLog']['assertionCheckRanges'], [[0, 2]])

    def test_incomplete_wrong_mode_and_failure(self):
        def normalize(report):
            return register_reports([report], 'S', 'P')
        short = self.report(depth=4)
        self.assertEqual(normalize(short)['registered']['formal'][0]['results'][0]['normalizedStatus'], 'unknown')
        self.assertTrue(normalize(self.report(mode='induction'))['rejected'])
        self.assertTrue(normalize(self.report(profileId='OTHER'))['rejected'])
        self.assertTrue(normalize(self.report(log='##   0:00:00  Trying induction in step 1..\n'))['rejected'])
        failure = ('##   0:00:00  Checking assertions in step 0..\n'
                   '##   0:00:00  Assert failed in top: a\n##   0:00:00  Status: FAILED\n')
        claim = normalize(self.report(log=failure))['registered']['formal'][0]['results'][0]
        self.assertEqual(claim['normalizedStatus'], 'falsified')
        self.assertFalse(normalize(self.report(log=failure.replace('Assert failed in top: a', 'Solver error')))
                         ['registered']['formal'][0]['nativeLog']['assertionFailureReported'])

    def test_duplicate_and_invalid_depth_are_not_promoted(self):
        report = self.report()
        result = register_reports([report, report, self.report(depth=0)], 'S', 'P')
        self.assertEqual(len(result['duplicates']), 1)
        self.assertEqual(result['rejected'][0]['reason'], 'conflicting_content_for_run')
        self.assertTrue(register_reports([self.report(depth=0)], 'S', 'P')['rejected'])


if __name__ == '__main__':
    unittest.main()
