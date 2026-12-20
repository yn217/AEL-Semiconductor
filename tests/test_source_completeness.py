from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_completeness import approval_basis, extraction_status


def unit(uid, origin='spec', fetched=True, status='extracted'):
    return dict(id=uid, origin=origin, fetched=fetched, status=status)


class StatusTests(unittest.TestCase):
    def test_exp_at_07_an_unfetched_part_of_the_specification_is_never_a_complete_extraction(self):
        full = [unit('S1'), unit('S2', status='info_only'), unit('S3', status='out_of_scope')]
        self.assertEqual(extraction_status(full)['status'], 'complete')
        partial = full + [unit('S4', fetched=False, status='unprocessed')]
        got = extraction_status(partial)
        self.assertEqual((got['status'], got['unfetched'], got['complete']), ('incomplete', ['S4'], False))
        self.assertEqual(got['processed'], ['S1', 'S2', 'S3'])      # what was processed stays visible
        self.assertEqual(extraction_status(full + [unit('S5', status='unprocessed')])['open'], ['S5'])
        self.assertEqual(extraction_status(full + [unit('S6', status='needs_confirmation')])['status'], 'incomplete')
        # An unfetched unit that was (wrongly) marked extracted is still unfetched.
        self.assertEqual(extraction_status(full + [unit('S7', fetched=False)])['unfetched'], ['S7'])

    def test_rtl_units_never_complete_a_specification_and_an_empty_specification_is_incomplete(self):
        only_rtl = [unit('R1', 'rtl'), unit('R2', 'rtl')]
        got = extraction_status(only_rtl)
        self.assertEqual((got['status'], got['reason'], got['rtlUnits']), ('incomplete', 'no_specification_units', ['R1', 'R2']))
        self.assertEqual(extraction_status([])['status'], 'incomplete')
        mixed = extraction_status([unit('S1'), unit('R1', 'rtl', status='unprocessed')])
        self.assertEqual((mixed['status'], mixed['specUnits']), ('complete', 1))   # RTL units do not block or satisfy

    def test_invalid_units_are_rejected(self):
        for bad in ([unit('A'), unit('A')], [dict(id='A', origin='x', fetched=True, status='extracted')],
                    [dict(id='A', origin='spec', fetched=1, status='extracted')],
                    [dict(id='A', origin='spec', fetched=True, status='done')], ['A'], 'A', [dict(origin='spec')]):
            with self.assertRaises(ValueError, msg=bad):
                extraction_status(bad)


class ApprovalTests(unittest.TestCase):
    UNITS = [unit('S1'), unit('S2', fetched=False, status='unprocessed'), unit('R1', 'rtl')]

    def test_exp_at_09_rtl_derived_expectations_are_not_a_specification_basis(self):
        rtl = approval_basis(dict(evidenceRefs=['R1']), self.UNITS)
        self.assertEqual((rtl['approvable'], rtl['reason'], rtl['provenance'], rtl['implementationEvidence']),
                         (False, 'rtl_only', 'implementation', ['R1']))
        both = approval_basis(dict(evidenceRefs=['S1', 'R1']), self.UNITS)
        self.assertEqual((both['approvable'], both['provenance'], both['specEvidence'], both['implementationEvidence']),
                         (True, 'mixed', ['S1'], ['R1']))
        spec = approval_basis(dict(evidenceRefs=['S1']), self.UNITS)
        self.assertEqual((spec['approvable'], spec['provenance']), (True, 'specification'))

    def test_unfetched_unknown_or_missing_evidence_is_not_a_basis(self):
        cases = {'S2': 'specification_unit_not_fetched', 'NOPE': 'unknown_evidence'}
        for ref, reason in cases.items():
            got = approval_basis(dict(evidenceRefs=[ref]), self.UNITS)
            self.assertEqual((got['approvable'], got['reason']), (False, reason), ref)
        none = approval_basis(dict(evidenceRefs=[]), self.UNITS)
        self.assertEqual((none['approvable'], none['reason'], none['provenance']), (False, 'no_evidence', 'none'))
        self.assertFalse(approval_basis(dict(evidenceRefs=['R1', 'S2']), self.UNITS)['approvable'])

    def test_invalid_candidates_are_rejected(self):
        for bad in (None, [], dict(), dict(evidenceRefs='S1'), dict(evidenceRefs=[1])):
            with self.assertRaises(ValueError, msg=bad):
                approval_basis(bad, self.UNITS)


if __name__ == '__main__':
    unittest.main()
