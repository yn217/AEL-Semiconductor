from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from combination_catalog import CombinationCatalog
from gap_record import gap_action_issues, gap_record_issues, gap_state, operation_ref, status, invalid_action_chains
from gap_review import apply_action, candidate_id, next_state, GapConflict
from model_loader import digest

COMMON = dict(schemaVersion=1, title="t", revision=1, lifecycle="draft", owner="o", profileId="default",
              baseSnapshotId="S", sourceAnchorRefs=["ANC-1"])
GAP = dict(COMMON, id="GAP-1", kind="GapRecord", gapKind="missing_expected",
           targets=[dict(kind="interaction_expectation", caseRef="IC-1", expectationId="E1")],
           requirementRefs=[], searchScope=dict(artifactRefs=[], inspectedUnitRefs=["U1"], missingUnitRefs=[],
                                                queryText="q"), reason="r", assumptions=[])
DIGEST = digest(GAP)
ACTION = dict(COMMON, id="GACT-1", kind="GapAction", gapRef="GAP-1", gapRevision=1, gapDigest=DIGEST,
              previousActionId=None, action="confirm", reason="r", relatedRefs=[], recheckSnapshotId=None,
              evaluationDigest=None)


def model():
    return SimpleNamespace(profile="default", snapshot_id="S", resolved={"ANC-1"},
                           records={"ANC-1": {"kind": "Anchor", "artifact": "ART-1"},
                                    "ART-1": {"kind": "Artifact", "artifactKind": "spec"}})


class GapRecordTest(unittest.TestCase):
    def test_interaction_gap_rejects_other_profile_even_when_expectation_exists(self):
        from gap_record import check_canonical
        reports = []
        m = model()
        m.profiles = {'default', 'other'}
        case = dict(kind='InteractionCase', profileId='other', expectations=[dict(id='E1')])
        m.ref = lambda rid, ref, kind: case if kind == 'InteractionCase' else None
        m.report = lambda *args: reports.append(args)
        check_canonical(m, GAP)
        self.assertEqual(reports, [('REF-001', 'GAP-1', 'Interaction case profile differs from gap')])
        reports.clear()
        case['profileId'] = 'default'
        check_canonical(m, GAP)
        self.assertEqual(reports, [])

    def test_candidate_id_preserves_existing_journal_identity(self):
        self.assertEqual(candidate_id("IC-1", "missing", ["E2", "E1"], ["A2", "A1"]),
                         "GAP-CDE82231A65F049D")
        self.assertNotEqual(candidate_id("IC-1", "conflict", ["E1", "E2"], ["A1", "A2"]),
                            "GAP-CDE82231A65F049D")

    def test_duplicate_generated_identity_is_not_silently_selected(self):
        import interaction_preview
        expectation = dict(id="E1", stepRef="S1", phase="after", observable="x", sourceAnchorRefs=["A1"])
        case = dict(expectations=[expectation], steps=[])
        finding = dict(code="unresolved_basis", expectationIds=["E1"])
        with (patch.object(interaction_preview, "load_interaction", return_value=(None, {"IC-1": case}, None, "D")),
              patch.object(interaction_preview, "interaction_diagnostics", return_value=[finding, finding]),
              patch.object(interaction_preview, "sequence_diagnostics", return_value=[])):
            with self.assertRaisesRegex(GapConflict, "Ambiguous gap identity"):
                interaction_preview.gap_candidates(SimpleNamespace(records={}, resolved=set(), anchor_spans={},
                                                                  snapshot_id="S", profile="P"))

    def test_canonical_action_history_rejects_branches_cycles_and_invalid_transitions(self):
        first = dict(ACTION, id="GA-1")
        second = dict(ACTION, id="GA-2", previousActionId="GA-1", action="draft_ready")
        self.assertEqual(invalid_action_chains([second, first]), set())
        self.assertEqual(invalid_action_chains([first, second, dict(second, id="GA-3")]), {"GA-2", "GA-3"})
        self.assertEqual(invalid_action_chains([dict(first, previousActionId="GA-2"), second]), {"GA-1", "GA-2"})
        self.assertEqual(invalid_action_chains([dict(first, action="resolve")]), {"GA-1"})
        self.assertEqual(invalid_action_chains([first, dict(second, gapRevision=2)]), {"GA-2"})
        self.assertEqual(next_state(("rejected", "open"), "reopen"), ("candidate", "open"))

    def test_resolution_requires_matching_current_recheck_evidence(self):
        confirm = dict(ACTION, id='GA-1')
        recheck = dict(ACTION, id='GA-2', previousActionId='GA-1', action='recheck',
                       recheckSnapshotId='S', evaluationDigest='a'*64)
        resolve = dict(recheck, id='GA-3', previousActionId='GA-2', action='resolve')
        self.assertEqual(invalid_action_chains([resolve, recheck, confirm]), set())
        self.assertEqual(invalid_action_chains([confirm, recheck, dict(resolve, evaluationDigest='b'*64)]), {'GA-3'})
        self.assertEqual(invalid_action_chains([confirm, dict(recheck, recheckSnapshotId='old'), resolve]),
                         {'GA-2', 'GA-3'})
        self.assertIn('recheck_evidence_required', gap_action_issues(model(),
            dict(ACTION, action='resolve'), GAP, DIGEST))

    def test_valid_record_and_status(self):
        self.assertEqual(gap_record_issues(model(), GAP), [])
        states = {lc: status(dict(GAP, lifecycle=lc)) for lc in ("draft", "reviewed", "approved", "deprecated")}
        self.assertEqual(states, dict(draft="draft", reviewed="reviewed", approved="approved", deprecated="expired"))

    def test_invalid_records(self):
        m = model()
        self.assertEqual(gap_record_issues(m, dict(GAP, extra=1)), ["invalid_schema"])
        self.assertEqual(gap_record_issues(m, dict(GAP, id="gap-lower")), ["invalid_schema"])
        self.assertEqual(gap_record_issues(m, dict(GAP, baseSnapshotId="X")), ["snapshot_or_profile"])
        self.assertEqual(gap_record_issues(m, dict(GAP, sourceAnchorRefs=["ANC-9"])), ["unresolved_anchor"])
        self.assertEqual(gap_record_issues(m, GAP, other_ids={"GAP-1"}), ["duplicate_id"])
        self.assertEqual(gap_record_issues(m, dict(GAP, targets=[])), ["invalid_schema"])

    def test_three_gap_states_are_distinct_kinds(self):
        m = model()
        for kind in ("spec_missing", "evidence_unconfirmed", "conflict"):
            self.assertEqual(gap_record_issues(m, dict(GAP, gapKind=kind)), [], kind)
        self.assertEqual(gap_record_issues(m, dict(GAP, gapKind="unconfirmed")), ["invalid_schema"])

    def test_spec_missing_requires_a_complete_search_scope(self):
        m = model()
        incomplete = dict(GAP, gapKind="spec_missing",
                          searchScope=dict(GAP["searchScope"], missingUnitRefs=["U2"]))
        self.assertEqual(gap_record_issues(m, incomplete), ["spec_missing_scope_incomplete"])
        self.assertIsNone(gap_state(m, incomplete, digest(incomplete)))
        self.assertEqual(gap_record_issues(m, dict(incomplete, gapKind="evidence_unconfirmed")), [])
        unsearched = dict(GAP, gapKind="spec_missing",
                          searchScope=dict(GAP["searchScope"], inspectedUnitRefs=[]))
        self.assertEqual(gap_record_issues(m, unsearched), ["spec_missing_scope_incomplete"])
        self.assertEqual(gap_record_issues(m, dict(unsearched, gapKind="evidence_unconfirmed")), [])

    def test_search_scope_cannot_mark_the_same_unit_inspected_and_missing(self):
        m = model()
        contradictory = dict(GAP, gapKind='evidence_unconfirmed',
                             searchScope=dict(GAP['searchScope'], missingUnitRefs=['U1']))
        self.assertEqual(gap_record_issues(m, contradictory), ['search_scope_overlap'])
        self.assertIsNone(gap_state(m, contradictory, digest(contradictory)))
        m.profiles = {'default'}
        m.ref = lambda *_: None
        messages = []
        m.report = lambda *args: messages.append(args)
        from gap_record import check_canonical
        check_canonical(m, contradictory)
        self.assertIn(('REF-001', 'GAP-1', 'A search unit cannot be both inspected and missing'), messages)

    def test_state_and_expiry(self):
        state = gap_state(model(), GAP, DIGEST)
        self.assertEqual((state.review, state.disposition, state.head, state.inspected_units),
                         ("candidate", "open", None, ("U1",)))
        self.assertIsNone(gap_state(model(), dict(GAP, lifecycle="deprecated"), DIGEST))
        self.assertIsNone(gap_state(model(), dict(GAP, id="bad"), DIGEST))

    def test_action_binding(self):
        m = model()
        self.assertEqual(gap_action_issues(m, ACTION, GAP, DIGEST), [])
        for change in (dict(gapRevision=2), dict(gapDigest="b" * 64), dict(gapRef="GAP-2")):
            self.assertEqual(gap_action_issues(m, dict(ACTION, **change), GAP, DIGEST), ["gap_version_mismatch"])
        self.assertEqual(gap_action_issues(m, ACTION, dict(GAP, lifecycle="deprecated"), DIGEST), ["gap_expired"])
        self.assertEqual(gap_action_issues(m, dict(ACTION, kind="GapRecord"), GAP, DIGEST), ["invalid_schema"])
        self.assertEqual(gap_action_issues(m, dict(ACTION, action="approve"), GAP, DIGEST), ["invalid_schema"])

    def test_registered_action_cannot_approve_unresolved_related_reference(self):
        m = model()
        action = dict(ACTION, relatedRefs=['MISSING-1'])
        m.records.update({GAP['id']: GAP, action['id']: action})
        self.assertEqual(gap_action_issues(m, action, GAP, DIGEST, registered=True),
                         ['unresolved_related_reference'])

    def test_registered_action_cannot_use_another_gaps_head(self):
        m = model()
        action = dict(ACTION, previousActionId='GA-OLD')
        m.records.update({GAP['id']: GAP, action['id']: action,
                          'GA-OLD': dict(ACTION, id='GA-OLD', gapRef='GAP-OTHER')})
        self.assertEqual(gap_action_issues(m, action, GAP, DIGEST, registered=True),
                         ['invalid_previous_action'])

    def test_action_applies_only_with_review(self):
        state = gap_state(model(), GAP, DIGEST)
        kwargs = dict(references={}, snapshot_id="S", rechecks={}, basis=dict(approvable=True))
        same, applied = apply_action(state, ACTION, verify_review=lambda *_a, **_k: False, **kwargs)
        self.assertEqual((same, applied), (state, False))
        new, applied = apply_action(state, ACTION, verify_review=lambda *_a, **_k: True, **kwargs)
        self.assertTrue(applied)
        self.assertEqual((new.review, new.head), ("confirmed", "GACT-1"))

    def test_gap_is_not_operation(self):
        records = {"GAP-1": GAP, "OP-1": dict(kind="OperationDefinition", id="OP-1")}
        self.assertEqual(operation_ref(records, "OP-1")["id"], "OP-1")
        for ref, message in (("GAP-1", "gap_record_is_not_operation"), ("NOPE", "unresolved_operation")):
            with self.assertRaisesRegex(ValueError, message):
                operation_ref(records, ref)
        catalog = CombinationCatalog(model(), [deepcopy(GAP)])
        self.assertEqual(catalog.errors, {"GAP-1": "unknown_kind"})
        self.assertIsNone(catalog.get("GAP-1", "OperationDefinition"))


if __name__ == "__main__":
    unittest.main()
