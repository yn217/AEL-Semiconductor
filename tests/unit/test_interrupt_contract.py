"""docs/45 §9.5 IRQ-D01..D05 provisional fixtures (not product results)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import interrupt_contract as ic

U = ic.UNKNOWN
FULL = dict(triggerKind="edge", polarity="high", maskStage="notify_gate", clearSetPriority="hw_set",
            resetPending=0, domainRef="clk_a")
LEVEL = dict(FULL, triggerKind="level")


class InterruptContract(unittest.TestCase):
    def test_invalid_rules_do_not_produce_predictions(self):
        for changes in (dict(polarity="invalid"), dict(triggerKind="invalid"),
                        dict(maskStage="invalid")):
            result = ic.step(dict(FULL, **changes), 0, 1, 0, mask=1)
            self.assertEqual(result["pending"], U)
        self.assertEqual(ic.step(dict(LEVEL, levelRenotify="invalid"), 0, 1, 0, 0, clear=1)["pending"], U)
        self.assertEqual(ic.step(dict(FULL, resetPending=False), 0, 0, 0, 0, reset=1)["pending"], U)
        self.assertIn("RESET_PENDING_UNKNOWN", [f["code"] for f in ic.check_source(dict(FULL, resetPending=False))])

    def test_d01_masked_event_pends_but_does_not_notify(self):
        o = ic.step(FULL, 0, 1, 0, mask=1)
        self.assertEqual((o["rawEvent"], o["pending"], o["mask"], o["irq"], o["ack"]), (1, 1, 1, 0, 0))

    def test_d02_unmask_with_pending_raises_irq(self):
        self.assertEqual(ic.step(FULL, 1, 0, 0, mask=0)["irq"], 1)

    def test_pending_gate_suppresses_pending_generation(self):
        spec = dict(FULL, maskStage="pending_gate")
        o = ic.step(spec, 0, 1, 0, mask=1)
        self.assertEqual((o["pending"], o["irq"]), (0, 0))
        self.assertEqual(ic.step(spec, 1, 0, 0, mask=1)["irq"], U)

    def test_mask_stage_undefined_is_unknown(self):
        spec = dict(FULL, maskStage=None)
        self.assertEqual(ic.step(spec, 0, 1, 0, mask=1)["pending"], U)
        self.assertEqual(ic.step(spec, 0, 1, 0, mask=0)["pending"], 1)

    def test_d03_clear_and_set_same_cycle(self):
        self.assertEqual(ic.step(FULL, 1, 1, 0, 0, clear=1)["pending"], 1)
        self.assertEqual(ic.step(dict(FULL, clearSetPriority="sw_clear"), 1, 1, 0, 0, clear=1)["pending"], 0)
        self.assertEqual(ic.step(dict(FULL, clearSetPriority=None), 1, 1, 0, 0, clear=1)["pending"], U)

    def test_edge_does_not_renotify_while_held(self):
        self.assertEqual(ic.step(FULL, 0, 1, 1, 0)["pending"], 0)
        self.assertEqual(ic.step(FULL, 0, 1, 1, 0, clear=1)["pending"], 0)

    def test_d04_level_renotify_after_clear(self):
        self.assertEqual(ic.step(LEVEL, 1, 1, 1, 0, clear=1)["pending"], U)
        self.assertEqual(ic.step(dict(LEVEL, levelRenotify="re_pend"), 1, 1, 1, 0, clear=1)["pending"], 1)
        self.assertEqual(ic.step(dict(LEVEL, levelRenotify="stay_clear"), 1, 1, 1, 0, clear=1)["pending"], 0)
        self.assertEqual(ic.step(LEVEL, 0, 1, 1, 0)["pending"], 1)

    def test_low_polarity(self):
        self.assertEqual(ic.step(dict(FULL, polarity="low"), 0, 0, 1, 0)["pending"], 1)
        self.assertEqual(ic.step(dict(FULL, polarity=None), 0, 1, 0, 0)["pending"], U)

    def test_reset_keeps_defined_value_or_unknown(self):
        self.assertEqual(ic.step(FULL, 1, 0, 0, 0, reset=1)["pending"], 0)
        self.assertEqual(ic.step(dict(FULL, resetPending=1), 0, 0, 0, 0, reset=1)["pending"], 1)
        self.assertEqual(ic.step(dict(FULL, resetPending=None), 0, 0, 0, 0, reset=1)["pending"], U)

    def test_d05_other_source_pending_is_kept(self):
        out = ic.step_all(dict(A=FULL, B=FULL), dict(A=1, B=1), dict(A=0, B=0), dict(A=0, B=0), dict(A=0, B=0),
                          clears=dict(A=1))
        self.assertEqual((out["A"]["pending"], out["B"]["pending"]), (0, 1))

    def test_multi_source_priority(self):
        self.assertEqual(ic.arbitrate(dict(A=1, B=1))["status"], U)
        self.assertEqual(ic.arbitrate(dict(A=1, B=1), ["B", "A"])["winner"], "B")
        self.assertEqual(ic.arbitrate(dict(A=1, B=1, C=0), ["B"])["status"], U)
        self.assertEqual(ic.arbitrate(dict(A=0, B=1))["winner"], "B")
        self.assertIsNone(ic.arbitrate(dict(A=0, B=0))["winner"])
        self.assertEqual(ic.arbitrate(dict(A=U, B=1))["status"], U)

    def test_check_source_reports_undefined_rules(self):
        self.assertEqual(ic.check_source(FULL), [])
        codes = [f["code"] for f in ic.check_source({})]
        for c in ("TRIGGER_UNKNOWN", "MASK_STAGE_UNKNOWN", "CLEAR_SET_PRIORITY_UNKNOWN", "RESET_PENDING_UNKNOWN"):
            self.assertIn(c, codes)
        self.assertIn("LEVEL_RENOTIFY_UNKNOWN", [f["code"] for f in ic.check_source(LEVEL)])

    def test_csr_and_cdc_cross_checks(self):
        spec = dict(FULL, clearRule="sw_w1c")
        self.assertEqual([f["code"] for f in ic.check_source(spec, csr_field=dict(access="RW", reset=1))],
                         ["CSR_ACCESS_MISMATCH", "CSR_RESET_MISMATCH"])
        self.assertEqual(ic.check_source(spec, csr_field=dict(access="W1C", reset=0)), [])
        self.assertEqual(ic.check_source(FULL, destination_domain="clk_b")[0]["code"], "CDC_CROSSING_UNREFERENCED")
        self.assertEqual(ic.check_source(dict(FULL, domainCrossingRef="CDC-1"), destination_domain="clk_b"), [])

    def test_invalid_input_rejected(self):
        for args in ((FULL, 2, 0, 0, 0), (FULL, 0, True, 0, 0), (FULL, 0, 0, 0, None)):
            with self.assertRaises(ValueError):
                ic.step(*args)
        with self.assertRaises(ValueError):
            ic.check_source(dict(FULL, maskStage="bogus"))


if __name__ == "__main__":
    unittest.main()
