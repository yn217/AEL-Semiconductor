"""#343 / docs/45 §9.5 IRQ-D01..D05 and 45-AT-03 on small provisional fixtures. Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import interrupt_model as im

SRC = dict(id="S1", triggerKind="edge", maskStage="notify", anchorRef="ANC-S1", span=dict(startLine=3, endLine=4))


class Interrupt(unittest.TestCase):
    def test_d01_masked_notify_only_keeps_pending_without_irq(self):
        r = im.observe(SRC, False, True, True)
        self.assertEqual((r["pending"], r["irq"]), (True, False))

    def test_pending_stage_mask_suppresses_pending(self):
        r = im.observe(dict(SRC, maskStage="pending"), False, True, True)
        self.assertEqual((r["pending"], r["irq"]), (False, False))

    def test_d02_unmask_with_pending_raises_irq(self):
        r = im.observe(SRC, True, False, False)
        self.assertEqual((r["pending"], r["irq"]), (True, True))

    def test_d03_clear_and_set_without_priority_is_undefined(self):
        r = im.observe(SRC, True, False, True, clear=True)
        self.assertEqual((r["status"], r["pending"]), ("undefined", None))
        r = im.observe(dict(SRC, priority="sw_clear"), True, False, True, clear=True)
        self.assertEqual(r["pending"], False)

    def test_d04_level_renotify_undefined_unless_stated(self):
        self.assertEqual(im.level_renotify(dict(SRC, triggerKind="level"))["status"], "undefined")
        self.assertEqual(im.level_renotify(dict(SRC, triggerKind="level", clearRule="renotify"))["renotify"], True)
        self.assertEqual(im.level_renotify(SRC)["status"], "not_applicable")

    def test_d05_other_source_pending_kept(self):
        self.assertEqual(im.other_source_held({"S1": True, "S2": True}, "S1"), {"S1": False, "S2": True})

    def test_unknown_mask_stage_is_not_guessed(self):
        r = im.observe({k: v for k, v in SRC.items() if k != "maskStage"}, False, True, True)
        self.assertEqual((r["status"], r["pending"], r["irq"]), ("unknown", None, None))

    def test_route_view_resolved_and_dangling(self):
        dest = dict(id="D1", anchorRef="ANC-D1")
        csr = dict(id="C1", anchorRef="ANC-C1")
        rows = im.route_view([SRC], [dict(id="R1", sourceRef="S1", destinationRef="D1", csrRef="C1"),
                                     dict(id="R2", sourceRef="S9", destinationRef="D1")], [csr], [dest])
        self.assertEqual(rows[0]["status"], "resolved")
        self.assertEqual(rows[0]["source"]["anchorRef"], "ANC-S1")
        self.assertEqual(rows[1]["status"], "unknown")
        self.assertEqual(rows[1]["missing"], [dict(kind="source", ref="S9")])
        self.assertFalse(rows[1]["csrDeclared"])


if __name__ == "__main__":
    unittest.main()
