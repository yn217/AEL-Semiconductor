"""#183 / L08: CSR enable/pending/clear trace on a small fixture (docs/45 IRQ-D01..D05 provisional)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import csr_interrupt_trace as t

EN = dict(name="IRQ_EN", lsb=0, msb=0, access="RW", reset=0, anchorRef="ANC-EN", span=dict(startLine=5, endLine=6))
PE = dict(name="IRQ_PEND", lsb=1, msb=1, access="W1C", reset=0, anchorRef="ANC-PEND", span=dict(startLine=7, endLine=8))
ROLE_EN = dict(field="IRQ_EN", expectedAccess="RW")
ROLE_PE = dict(field="IRQ_PEND", expectedAccess="W1C")


def run(fields, steps, priority=None):
    return t.trace(8, fields, ROLE_EN, ROLE_PE, steps, priority)


class CsrInterruptTrace(unittest.TestCase):
    def test_good_setup_masked_event_then_unmask_then_clear(self):
        rows = run([EN, PE], [dict(label="event", hwEvent=True), dict(label="unmask", write=dict(data=0b01)),
                              dict(label="clear", write=dict(data=0b11)), dict(label="mask-off", write=dict(data=0b00))])
        self.assertEqual([(r["pending"], r["enable"], r["irq"]) for r in rows], [(1, 0, 0), (1, 1, 1), (0, 1, 0), (0, 0, 0)])
        self.assertEqual(rows[0]["pendingRef"]["anchorRef"], "ANC-PEND")
        self.assertEqual(rows[0]["enableRef"]["span"], dict(startLine=5, endLine=6))
        self.assertEqual(t.check_setup(8, [EN, PE], ROLE_EN, ROLE_PE), [])

    def test_writing_zero_to_w1c_does_not_clear(self):
        rows = run([EN, PE], [dict(hwEvent=True), dict(write=dict(data=0b01))])
        self.assertEqual(rows[1]["pending"], 1)

    def test_clear_and_set_same_edge_is_undefined_without_priority(self):
        steps = [dict(hwEvent=True), dict(hwEvent=True, write=dict(data=0b11))]
        rows = run([EN, PE], steps)
        self.assertEqual((rows[1]["pending"], rows[1]["irq"]), (None, None))
        self.assertIn("priority not specified", rows[1]["reasons"][0])
        self.assertEqual(run([EN, PE], steps, "hw_set")[1]["pending"], 1)
        self.assertEqual(run([EN, PE], steps, "sw_clear")[1]["pending"], 0)

    def test_byte_enable_blocks_clear(self):
        wide = dict(PE, lsb=9, msb=9)
        rows = t.trace(16, [EN, wide], ROLE_EN, ROLE_PE,
                       [dict(hwEvent=True), dict(write=dict(data=0x200, byteEnable=0b01))])
        self.assertEqual(rows[1]["pending"], 1)
        rows = t.trace(16, [EN, wide], ROLE_EN, ROLE_PE,
                       [dict(hwEvent=True), dict(write=dict(data=0x200, byteEnable=0b10))])
        self.assertEqual(rows[1]["pending"], 0)

    def test_bad_settings_return_to_source_span(self):
        ro_enable = dict(EN, access="RO")
        rw_pending = dict(PE, access="RW")
        found = t.check_setup(8, [ro_enable, rw_pending], ROLE_EN, ROLE_PE)
        self.assertEqual([(f["code"], f["role"], f["anchorRef"]) for f in found],
                         [("ACCESS_MISMATCH", "enable", "ANC-EN"), ("ACCESS_MISMATCH", "pending", "ANC-PEND")])
        self.assertEqual(found[1]["span"], dict(startLine=7, endLine=8))
        rows = run([ro_enable, PE], [dict(label="unmask", write=dict(data=0b01)), dict(hwEvent=True)])
        self.assertEqual((rows[1]["enable"], rows[1]["irq"]), (0, 0))   # RO enable never turns on

    def test_ro_pending_cannot_be_cleared(self):
        ro = dict(PE, access="RO")
        rows = run([EN, ro], [dict(hwEvent=True), dict(write=dict(data=0b10))])
        self.assertEqual(rows[1]["pending"], 1)
        self.assertEqual(t.check_setup(8, [EN, ro], ROLE_EN, ROLE_PE)[0]["code"], "ACCESS_MISMATCH")

    def test_unknown_reset_is_not_zero_and_propagates(self):
        unknown = {k: v for k, v in PE.items() if k != "reset"}
        rows = run([EN, unknown], [dict(write=dict(data=0b01)), dict(hwEvent=True)])
        self.assertIsNone(rows[0]["pending"])
        self.assertEqual((rows[1]["pending"], rows[1]["irq"]), (None, None))
        self.assertIn("RESET_UNKNOWN", [f["code"] for f in t.check_setup(8, [EN, unknown], ROLE_EN, ROLE_PE)])

    def test_unknown_access_is_unknown_not_held(self):
        rows = run([dict(EN, access="XYZ"), PE], [dict(write=dict(data=0b01))])
        self.assertIsNone(rows[0]["enable"])
        self.assertIsNone(rows[0]["irq"])

    def test_findings_resolve_to_text_in_a_source_file(self):
        import tempfile
        lines = ["# fixture spec", "", "## IRQ register", "", "IRQ_EN bit0 RW enable", "(reset 0)",
                 "IRQ_PEND bit1 W1C pending", "(reset 0)"]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "spec.md"
            path.write_text("\n".join(lines), encoding="utf-8")
            src = path.read_text(encoding="utf-8").splitlines()
            found = t.check_setup(8, [EN, dict(PE, access="RW")], ROLE_EN, ROLE_PE)
            self.assertEqual(len(found), 1)
            span = found[0]["span"]
            quoted = " ".join(src[span["startLine"] - 1:span["endLine"]])
            self.assertIn(found[0]["field"] if "field" in found[0] else "IRQ_PEND", quoted)
            self.assertIn("W1C", quoted)

    def test_untraceable_fixture_is_refused(self):
        for fields in ([EN], [EN, dict(PE, msb=40, lsb=40)], [EN, EN]):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                run(fields, [dict(hwEvent=True)])


if __name__ == "__main__":
    unittest.main()
