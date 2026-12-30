"""EXT-119 (#235): HW/FW register access consistency on fixed fixtures (docs/hw-fw-consistency-contract.md §8)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import hwfw_consistency as hf

STATUS = dict(name="STATUS", address=0x10,
              fields=[dict(name="IRQ_PENDING", lsb=0, msb=0, access="W1C", reset=0)])


def fw(**changes):
    reg = dict(STATUS, fields=[dict(STATUS["fields"][0])])
    for key, value in changes.items():
        if key == "address":
            reg[key] = value
        else:
            reg["fields"][0][key] = value
    return [reg]


def status(findings, kind):
    return [f["status"] for f in findings if f["kind"] == kind]


class HwFw(unittest.TestCase):
    def test_w1c_bus_conditions_and_bit_intent(self):
        fields = [dict(name="F", lsb=0, msb=15, access="W1C", sourceRefs=["HW-F"])]
        def check(**changes):
            args = dict(old=0x103, data=0x103, intended_mask=1, width_bits=16,
                        byte_enable=1, accepted=True, hw_set_mask=0)
            args.update(changes)
            return hf.w1c_rmw_conditions(fields, **args)[0]
        self.assertEqual(check()["observed"], 2)
        self.assertEqual(check()["hwRefs"], ["HW-F"])
        self.assertEqual(check(byte_enable=0)["status"], "match_scoped")
        self.assertEqual(check(accepted=False)["status"], "match_scoped")
        self.assertEqual(check(accepted=None)["status"], "unknown")
        self.assertEqual(check(hw_set_mask=2)["status"], "unknown")
        self.assertEqual(check(hw_set_mask=2, set_priority="set")["status"], "match_scoped")
        with self.assertRaises(ValueError):
            check(byte_enable=4)

    def test_matching_declarations(self):
        findings = hf.compare_registers([STATUS], fw())
        self.assertEqual({f["status"] for f in findings}, {"match_scoped"})
        self.assertEqual({f["kind"] for f in findings}, {"address", "range", "access", "reset"})

    def test_address_mismatch(self):
        self.assertEqual(status(hf.compare_registers([STATUS], fw(address=0x14)), "address"), ["diff_candidate"])

    def test_w1c_declared_as_rw_in_fw(self):
        self.assertEqual(status(hf.compare_registers([STATUS], fw(access="RW")), "access"), ["diff_candidate"])

    def test_reset_mismatch(self):
        self.assertEqual(status(hf.compare_registers([STATUS], fw(reset=1)), "reset"), ["diff_candidate"])

    def test_missing_or_invalid_is_unknown_not_zero(self):
        self.assertEqual(status(hf.compare_registers([STATUS], fw(reset=None)), "reset"), ["unknown"])
        self.assertEqual(status(hf.compare_registers([STATUS], fw(access="W1X")), "access"), ["unknown"])
        self.assertEqual(status(hf.compare_registers([STATUS], fw(address="0x10")), "address"), ["unknown"])

    def test_one_sided_register_and_field_are_gaps(self):
        findings = hf.compare_registers([STATUS], [])
        self.assertEqual([(f["kind"], f["status"]) for f in findings], [("register", "gap_candidate")])
        extra = fw()
        extra[0]["fields"].append(dict(name="X", lsb=1, msb=1, access="RW", reset=0))
        self.assertEqual(status(hf.compare_registers([STATUS], extra), "field"), ["gap_candidate"])

    def test_two_bit_w1c_rmw_clears_unintended_bit(self):
        fields = [dict(name="A", lsb=0, msb=0, access="W1C"), dict(name="B", lsb=1, msb=1, access="W1C")]
        found = hf.w1c_rmw_hazards(fields, old=3, data=3, intended={"A"})
        self.assertEqual([f["ref"] for f in found], ["B"])
        self.assertEqual(hf.w1c_rmw_hazards(fields, old=3, data=1, intended={"A"}), [])
        self.assertEqual(hf.w1c_rmw_hazards(fields, old=1, data=3, intended={"A"}), [])


if __name__ == "__main__":
    unittest.main()

class EvidenceIsolationTest(unittest.TestCase):
    def test_comparison_retains_both_sides_without_mutating_evidence(self):
        import copy
        hw = [copy.deepcopy(STATUS)]
        sw = fw(address=0x14, access="RW", reset=1)
        hw[0]["sourceRefs"] = ["hw#L1"]
        sw[0]["sourceRefs"] = ["fw#L2"]
        findings = hf.compare_registers(hw, sw)
        sw[0]["sourceRefs"].append("later")
        address = next(f for f in findings if f["kind"] == "address")
        self.assertEqual((address["hwRefs"], address["fwRefs"]), (["hw#L1"], ["fw#L2"]))
        self.assertEqual({f["kind"] for f in findings if f["status"] == "diff_candidate"},
                         {"address", "access", "reset"})
