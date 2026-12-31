"""#304: docs/37 acceptance (CSR-AT-01, CSR-D01..D05) on isolated in-memory fixtures.

Expected values are derived from the docs/37 text (section 5 and 8.2) by the small reference rules in this file,
not by calling csr_model. Items csr_model cannot yet do fail on purpose; nothing is skipped or xfailed.
Passing here is not acceptance: independent review is still required (docs/11 section 5, docs/35).
"""
import itertools
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import csr_model as csr

CONTRACT = ROOT / "tests" / "contracts" / "hardware-domain-detail-part1.json"


def field(name, lsb, msb, access="RW", reset=0, **extra):
    return dict(name=name, lsb=lsb, msb=msb, access=access, reset=reset, **extra)


def codes(findings):
    return {f["code"] for f in findings}


def ref_race(old, clear, set_, priority):
    """docs/37 section 5: one W1C bit; None means the spec has not decided yet."""
    if clear and set_:
        return {"hw_set": 1, "sw_clear": 0}.get(priority)
    return 1 if set_ else 0 if clear else old


class ContractIds(unittest.TestCase):
    def test_contract_lists_every_acceptance_id_unrun(self):
        cases = {c["id"]: c for c in json.loads(CONTRACT.read_text(encoding="utf-8"))["cases"]}
        for n in range(1, 6):
            self.assertIn(f"CSR-D0{n}", cases)
            self.assertEqual(cases[f"CSR-D0{n}"]["status"], "not_run")


class CsrAt01(unittest.TestCase):
    """address/field overlap versus legal alias."""

    def test_field_overlap_is_reported_and_declared_alias_is_not_an_overlap(self):
        base = field("CTRL", 0, 3)
        self.assertEqual(codes(csr.check_register(8, [base, field("OTHER", 2, 5)])) & {"OVERLAP", "DECLARED_ALIAS"}, {"OVERLAP"})
        self.assertEqual(codes(csr.check_register(8, [base, field("MIRROR", 0, 3, aliasOf="CTRL")])) & {"OVERLAP", "DECLARED_ALIAS"},
                         {"DECLARED_ALIAS"})

    def test_adjacent_fields_are_not_an_overlap(self):
        self.assertNotIn("OVERLAP", codes(csr.check_register(8, [field("A", 0, 3), field("B", 4, 7)])))

    def test_register_address_overlap_is_detected_and_declared_alias_address_is_legal(self):
        check = getattr(csr, "check_address_map", None)
        self.assertIsNotNone(check, "NOT IMPLEMENTED: no register-address overlap check in csr_model (docs/37 section 3)")
        blocks = [dict(name="STATUS", offsetBytes=0x10, widthBits=32), dict(name="CLASH", offsetBytes=0x12, widthBits=32)]
        self.assertIn("OVERLAP", codes(check(blocks)))
        legal = [dict(name="STATUS", offsetBytes=0x10, widthBits=32),
                 dict(name="STATUS_ALIAS", offsetBytes=0x10, widthBits=32, aliasRef="STATUS")]
        self.assertNotIn("OVERLAP", codes(check(legal)))


class CsrD01(unittest.TestCase):
    def test_race_without_priority_is_undefined_not_a_guess(self):
        result = csr.sw_hw_race(1, True, True)
        self.assertEqual(result["status"], "undefined")
        self.assertIsNone(result["next"])

    def test_race_with_priority_is_resolved(self):
        self.assertEqual(csr.sw_hw_race(1, True, True, "hw_set")["status"], "resolved")
        self.assertEqual(csr.sw_hw_race(1, True, True, "sw_clear")["status"], "resolved")

    def test_no_race_needs_no_priority(self):
        for old, clear, set_ in itertools.product((0, 1), repeat=3):
            if clear and set_:
                continue
            result = csr.sw_hw_race(old, clear, set_)
            self.assertEqual((result["status"], result["next"]), ("resolved", ref_race(old, clear, set_, None)))


class CsrD02(unittest.TestCase):
    def test_hw_set_priority_truth_table(self):
        for old, clear, set_ in itertools.product((0, 1), repeat=3):
            with self.subTest(old=old, clear=clear, set=set_):
                self.assertEqual(csr.sw_hw_race(old, bool(clear), bool(set_), "hw_set")["next"], ref_race(old, clear, set_, "hw_set"))

    def test_spec_example_old1_clear1_set1_is_1(self):
        self.assertEqual(csr.sw_hw_race(1, True, True, "hw_set")["next"], 1)

    def test_the_opposite_priority_gives_a_different_answer(self):
        self.assertEqual(csr.sw_hw_race(1, True, True, "sw_clear")["next"], 0)


class CsrD03(unittest.TestCase):
    STATUS = [field("A", 0, 0, "W1C", 1), field("B", 8, 8, "W1C", 1), field("C", 16, 16, "W1C", 1), field("D", 24, 24, "W1C", 1)]

    def test_every_byte_enable_pattern_clears_only_enabled_lanes(self):
        old = data = 0x01010101
        for be in range(16):
            rows = {r["name"]: r for r in csr.sw_write(32, self.STATUS, old, data, be)}
            for lane, name in enumerate("ABCD"):
                with self.subTest(byte_enable=be, field=name):
                    self.assertEqual(rows[name]["next"], 0 if be >> lane & 1 else 1)

    def test_write_with_no_lane_enabled_changes_nothing(self):
        rows = csr.sw_write(32, self.STATUS, 0x01010101, 0xFFFFFFFF, 0)
        self.assertEqual([r["next"] for r in rows], [1, 1, 1, 1])

    def test_status_bit0_is_kept_when_only_lane1_is_enabled(self):
        status = [field("IRQ_PENDING", 0, 0, "W1C", 0)]
        self.assertEqual(csr.sw_write(32, status, 1, 1, 0b0010)[0]["next"], 1)
        self.assertEqual(csr.sw_write(32, status, 1, 1, 0b0001)[0]["next"], 0)

    def test_w1c_writing_zero_keeps_the_bit_even_when_enabled(self):
        status = [field("IRQ_PENDING", 0, 0, "W1C", 0)]
        self.assertEqual(csr.sw_write(32, status, 1, 0, 0b0001)[0]["next"], 1)


class CsrD04(unittest.TestCase):
    def test_unknown_reset_is_reported_and_zero_is_not(self):
        unknown = [dict(name="MODE", lsb=0, msb=3, access="RW")]
        self.assertIn("RESET_UNKNOWN", codes(csr.check_register(8, unknown)))
        self.assertNotIn("RESET_UNKNOWN", codes(csr.check_register(8, [field("MODE", 0, 3, reset=0)])))

    def test_explicit_none_is_unknown_too(self):
        self.assertIn("RESET_UNKNOWN", codes(csr.check_register(8, [dict(field("MODE", 0, 3), reset=None)])))

    def test_reset_wider_than_the_field_is_rejected(self):
        self.assertNotIn("RESET_OUT_OF_RANGE", codes(csr.check_register(8, [field("MODE", 0, 3, reset=15)])))
        self.assertIn("RESET_OUT_OF_RANGE", codes(csr.check_register(8, [field("MODE", 0, 3, reset=16)])))


class CsrD05(unittest.TestCase):
    def test_declared_alias_versus_accidental_overlap(self):
        declared = csr.check_register(8, [field("CTRL", 0, 3), field("CTRL_ALIAS", 0, 3, aliasOf="CTRL")])
        accident = csr.check_register(8, [field("CTRL", 0, 3), field("OTHER", 0, 3)])
        self.assertIn("DECLARED_ALIAS", codes(declared))
        self.assertNotIn("OVERLAP", codes(declared))
        self.assertIn("OVERLAP", codes(accident))
        self.assertNotIn("DECLARED_ALIAS", codes(accident))

    def test_alias_that_points_nowhere_or_covers_a_different_range_is_flagged(self):
        self.assertIn("ALIAS_TARGET_MISSING", codes(csr.check_register(8, [field("X", 0, 3, aliasOf="NOPE")])))
        self.assertIn("ALIAS_RANGE_MISMATCH", codes(csr.check_register(8, [field("A", 0, 3), field("B", 0, 7, aliasOf="A")])))


class CsrAt05FieldEvidence(unittest.TestCase):
    def test_field_evidence_keeps_its_own_source_range(self):
        from sael.core.register_map_view import build_register_map_view
        reg = dict(id="R", name="CTRL", offsetBytes=0, widthBits=8, count=1,
                   links={"rtl": ["REG-RTL"]}, fields=[dict(name="EN", lsb=0, msb=0,
                   links={"rtl": [{"artifactRef": "FIELD-RTL", "startLine": 52, "endLine": 54}]})])
        view = build_register_map_view(dict(baseBytes=0, registers=[reg]))
        links = view["registers"]["R"]["fields"][0]["links"]
        self.assertEqual(links["rtl"]["targets"], [dict(artifactRef="FIELD-RTL", startLine=52, endLine=54)])
        self.assertEqual(links["spec"]["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
