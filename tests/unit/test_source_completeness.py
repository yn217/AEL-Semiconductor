from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from source_completeness import anchor_basis, anchor_units, approval_basis, extraction_status


class _Model:
    records = {}
    resolved = set()
    profile = None


class AnchorlessGapTests(unittest.TestCase):
    def test_gap_without_anchors_is_never_approvable_against_specification(self):
        got = anchor_basis(_Model(), [])
        self.assertEqual((got['approvable'], got['reason'], got['provenance'], got['specEvidence']),
                         (False, 'no_evidence', 'none', []))

    def test_anchor_kind_and_resolution_do_not_turn_other_or_missing_sources_into_rtl(self):
        model = _Model()
        model.profile = 'active'
        model.records = {
            'AS': dict(kind='Artifact', artifactKind='spec', profiles=['active']),
            'AR': dict(kind='Artifact', artifactKind='rtl', profiles=['other']),
            'AT': dict(kind='Artifact', artifactKind='test'),
            'S': dict(kind='Anchor', artifact='AS'), 'R': dict(kind='Anchor', artifact='AR'),
            'T': dict(kind='Anchor', artifact='AT'), 'U': dict(kind='Anchor', artifact='AS'),
        }
        model.resolved = {'S', 'R', 'T'}
        model.anchor_spans = {key: dict(startLine=1, startColumn=1, endLine=1, endColumn=3)
                              for key in ('S', 'R', 'T', 'U')}
        rows = {r['id']: r for r in anchor_units(model, ['S', 'R', 'T', 'U', 'missing'])}
        self.assertEqual((rows['R']['origin'], rows['R']['fetched']), ('rtl', False))
        self.assertEqual((rows['T']['origin'], rows['missing']['origin']), ('other', 'other'))
        basis = anchor_basis(model, ['R', 'T', 'U', 'missing'])
        self.assertFalse(basis['approvable'])
        self.assertEqual(basis['implementationEvidence'], [])
        self.assertEqual(basis['unfetchedImplementationEvidence'], ['R'])
        self.assertEqual(basis['unfetchedEvidence'], ['U'])
        self.assertEqual(basis['unknownEvidence'], ['T', 'missing'])
        self.assertTrue(anchor_basis(model, ['S', 'R'])['approvable'])
        self.assertEqual(anchor_basis(model, ['S'])['sourceSpans']['S'], model.anchor_spans['S'])
        del model.anchor_spans['S']
        self.assertFalse(anchor_basis(model, ['S'])['approvable'])


def unit(uid, origin='spec', fetched=True, status='extracted'):
    return dict(id=uid, origin=origin, fetched=fetched, status=status, sourceRef=uid+'#source' if fetched else None)


class StatusTests(unittest.TestCase):
    def test_exp_at_07_an_unfetched_part_of_the_specification_is_never_a_complete_extraction(self):
        full = [unit('S1'), unit('S2', status='info_only'), dict(unit('S3', status='out_of_scope'), reviewed=True)]
        self.assertEqual(extraction_status(full, ['S1', 'S2', 'S3'])['status'], 'complete')
        self.assertEqual(extraction_status(full)['reason'], 'inventory_unknown')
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
        mixed = extraction_status([unit('S1'), unit('R1', 'rtl', status='unprocessed')], ['S1'])
        self.assertEqual((mixed['status'], mixed['specUnits']), ('complete', 1))   # RTL units do not block or satisfy

    def test_diagnosed_and_unreviewed_exclusions_are_not_complete(self):
        diagnosed = [dict(unit('S1'), diagnostics=['image_unanalyzed'])]
        got = extraction_status(diagnosed)
        self.assertEqual((got['status'], got['open'], got['diagnostics']), ('incomplete', ['S1'], {'S1': ['image_unanalyzed']}))
        self.assertEqual(extraction_status([unit('S1', status='out_of_scope')])['status'], 'incomplete')
        self.assertEqual(extraction_status([dict(unit('S1', status='out_of_scope'), reviewed=True)], ['S1'])['status'], 'complete')
        self.assertEqual(extraction_status([dict(unit('S1', status='out_of_scope'), reviewed=True,
                                                 diagnostics=['ambiguous_pronoun'])])['status'], 'incomplete')
        for bad in (dict(unit('S1'), diagnostics='x'), dict(unit('S1'), diagnostics=['']), dict(unit('S1'), reviewed=1)):
            with self.assertRaises(ValueError, msg=bad):
                extraction_status([bad])

    def test_invalid_units_are_rejected(self):
        for bad in ([unit('A'), unit('A')], [dict(id='A', origin='x', fetched=True, status='extracted')],
                    [dict(id='A', origin='spec', fetched=1, status='extracted')],
                    [dict(id='A', origin='spec', fetched=True, status='done')], ['A'], 'A', [dict(origin='spec')]):
            with self.assertRaises(ValueError, msg=bad):
                extraction_status(bad)


class ApprovalTests(unittest.TestCase):
    UNITS = [unit('S1'), unit('S2', fetched=False, status='unprocessed'), unit('R1', 'rtl')]

    def test_missing_inventory_and_unlinked_spec_never_complete_or_approve(self):
        status = extraction_status([unit('S1')], expected_spec_ids=['S1', 'S2'])
        self.assertFalse(status['complete'])
        self.assertEqual(status['missingInventory'], ['S2'])
        unlinked = dict(unit('S1'), sourceRef=None)
        self.assertFalse(approval_basis(dict(evidenceRefs=['S1']), [unlinked])['approvable'])

    def test_exp_at_09_rtl_derived_expectations_are_not_a_specification_basis(self):
        rtl = approval_basis(dict(evidenceRefs=['R1']), self.UNITS)
        self.assertEqual((rtl['approvable'], rtl['reason'], rtl['provenance'], rtl['implementationEvidence']),
                         (False, 'rtl_only', 'implementation', ['R1']))
        both = approval_basis(dict(evidenceRefs=['S1', 'R1']), self.UNITS)
        self.assertEqual((both['approvable'], both['provenance'], both['specEvidence'], both['implementationEvidence']),
                         (True, 'mixed', ['S1'], ['R1']))
        spec = approval_basis(dict(evidenceRefs=['S1']), self.UNITS)
        self.assertEqual((spec['approvable'], spec['provenance']), (True, 'specification'))

    def test_every_evidence_unit_links_back_to_its_original_source(self):
        units = [dict(unit('S1'), sourceRef='docs/fifo.md#L10-12'), dict(unit('R1', 'rtl'), sourceRef='rtl/fifo.sv#L40'),
                 unit('S2', fetched=False, status='unprocessed')]
        got = approval_basis(dict(evidenceRefs=['S1', 'R1', 'S2']), units)
        self.assertEqual(got['sourceRefs'], {'R1': 'rtl/fifo.sv#L40', 'S1': 'docs/fifo.md#L10-12', 'S2': None})
        self.assertEqual(got['provenance'], 'mixed')
        with self.assertRaises(ValueError):
            approval_basis(dict(evidenceRefs=['S1']), [dict(unit('S1'), sourceRef='')])

    def test_unfetched_unknown_or_missing_evidence_is_not_a_basis(self):
        cases = {'S2': 'specification_unit_not_fetched', 'NOPE': 'unknown_evidence'}
        for ref, reason in cases.items():
            got = approval_basis(dict(evidenceRefs=[ref]), self.UNITS)
            self.assertEqual((got['approvable'], got['reason']), (False, reason), ref)
        none = approval_basis(dict(evidenceRefs=[]), self.UNITS)
        self.assertEqual((none['approvable'], none['reason'], none['provenance']), (False, 'no_evidence', 'none'))
        self.assertFalse(approval_basis(dict(evidenceRefs=['R1', 'S2']), self.UNITS)['approvable'])

    def test_a_fetched_but_unconfirmed_or_diagnosed_unit_is_not_a_firm_basis_and_refs_are_deduplicated(self):
        units = [unit('U', status='unprocessed'), unit('C', status='needs_confirmation'),
                 dict(unit('D'), diagnostics=['unresolved_reference']), unit('X', status='out_of_scope'),
                 unit('I', status='info_only'), unit('S1')]
        for ref in ('U', 'C', 'D', 'X', 'I'):
            got = approval_basis(dict(evidenceRefs=[ref]), units)
            self.assertEqual((got['approvable'], got['reason'], got['unconfirmedEvidence']),
                             (False, 'specification_unit_not_confirmed', [ref]), ref)
        got = approval_basis(dict(evidenceRefs=['S1', 'S1', 'U']), units)
        self.assertEqual((got['approvable'], got['specEvidence']), (True, ['S1']))

    def test_invalid_candidates_are_rejected(self):
        for bad in (None, [], dict(), dict(evidenceRefs='S1'), dict(evidenceRefs=[1])):
            with self.assertRaises(ValueError, msg=bad):
                approval_basis(bad, self.UNITS)


if __name__ == '__main__':
    unittest.main()
