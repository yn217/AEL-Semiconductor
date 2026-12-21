"""#302 / docs/37 §8.3: register-map combination exploration on small fixtures. Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import register_map_exploration as rme

REG = dict(width=16, fields=[
    dict(name="A", lsb=0, msb=3, access="RW", reset=0),
    dict(name="F", lsb=4, msb=4, access="W1C", reset=0)])


def explored(axis, **case):
    return {axis: dict(status="explored", cases=[case])}


class Exploration(unittest.TestCase):
    def test_default_is_unexplored_and_not_applicable_needs_reason(self):
        r = rme.explore(REG, {})
        self.assertEqual(set(r["unexplored"]), set(rme.AXES))
        with self.assertRaises(ValueError):
            rme.explore(REG, {"alignment": dict(status="not_applicable")})
        r = rme.explore(REG, {"alignment": dict(status="not_applicable", reason="byte bus", anchorRefs=["ANC-1"])})
        self.assertEqual(r["axes"]["alignment"]["status"], "not_applicable")
        self.assertNotIn("alignment", r["unexplored"])

    def test_byte_enable_separates_three_expectations(self):
        r = rme.explore(REG, explored("byte_enable", old=0xFFFF, data=0, byteEnable=1, anchorRefs=["ANC-2"]))
        e = r["cases"][0]["expectations"]
        self.assertEqual(e["fieldUpdate"]["value"], {"A": 0, "F": 1})   # W1C with data 0 keeps the bit
        self.assertEqual(e["nonTargetBits"]["value"], dict(mask=0xFFE0, value=0xFFE0))
        self.assertEqual(e["response"]["value"], "unknown")
        self.assertFalse(r["cases"][0]["behaviorVerified"])

    def test_race_without_priority_is_unknown(self):
        r = rme.explore(REG, explored("sw_clear_hw_set", old=1, swClear=1, hwSet=1))
        self.assertEqual(r["cases"][0]["expectations"]["fieldUpdate"]["value"], "unknown")
        r = rme.explore(REG, explored("sw_clear_hw_set", old=1, swClear=1, hwSet=1, priority="hw_set"))
        self.assertEqual(r["cases"][0]["expectations"]["fieldUpdate"]["value"], 1)

    def test_no_rule_axis_stays_unknown_and_unanchored_value_is_ignored(self):
        r = rme.explore(REG, explored("permission", expected=dict(response=dict(value="SLVERR"))))
        self.assertEqual(r["cases"][0]["expectations"]["response"]["value"], "unknown")
        given = dict(response=dict(value="SLVERR", anchorRefs=["ANC-3"]))
        r = rme.explore(REG, explored("permission", expected=given))
        self.assertEqual(r["cases"][0]["expectations"]["response"]["basis"], ["ANC-3"])

    def test_obligation_mapping_and_errors(self):
        d = explored("lock_write")
        r = rme.explore(REG, d, {"lock_write": ["OB-1"]})
        self.assertEqual(r["axes"]["lock_write"]["obligationRefs"], ["OB-1"])
        self.assertEqual(rme.explore(REG, d)["unmappedObligations"], ["lock_write"])
        for bad in (explored("nope"),
                    {"lock_write": dict(status="done")},
                    {"lock_write": dict(status="explored", cases=[])},
                    explored("byte_enable", old=1, data=70000),
                    explored("permission", expected=dict(bogus={}))):
            with self.assertRaises(ValueError):
                rme.explore(REG, bad)

    def test_unknown_access_yields_unknown_update(self):
        reg = dict(width=8, fields=[dict(name="X", lsb=0, msb=7, access="??", reset=0)])
        r = rme.explore(reg, explored("old_value", old=1, data=2))
        self.assertEqual(r["cases"][0]["expectations"]["fieldUpdate"]["value"], "unknown")


if __name__ == "__main__":
    unittest.main()
