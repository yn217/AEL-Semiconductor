import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".."))
import workflow_transitions as w


def ready(wb, target="R1", snap="s1"):
    r = wb.select(target, snap)
    assert wb.evidence_loaded(r, snap, target)


class T(unittest.TestCase):
    def test_save_key_cannot_commit_a_new_draft_or_change_version(self):
        wb = w.Workbench(); ready(wb); wb.edit(decision="reject", note="x")
        self.assertEqual(wb.save("k", 0, "approve"), "COMMITTED")
        self.assertEqual(wb.committed["R1"]["decision"], "approve")
        self.assertEqual(wb.save("k", 1, "approve"), "KEY_CONFLICT")
        ready(wb); wb.edit(note="new")
        self.assertEqual(wb.save("k", 0, "approve"), "KEY_CONFLICT")
        self.assertEqual(wb.draft, {"note": "new"})

    def test_stale_draft_cannot_save(self):
        wb = w.Workbench(); ready(wb); wb.edit(note="x")
        wb.revision_changed("s2")
        self.assertEqual(wb.save("k", 0, "approve"), "BLOCKED")
        self.assertEqual(wb.draft, {"note": "x"})

    def test_direct_selection_preserves_unsaved_draft(self):
        wb = w.Workbench(); ready(wb); wb.edit(note="draft")
        self.assertIsNone(wb.select("R2", "s1"))
        self.assertEqual((wb.target, wb.draft), ("R1", {"note": "draft"}))
        self.assertIsNotNone(wb.select("R1", "s1"))
        self.assertEqual(wb.draft, {"note": "draft"})
        self.assertIsNotNone(wb.select("R2", "s1", discard=True))
        self.assertIsNone(wb.draft)

    def test_classification(self):
        self.assertEqual(len(w.TRANSITIONS), 15)
        for n in range(2, 10):
            self.assertEqual(w.redraw_scope(f"TR{n:02d}"), "region")
        self.assertEqual(w.redraw_scope("TR14"), "region")
        self.assertEqual((w.history_action("TR02"), w.history_action("TR05"), w.history_action("TR07")),
                         ("push", "replace", "none"))

    def test_aba_stale_request_rejected(self):
        wb = w.Workbench()
        a1 = wb.select("A", "s1"); b = wb.select("B", "s1"); a2 = wb.select("A", "s1")
        self.assertFalse(wb.evidence_loaded(a1, "s1", "A"))
        self.assertFalse(wb.evidence_loaded(b, "s1", "B"))
        self.assertEqual(wb.state, "LOADING_EVIDENCE")
        self.assertTrue(wb.evidence_loaded(a2, "s1", "A"))

    def test_save_idempotent_and_cas(self):
        wb = w.Workbench(); ready(wb); wb.edit(note="x")
        self.assertEqual(wb.save("k1", 0, "approve"), "COMMITTED")
        self.assertEqual(wb.save("k1", 0, "approve"), "COMMITTED")
        self.assertEqual(wb.version, 1)
        ready(wb, "R2"); wb.edit(note="y")
        self.assertEqual(wb.save("k2", 0, "approve"), "CONFLICT")
        self.assertEqual(wb.draft, {"note": "y"})

    def test_partial_evidence_cannot_approve(self):
        wb = w.Workbench(); r = wb.select("R1", "s1"); wb.evidence_loaded(r, "s1", "R1", complete=False)
        wb.edit(note="n")
        self.assertEqual(wb.save("k", 0, "approve"), "BLOCKED")
        self.assertNotIn("R1", wb.committed)
        wb.fail_save()
        self.assertEqual(wb.save("k2", 0, "approve"), "BLOCKED")

    def test_idempotency_key_cannot_cross_targets(self):
        wb = w.Workbench(); ready(wb); wb.edit(note="x"); wb.save("k", 0, "approve")
        ready(wb, "R2"); wb.edit(note="y")
        self.assertEqual(wb.save("k", 1, "approve"), "KEY_CONFLICT")
        self.assertNotIn("R2", wb.committed)

    def test_save_failure_keeps_draft(self):
        wb = w.Workbench(); ready(wb); wb.edit(note="n"); wb.fail_save()
        self.assertEqual(wb.state, "ERROR"); self.assertEqual(wb.draft, {"note": "n"})
        self.assertTrue(wb.edit(note="m"))

    def test_next_requires_explicit_choice_with_draft(self):
        wb = w.Workbench(); ready(wb); wb.edit(note="n")
        self.assertIsNone(wb.next_target("R2", "s1"))
        self.assertEqual(wb.target, "R1")
        self.assertIsNotNone(wb.next_target("R2", "s1", unsaved="discard"))
        self.assertEqual(wb.target, "R2")

    def test_retained_draft_returns_only_to_its_snapshot_and_target(self):
        wb = w.Workbench(); ready(wb); wb.edit(note="draft")
        ticket = wb.next_target("R2", "s1", unsaved="retain")
        self.assertTrue(wb.evidence_loaded(ticket, "s1", "R2"))
        self.assertIsNone(wb.draft)
        ticket = wb.next_target("R1", "s2")
        self.assertTrue(wb.evidence_loaded(ticket, "s2", "R1"))
        self.assertIsNone(wb.draft)
        ticket = wb.next_target("R1", "s1")
        self.assertTrue(wb.evidence_loaded(ticket, "s1", "R1"))
        self.assertEqual(wb.draft, {"note": "draft"})

    def test_job_done_keeps_selection_and_focus(self):
        wb = w.Workbench(); ready(wb); wb.focus = "decision-input"
        before = (wb.target, wb.state, wb.focus)
        self.assertEqual(wb.job_done("j1", "s1"), "applied")
        self.assertEqual(wb.job_done("j2", "old"), "quarantined")
        self.assertEqual((wb.target, wb.state, wb.focus), before)

    def test_revision_change_makes_decisions_stale(self):
        wb = w.Workbench(); ready(wb); wb.edit(note="n"); wb.save("k", 0, "approve")
        wb.revision_changed("s2")
        self.assertEqual(wb.state, "STALE"); self.assertTrue(wb.committed["R1"]["stale"])


if __name__ == "__main__":
    unittest.main()
