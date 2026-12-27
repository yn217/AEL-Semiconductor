"""Fixed HW/FW access policy controls. No firmware is executed."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.core.hwfw_access_conditions import compare_access_conditions
from sael.core.hwfw_view import analyze_model


def fixture():
    hw = [dict(name="STATUS", address=16, fields=[], sourceRefs=["HW-A"],
               accessConditions=dict(kinds=["read", "write"], widthsBits=[32],
                                     alignmentBytes=4, allowedByteEnables=[1, 15],
                                     requiredConditions={"clockEnabled": True}))]
    accesses = [dict(id="FW-W", registerName="STATUS", kind="write", address=16,
                     widthBits=32, byteEnable=1, conditions={"clockEnabled": True},
                     sourceRefs=["FW-A"])]
    return hw, accesses


class AccessConditionsTest(unittest.TestCase):
    def test_matching_and_view_integration(self):
        hw, accesses = fixture()
        before = deepcopy((hw, accesses))
        findings = compare_access_conditions(hw, accesses)
        self.assertEqual({f["status"] for f in findings}, {"match_scoped"})
        self.assertTrue(all(f["hwRefs"] == ["HW-A"] and f["fwRefs"] == ["FW-A"] for f in findings))
        self.assertEqual((hw, accesses), before)
        view = analyze_model(dict(hw=hw, fw=deepcopy(hw), accesses=accesses))
        self.assertEqual(view[-len(findings):], findings)

    def test_mismatch_is_per_condition(self):
        hw, accesses = fixture()
        accesses[0].update(address=17, widthBits=8, byteEnable=3, kind="rmw",
                           conditions={"clockEnabled": False})
        found = compare_access_conditions(hw, accesses)
        self.assertEqual({f["kind"] for f in found if f["status"] == "diff_candidate"},
                         {"access_address", "access_kind", "access_width", "access_alignment",
                          "access_byte_enable", "access_condition"})

    def test_missing_policy_and_unresolved_access(self):
        hw, accesses = fixture()
        del hw[0]["accessConditions"]
        found = compare_access_conditions(hw, accesses)
        self.assertEqual([f["status"] for f in found], ["match_scoped"] + ["unknown"] * 5)
        accesses[0]["registerName"] = "OTHER"
        self.assertEqual(compare_access_conditions(hw, accesses)[0]["status"], "unknown")

    def test_read_does_not_assume_write_lanes(self):
        hw, accesses = fixture()
        accesses[0].update(kind="read", byteEnable=None)
        self.assertNotIn("access_byte_enable", {f["kind"] for f in compare_access_conditions(hw, accesses)})
        with self.assertRaises(ValueError):
            compare_access_conditions(hw, accesses * 2)


if __name__ == "__main__":
    unittest.main()
