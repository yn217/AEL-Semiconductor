from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from unit.test_gap_record import ACTION, DIGEST, GAP, model
from gap_policy_fixture import install_gap_policy
from sael.analysis.gap_review import GapConflict
from sael.review.gap_approval import approve_registered
from sael.review.gap_recheck import evaluate_registered


class RegisteredGapRecheck(unittest.TestCase):
    def test_decision_cell_requires_exact_grounded_selection(self):
        from types import SimpleNamespace
        from unit.test_decision_table import fifo_table
        from sael.combination.decision_table import DecisionTablePreview

        raw = fifo_table()
        selection = dict(rst="1", occ="empty", wr="0", rd="1")
        target = dict(kind="decision_cell", tableRef=raw["id"], selections=selection, outputId="rd_accept")
        gap = dict(gapKind="missing_expected", targets=[target])
        m = SimpleNamespace(snapshot_id="S", profile="default", resolved={raw["id"]})
        unreviewed = DecisionTablePreview(raw)
        reviewed = DecisionTablePreview(raw, verified_rule_ids=[r["id"] for r in raw["rules"]])
        with patch("sael.review.gap_recheck.table", return_value=(raw, unreviewed, "unreviewed")):
            self.assertTrue(evaluate_registered(m, gap)[1])
        with patch("sael.review.gap_recheck.table", return_value=(raw, reviewed, "reviewed")):
            self.assertFalse(evaluate_registered(m, gap)[1])
            target["selections"] = dict(selection, rd="invalid")
            with self.assertRaises(GapConflict):
                evaluate_registered(m, gap)

    def test_recheck_requires_current_evidence_and_resolution_requires_clear_diagnostic(self):
        with TemporaryDirectory() as folder:
            m = model()
            m.root, m.fatal = Path(folder), False
            gap = dict(GAP, targets=[dict(kind="interaction_expectation", caseRef="IC-1", expectationId="E1")])
            from sael.source.model_loader import digest
            gap_digest = digest(gap)
            action = dict(ACTION, gapDigest=gap_digest)
            case = dict(kind="InteractionCase", profileId=m.profile, lifecycle="draft",
                        expectations=[dict(id="E1", expectation=dict(kind="undefined", sourceAnchorRefs=[]))])
            m.records.update({gap["id"]: gap, action["id"]: action, "IC-1": case})
            m.resolved.add("IC-1")
            install_gap_policy(m.root)
            with patch("sael.review.gap_approval.anchor_basis", return_value=dict(approvable=True)):
                state, _ = approve_registered(m, action["id"], gap_digest, m.snapshot_id, "reviewer", True)
                evidence, present = evaluate_registered(m, gap)
                self.assertTrue(present)
                recheck = dict(action, id="GACT-2", action="recheck", previousActionId=state.head,
                               recheckSnapshotId=m.snapshot_id, evaluationDigest=evidence)
                m.records[recheck["id"]] = recheck
                state, _ = approve_registered(m, recheck["id"], gap_digest, m.snapshot_id, "reviewer", True)
                resolve = dict(recheck, id="GACT-3", action="resolve", previousActionId=state.head)
                m.records[resolve["id"]] = resolve
                with self.assertRaisesRegex(ValueError, "Diagnostic"):
                    approve_registered(m, resolve["id"], gap_digest, m.snapshot_id, "reviewer", True)
                case["expectations"][0]["expectation"] = dict(kind="literal", value="0", sourceAnchorRefs=["ANC-1"])
                with self.assertRaises(GapConflict):
                    approve_registered(m, resolve["id"], gap_digest, m.snapshot_id, "reviewer", True)
                evidence, present = evaluate_registered(m, gap)
                self.assertFalse(present)
                recheck = dict(recheck, id="GACT-4", previousActionId=state.head, evaluationDigest=evidence)
                m.records[recheck["id"]] = recheck
                state, _ = approve_registered(m, recheck["id"], gap_digest, m.snapshot_id, "reviewer", True)
                resolve = dict(resolve, id="GACT-5", previousActionId=state.head, evaluationDigest=evidence)
                m.records[resolve["id"]] = resolve
                state, applied = approve_registered(m, resolve["id"], gap_digest, m.snapshot_id, "reviewer", True)
                self.assertTrue(applied)
                self.assertEqual(state.disposition, "resolved")
