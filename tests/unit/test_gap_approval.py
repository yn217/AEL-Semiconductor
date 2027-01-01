from concurrent.futures import ThreadPoolExecutor
from jsonschema import Draft202012Validator
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from gap_approval import approve
from gap_journal import GapJournal
from gap_record import approval_entry_issues, gap_record_issues, gap_state, operation_ref, status
from gap_review import GapConflict
from model_loader import digest as record_digest
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_gap_record import ACTION, DIGEST, GAP, model as base_model

SPAN = dict(startLine=1, startColumn=1, endLine=1, endColumn=2)


def model():
    m = base_model()
    m.anchor_spans = {"ANC-1": dict(SPAN)}
    return m

ALLOW = lambda actor, action: actor == "reviewer"  # noqa: E731
KW = dict(actor_id="reviewer", limited_scope_acknowledged=True, authorize=ALLOW, references={},
          snapshot_id="S", rechecks={})


class GapApprovalTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "journal.sqlite"
        self.journal = GapJournal(self.path)

    def approve(self, action=ACTION, record=GAP, digest=DIGEST, **over):
        return approve(self.journal, model(), record, digest, action, **dict(KW, **over))

    def test_registered_new_revision_preserves_previous_approval(self):
        from unittest.mock import patch
        from gap_policy_fixture import install_gap_policy
        from sael.review.gap_approval import approve_registered
        m = model()
        m.root, m.fatal = self.path.parent, False
        install_gap_policy(m.root)
        m.records.update({GAP['id']: GAP, ACTION['id']: ACTION})
        with patch('sael.review.gap_approval.anchor_basis', return_value=dict(approvable=True)):
            approve_registered(m, ACTION['id'], DIGEST, 'S', 'reviewer', True)
            newer = dict(GAP, revision=2, reason='Updated basis',
                         searchScope=dict(GAP['searchScope'], missingUnitRefs=['U2']))
            new_digest = record_digest(newer)
            action = dict(ACTION, id='GACT-2', gapRevision=2, gapDigest=new_digest)
            m.records.update({newer['id']: newer, action['id']: action})
            with self.assertRaisesRegex(GapConflict, 'approved action'):
                approve_registered(m, action['id'], new_digest, 'S', 'reviewer', False)
            journal = GapJournal(m.root / '.sael-workbench/canonical-gap-actions.sqlite')
            self.assertEqual(journal.read(GAP['id']).head, ACTION['id'])
            state, applied = approve_registered(m, action['id'], new_digest, 'S', 'reviewer', True)
        self.assertTrue(applied)
        self.assertEqual((state.revision, state.head), (2, 'GACT-2'))
        journal = GapJournal(m.root / '.sael-workbench/canonical-gap-actions.sqlite')
        self.assertEqual(journal.read_version(GAP['id'], 1).head, ACTION['id'])
        self.assertEqual(len(journal.history(GAP['id'])), 2)

    def test_pending_limited_scope_can_be_acknowledged_on_retry(self):
        from unittest.mock import patch
        from gap_policy_fixture import install_gap_policy
        from sael.review.gap_approval import approve_registered
        m = model()
        m.root, m.fatal = self.path.parent, False
        install_gap_policy(m.root)
        gap = dict(GAP, searchScope=dict(GAP['searchScope'], missingUnitRefs=['U2']))
        digest = record_digest(gap)
        action = dict(ACTION, gapDigest=digest)
        m.records.update({gap['id']: gap, action['id']: action})
        with patch('sael.review.gap_approval.anchor_basis', return_value=dict(approvable=True)):
            pending, applied = approve_registered(m, action['id'], digest, 'S', 'reviewer', False)
            self.assertFalse(applied)
            self.assertIsNone(pending.head)
            state, applied = approve_registered(m, action['id'], digest, 'S', 'reviewer', True)
            self.assertTrue(applied)
            self.assertEqual(state.head, action['id'])
            self.assertEqual(approve_registered(m, action['id'], digest, 'S', 'reviewer', True), (state, True))
        journal = GapJournal(m.root / '.sael-workbench/canonical-gap-actions.sqlite')
        self.assertEqual([entry['applied'] for entry in journal.history(gap['id'])], [False, True])

    def test_authorised_approval_is_stored_with_history(self):
        state, applied = self.approve()
        self.assertTrue(applied)
        self.assertEqual((state.review, state.head), ("confirmed", "GACT-1"))
        self.assertEqual(self.journal.read("GAP-1"), state)
        [entry] = self.journal.history("GAP-1")
        self.assertEqual(approval_entry_issues(entry), [])
        self.assertEqual((entry["actionId"], entry["actorId"], entry["applied"], entry["reviewAfter"],
                          entry["headAfter"]), ("GACT-1", "reviewer", True, "confirmed", "GACT-1"))
        self.assertEqual(self.approve(), (state, True))
        self.assertEqual(len(self.journal.history("GAP-1")), 1)

    def test_approval_rejects_a_different_snapshot_before_writing(self):
        with self.assertRaisesRegex(GapConflict, 'snapshot'):
            self.approve(snapshot_id='older')
        self.assertFalse(self.path.exists())

    def test_registered_workbench_approval_checks_policy_and_snapshot(self):
        from unittest.mock import patch
        from gap_policy_fixture import install_gap_policy
        from sael.review.gap_approval import approve_registered
        root = self.path.parent
        m = model()
        m.root, m.fatal, m.snapshot_id = root, False, 'CURRENT'
        m.records.update({GAP['id']: GAP, ACTION['id']: ACTION})
        install_gap_policy(root)
        m.records['GACT-BRANCH'] = dict(ACTION, id='GACT-BRANCH')
        with self.assertRaisesRegex(GapConflict, 'branched'):
            approve_registered(m, ACTION['id'], DIGEST, 'CURRENT', 'reviewer', True)
        del m.records['GACT-BRANCH']
        with patch('sael.review.gap_approval.anchor_basis', return_value=dict(approvable=True)):
            with self.assertRaises(GapConflict):
                approve_registered(m, ACTION['id'], DIGEST, 'OLD', 'reviewer', True)
            with self.assertRaises(PermissionError):
                approve_registered(m, ACTION['id'], DIGEST, 'CURRENT', 'unknown', True)
            state, applied = approve_registered(m, ACTION['id'], DIGEST, 'CURRENT', 'reviewer', True)
        self.assertTrue(applied)
        self.assertEqual(state.head, ACTION['id'])

    def test_cli_applies_only_registered_authorized_canonical_action(self):
        from unittest.mock import patch
        from gap_policy_fixture import install_gap_policy
        import sael
        root = self.path.parent
        m = model()
        m.root = root
        m.fatal = False
        # Registered records retain their creation snapshot after publication.
        m.snapshot_id = 'CURRENT'
        m.records.update({GAP["id"]: GAP, ACTION["id"]: ACTION})
        install_gap_policy(root)
        args = ["--project", str(root), "gap-approve-record", ACTION["id"], "--actor", "reviewer",
                "--expected-digest", DIGEST, "--apply", "--expected-snapshot", "CURRENT"]
        with (patch("sael.cli.main.project_dir", return_value=root),
              patch("sael.source.model_loader.load", return_value=m),
              patch("sael.review.gap_approval.anchor_basis", return_value=dict(approvable=True))):
            result, code = sael.execute(sael.parse(args))
            self.assertEqual((code, result["applied"]), (0, True))
            self.assertEqual(result["state"]["head"], ACTION["id"])
            with self.assertRaises(PermissionError):
                invalid = list(args)
                invalid[5] = "unknown"
                sael.execute(sael.parse(invalid))

    def test_cli_rejects_invalid_or_concurrently_published_project(self):
        from unittest.mock import patch
        from sael.project.project_write_lock import publication_lock, WriteBusy
        import sael
        root = self.path.parent
        m = model()
        m.root, m.fatal = root, True
        m.records.update({GAP['id']: GAP, ACTION['id']: ACTION})
        args = ['--project', str(root), 'gap-approve-record', ACTION['id'], '--actor', 'reviewer',
                '--expected-digest', DIGEST, '--apply', '--expected-snapshot', 'S']
        with (patch('sael.cli.main.project_dir', return_value=root),
              patch('sael.source.model_loader.load', return_value=m)):
            with self.assertRaisesRegex(ValueError, 'Invalid project'):
                sael.execute(sael.parse(args))
            m.fatal = False
            m.snapshot_id = 'NEW'
            with self.assertRaisesRegex(ValueError, 'Snapshot changed'):
                sael.execute(sael.parse(args))
            m.snapshot_id = 'S'
            with publication_lock(root):
                with self.assertRaises(WriteBusy):
                    sael.execute(sael.parse(args))
        self.assertFalse((root / '.sael-workbench/canonical-gap-actions.sqlite').exists())

    def test_approval_records_time_reason_and_states(self):
        self.approve()
        [entry] = self.journal.history("GAP-1")
        self.assertEqual(approval_entry_issues(entry), [])
        self.assertEqual(entry["reason"], ACTION["reason"])
        self.assertEqual(entry["previousState"], dict(review="candidate", disposition="open", head=None))
        self.assertEqual(entry["nextState"], dict(review="confirmed", disposition=entry["dispositionAfter"], head="GACT-1"))
        self.assertRegex(entry["at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00$")

    def test_identical_retry_keeps_the_recorded_history(self):
        self.approve()
        before = self.journal.history("GAP-1")
        self.approve()
        self.assertEqual(self.journal.history("GAP-1"), before)

    def test_reassessment_is_in_history_with_states_and_reason(self):
        self.approve()
        before = self.journal.read("GAP-1")
        event = dict(id="GACT-R1", expectedRevision=1, expectedDigest=DIGEST, profileId="default",
                     previousActionId="GACT-1", actorId="reviewer", reason="Specification changed")
        self.journal.advance_version(gap_state(model(), dict(GAP, revision=2), "c" * 64), expected_revision=1,
                                     expected_digest=DIGEST, expected_head="GACT-1", review_event=event)
        [approved, reassessed] = self.journal.history("GAP-1")
        self.assertEqual((reassessed["actionId"], reassessed["action"], reassessed["applied"],
                          reassessed["reason"]), ("GACT-R1", "reassess", True, "Specification changed"))
        self.assertEqual(reassessed["previousState"],
                         dict(review=before.review, disposition=before.disposition, head=before.head))
        self.assertEqual(reassessed["nextState"], dict(review="candidate", disposition="open", head=None))
        self.assertEqual(approval_entry_issues(reassessed), [])
        self.assertEqual(approved["actionId"], "GACT-1")

    def test_authority_is_required_and_refusal_stores_nothing(self):
        for over in (dict(authorize=None), dict(authorize=lambda *_: False), dict(authorize=lambda *_: "yes"),
                     dict(actor_id="intruder")):
            with self.assertRaises(PermissionError):
                self.approve(**over)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.journal.history("GAP-1"), [])
        for actor in ("", "  ", None, "x" * 101):
            with self.assertRaises(ValueError):
                self.approve(actor_id=actor)
        self.assertFalse(self.path.exists())

    def test_version_digest_and_expiry_are_checked_before_authority(self):
        for change in (dict(gapRevision=2), dict(gapDigest="b" * 64), dict(gapRef="GAP-2")):
            with self.assertRaises(GapConflict):
                self.approve(dict(ACTION, **change), authorize=lambda *_: False)
        with self.assertRaises(GapConflict):
            self.approve(record=dict(GAP, lifecycle="deprecated"))
        for bad in (dict(ACTION, action="approve"), dict(ACTION, kind="GapRecord"), dict(ACTION, extra=1)):
            with self.assertRaises(ValueError):
                self.approve(bad)
        self.assertFalse(self.path.exists())
        with self.assertRaises(ValueError):
            self.approve(dict(ACTION, action="resolve"))
        self.assertEqual(self.journal.history("GAP-1"), [])
        with self.assertRaises(KeyError):
            self.journal.read("GAP-1")

    def test_invalid_transition_rolls_back_new_candidate_in_existing_journal(self):
        self.approve()
        existing = self.journal.read("GAP-1")
        record = dict(GAP, id="GAP-2")
        digest = record_digest(record)
        action = dict(ACTION, id="GACT-2", gapRef="GAP-2", gapDigest=digest, action="resolve",
                      recheckSnapshotId="S", evaluationDigest="a" * 64)
        with self.assertRaisesRegex(ValueError, "Invalid gap transition"):
            self.approve(action, record=record, digest=digest)
        with self.assertRaises(KeyError):
            self.journal.read("GAP-2")
        self.assertEqual(self.journal.read("GAP-1"), existing)
        self.assertEqual(self.journal.history("GAP-2"), [])

    def test_limited_scope_without_acknowledgement_stays_pending(self):
        record = dict(GAP, searchScope=dict(GAP["searchScope"], missingUnitRefs=["U2"]))
        digest = record_digest(record)
        action = dict(ACTION, gapDigest=digest)
        state, applied = self.approve(action, record=record, digest=digest, limited_scope_acknowledged=False)
        self.assertFalse(applied)
        self.assertEqual((state.review, state.head), ("candidate", None))
        [entry] = self.journal.history("GAP-1")
        self.assertEqual((entry["applied"], entry["reviewAfter"], entry["headAfter"]), (False, "candidate", None))
        self.assertEqual(approval_entry_issues(entry), [])
        state, applied = self.approve(dict(action, id="GACT-2"), record=record, digest=digest)
        self.assertTrue(applied)
        self.assertEqual(state.head, "GACT-2")

    def test_concurrent_authorised_approvals_do_not_branch(self):
        def attempt(identity):
            try:
                return self.approve(dict(ACTION, id=identity))[1]
            except GapConflict:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, ("GACT-1", "GACT-2")))
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(len(self.journal.read("GAP-1").history), 1)
        self.assertEqual(sum(e["applied"] for e in self.journal.history("GAP-1")), 1)

    def test_rtl_only_or_unfetched_anchor_cannot_confirm(self):
        m = model()
        m.records["ART-R"] = {"kind": "Artifact", "artifactKind": "rtl"}
        m.records["ANC-R"] = {"kind": "Anchor", "artifact": "ART-R"}
        m.resolved.add("ANC-R")
        m.records["ART-O"] = {"kind": "Artifact", "artifactKind": "spec", "profiles": ["other"]}
        m.records["ANC-O"] = {"kind": "Anchor", "artifact": "ART-O"}
        m.resolved.add("ANC-O")
        m.anchor_spans.update({"ANC-R": dict(SPAN), "ANC-O": dict(SPAN)})
        for ref, reason in (("ANC-R", "rtl_only"), ("ANC-O", "specification_unit_not_fetched")):
            journal = GapJournal(self.path.with_name(ref + ".sqlite"))
            record = dict(GAP, sourceAnchorRefs=[ref])
            digest = record_digest(record)
            with self.assertRaisesRegex(ValueError, reason):
                approve(journal, m, record, digest, dict(ACTION, sourceAnchorRefs=[ref], gapDigest=digest), **KW)
            self.assertEqual(journal.history("GAP-1"), [])

    def test_changed_content_cannot_use_an_old_digest(self):
        with self.assertRaisesRegex(GapConflict, "content digest"):
            self.approve(record=dict(GAP, reason="Changed after review"))
        self.assertFalse(self.path.exists())

    def test_old_version_cannot_be_approved_after_a_new_one(self):
        self.approve()
        newer = dict(GAP, revision=2)
        self.journal.advance_version(gap_state(model(), newer, "c" * 64), expected_revision=1,
                                     expected_digest=DIGEST, expected_head="GACT-1")
        with self.assertRaises(GapConflict):
            self.approve(dict(ACTION, id="GACT-2", previousActionId="GACT-1"))
        self.assertEqual(self.journal.read("GAP-1").revision, 2)
        self.assertEqual(self.journal.read_version("GAP-1", 1).head, "GACT-1")


class GapRegressionTest(unittest.TestCase):
    def test_existing_journal_rows_and_state_survive_later_refusals(self):
        with TemporaryDirectory() as temp:
            journal = GapJournal(Path(temp) / "j.sqlite")
            journal.initialize(gap_state(model(), GAP, DIGEST))
            legacy = dict(id="GACT-OLD", gapRef="GAP-1", gapRevision=1, gapDigest=DIGEST, profileId="default",
                          previousActionId=None, action="confirm", reason="r", relatedRefs=[],
                          recheckSnapshotId=None, evaluationDigest=None)
            approved, _ = journal.submit(legacy, verify_review=lambda *_a, **_k: True, references={},
                                         snapshot_id="S", rechecks={}, basis=dict(approvable=True))
            before = journal.history("GAP-1")
            self.assertEqual([approval_entry_issues(e) for e in before], [[]])
            self.assertIsNone(before[0]["actorId"])
            for denied in (dict(authorize=None), dict(authorize=lambda *_: False)):
                with self.assertRaises(PermissionError):
                    approve(journal, model(), GAP, DIGEST, dict(ACTION, id="GACT-NEW", previousActionId="GACT-OLD"),
                            **dict(KW, **denied))
            self.assertEqual(journal.read("GAP-1"), approved)
            self.assertEqual(journal.history("GAP-1"), before)

    def test_draft_reviewed_approved_expired_are_distinct_and_never_operations(self):
        states = {}
        for lifecycle in ("draft", "reviewed", "approved", "deprecated"):
            record = dict(GAP, lifecycle=lifecycle)
            states[lifecycle] = (status(record), gap_record_issues(model(), record),
                                 gap_state(model(), record, DIGEST) is not None)
            with self.assertRaisesRegex(ValueError, "gap_record_is_not_operation"):
                operation_ref({"GAP-1": record}, "GAP-1")
        self.assertEqual(states, dict(draft=("draft", [], True), reviewed=("reviewed", [], True),
                                      approved=("approved", [], True), deprecated=("expired", [], False)))


class GapSchemaRegistrationTest(unittest.TestCase):
    def load(self, relative):
        return json.loads((ROOT / relative).read_text("utf8"))

    def test_canonical_schema_matches_candidate_definitions(self):
        canonical = self.load("contracts/schemas/gap-record.schema.json")
        candidate = self.load("contracts/schemas/combination-record-candidate.schema.json")
        for name in ("gap", "gapAction", "id", "profile", "hash", "target"):
            self.assertEqual(canonical["$defs"][name], candidate["$defs"][name], name)
        self.assertEqual(canonical["$id"], "urn:sael:gap-record:v1")
        Draft202012Validator.check_schema(canonical)

    def test_openapi_components_validate_and_reject(self):
        spec = self.load("contracts/api/openapi.json")
        names = ("GapRecord", "GapAction", "GapApprovalEntry")
        self.assertTrue(set(names) <= set(spec["components"]["schemas"]))
        entry = dict(kind="GapApprovalEntry", actionId="GACT-1", gapRef="GAP-1", gapRevision=1, gapDigest=DIGEST,
                     profileId="default", previousActionId=None, action="confirm", actorId="reviewer",
                     at="2026-12-28T00:00:00+00:00", reason="r", previousState=None, nextState=None,
                     applied=True, reviewAfter="confirmed", dispositionAfter="open", headAfter="GACT-1")
        for name, good in zip(names, (GAP, ACTION, entry)):
            validator = Draft202012Validator({"$ref": "#/components/schemas/" + name,
                                              "components": spec["components"]})
            self.assertTrue(validator.is_valid(good), name)
            self.assertFalse(validator.is_valid(dict(good, extra=1)), name)
        canonical = Draft202012Validator({"$ref": "#/$defs/gapApprovalEntry",
                                          "$defs": self.load("contracts/schemas/gap-record.schema.json")["$defs"]})
        self.assertTrue(canonical.is_valid(entry))
        self.assertFalse(canonical.is_valid(dict(entry, reviewAfter="approved")))
        self.assertEqual(approval_entry_issues(dict(entry, applied="yes")), ["invalid_schema"])


if __name__ == "__main__":
    unittest.main()
