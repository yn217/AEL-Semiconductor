import unittest

from sael.core.clock_reset_analysis_view import declared_modes, read_analysis
from test_clock_reset_domain_model import GOOD


class ClockResetAnalysisViewTests(unittest.TestCase):
    def test_mode_is_source_declared_and_scope_pinned(self):
        clock = dict(GOOD['ClockDomain'], modeRefs=['func'])
        reset = GOOD['ResetDomain']
        records = [clock, reset]
        snapshot, profile = clock['snapshotId'], clock['profileId']
        self.assertEqual(declared_modes(snapshot, profile, records), ['func'])
        self.assertEqual(read_analysis(snapshot, profile, records, 'invented')['status'], 'unknown')
        self.assertEqual(read_analysis('other', profile, records, 'func')['status'], 'unknown')
        result = read_analysis(snapshot, profile, records, 'func')
        self.assertEqual((result['status'], result['safety'], result['rtlEvidenceSupplied']),
                         ('candidate', 'not_proven', False))
        self.assertEqual(result['resets'][0]['completion'], 'unknown')

    def test_rejected_mode_declarations_are_not_available(self):
        clock = dict(GOOD['ClockDomain'], modeRefs=['test'], reviewState='rejected')
        self.assertEqual(declared_modes(clock['snapshotId'], clock['profileId'], [clock]), [])


if __name__ == '__main__':
    unittest.main()
