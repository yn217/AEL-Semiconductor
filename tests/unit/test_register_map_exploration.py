"""#302 / docs/37 §8.3: register-map combination exploration on small fixtures. Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import register_map_exploration as rme

REG = dict(width=16, fields=[
    dict(name="A", lsb=0, msb=3, access="RW", reset=0),
    dict(name="F", lsb=4, msb=4, access="W1C", reset=0)])
SUPERSET = dict(old=1, data=2, address=0x3, size=4, access="read", locked=True, shadowPending=True, commit=False,
                reset=False, hwSet=0, swClear=0, byteEnable=1)


def explored(axis, **case):
    return {axis: dict(status="explored", cases=[case])}


class Exploration(unittest.TestCase):
    def test_array_hit_excludes_stride_gaps_and_unknown_layout(self):
        from sael.analysis.register_map_exploration import _hit
        register = dict(offsetBytes=16, width=16, count=2, strideBytes=4)
        self.assertTrue(_hit(register, 20))
        self.assertFalse(_hit(register, 18))
        self.assertFalse(_hit(register, 24))
        self.assertIsNone(_hit(dict(register, strideBytes=None), 20))

    def test_disabled_and_read_only_bits_are_non_target(self):
        reg = dict(width=16, fields=[dict(name="A", lsb=0, msb=3, access="RW"),
                                    dict(name="RO", lsb=4, msb=7, access="RO"),
                                    dict(name="B", lsb=8, msb=11, access="RW")])
        result = rme.explore(reg, explored("byte_enable", old=0xffff, data=0, byteEnable=1, anchorRefs=["ANC-1"]))
        case = result["cases"][0]
        self.assertEqual(case["expectations"]["nonTargetBits"]["value"], dict(mask=0x0ff0, value=0x0ff0))
        self.assertEqual(case["unownedMask"], 0xf000)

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
        self.assertEqual(e["nonTargetBits"]["value"], dict(mask=0, value=0))
        self.assertEqual(r["cases"][0]["unownedMask"], 0xFFE0)
        self.assertEqual(e["response"]["value"], "unknown")
        self.assertFalse(r["cases"][0]["behaviorVerified"])

    def test_derived_values_without_source_anchor_are_unknown(self):
        r = rme.explore(REG, explored("byte_enable", old=0xFFFF, data=0, byteEnable=1))
        e = r["cases"][0]["expectations"]
        for key in rme.EXPECTATIONS:
            self.assertEqual(e[key]["value"], "unknown", key)

    def test_race_needs_priority_and_its_own_anchor(self):
        r = rme.explore(REG, explored("sw_clear_hw_set", old=16, swClear=16, hwSet=16, anchorRefs=["ANC-4"]))
        self.assertEqual(r["cases"][0]["expectations"]["fieldUpdate"]["value"], "unknown")
        r = rme.explore(REG, explored("sw_clear_hw_set", old=16, swClear=16, hwSet=16, priority="hw_set",
                                      anchorRefs=["ANC-4"]))
        self.assertEqual(r["cases"][0]["expectations"]["fieldUpdate"]["value"], "unknown")
        r = rme.explore(REG, explored("sw_clear_hw_set", old=16, swClear=16, hwSet=16, priority="hw_set",
                                      anchorRefs=["ANC-4"], priorityAnchorRefs=["ANC-5"]))
        fu = r["cases"][0]["expectations"]["fieldUpdate"]
        self.assertEqual((fu["value"], fu["basis"]), ({"F": 1}, ["ANC-4", "ANC-5"]))

    def test_no_rule_axis_stays_unknown_and_unanchored_value_is_ignored(self):
        r = rme.explore(REG, explored("permission", address=0, access="read",
                                      expected=dict(response=dict(value="SLVERR"))))
        self.assertEqual(r["cases"][0]["expectations"]["response"]["value"], "unknown")
        given = dict(response=dict(value="SLVERR", anchorRefs=["ANC-3"]))
        r = rme.explore(REG, explored("permission", address=0, access="read", expected=given))
        self.assertEqual(r["cases"][0]["expectations"]["response"]["basis"], ["ANC-3"])

    def test_obligation_mapping_and_errors(self):
        d = explored("lock_write", locked=True, data=1)
        r = rme.explore(REG, d, {"lock_write": ["OB-1"]})
        self.assertEqual(r["axes"]["lock_write"]["obligationRefs"], ["OB-1"])
        self.assertEqual(rme.explore(REG, d)["unmappedObligations"], ["lock_write"])
        for bad in (explored("nope", locked=True, data=1),
                    {"lock_write": dict(status="done")},
                    {"lock_write": dict(status="explored", cases=[])},
                    explored("byte_enable", old=1, data=70000, byteEnable=1),
                    explored("permission", address=0, access="read", expected=dict(bogus={}))):
            with self.assertRaises(ValueError):
                rme.explore(REG, bad)

    def test_empty_or_partial_cases_are_rejected(self):
        partial = (("hit_miss", {}), ("sw_clear_hw_set", dict(old=1, swClear=1)),
                   ("byte_enable", dict(old=1, data=0)), ("read_hw_update", dict(old=0)))
        for axis, case in partial:
            with self.assertRaises(ValueError, msg=axis):
                rme.explore(REG, explored(axis, **case))
        with self.assertRaises(ValueError):
            rme.explore(REG, {"hit_miss": dict(status="explored", cases=[{}])})

    def test_expectation_without_value_is_rejected(self):
        with self.assertRaises(ValueError):
            rme.explore(REG, explored("permission", address=0, access="read",
                                      expected=dict(response=dict(anchorRefs=["ANC-1"]))))

    def test_unknown_access_yields_unknown_update(self):
        reg = dict(width=8, fields=[dict(name="X", lsb=0, msb=7, access="??", reset=0)])
        r = rme.explore(reg, explored("old_value", old=1, data=2, anchorRefs=["ANC-1"]))
        self.assertEqual(r["cases"][0]["expectations"]["fieldUpdate"]["value"], "unknown")


class InputChecks(unittest.TestCase):
    def test_wrong_type_or_out_of_range_inputs_are_rejected(self):
        bad = (("hit_miss", dict(address="zzz")), ("hit_miss", dict(address=-1)),
               ("hit_miss", dict(address=True)), ("alignment", dict(address=0, size=1.5)),
               ("old_value", dict(old=0x10000, data=0, byteEnable=1)),
               ("byte_enable", dict(old=1, data=0, byteEnable=4)),
               ("lock_write", dict(locked="yes", data=1)),
               ("shadow_commit_reset", dict(shadowPending=1, reset=0)),
               ("permission", dict(address=0, access=3)),
               ("sw_clear_hw_set", dict(old=1, swClear=1, hwSet=1, priority=1)))
        for axis, case in bad:
            with self.assertRaises(ValueError, msg=f"{axis} {case}"):
                rme.explore(REG, explored(axis, **case))

    def test_locked_or_unspecified_byte_enable_stays_unknown(self):
        locked = explored("old_value", old=0xFFFF, data=0, byteEnable=1, locked=True, anchorRefs=["ANC-1"])
        self.assertEqual(rme.explore(REG, locked)["cases"][0]["expectations"]["fieldUpdate"]["value"], "unknown")
        no_lanes = explored("old_value", old=0xFFFF, data=0, anchorRefs=["ANC-1"])
        self.assertEqual(rme.explore(REG, no_lanes)["cases"][0]["expectations"]["fieldUpdate"]["value"], "unknown")

    def test_unanchored_priority_and_lock_are_not_resolved(self):
        r = rme.explore(REG, explored("sw_clear_hw_set", old=1, swClear=1, hwSet=1, priority="hw_set",
                                      anchorRefs=["ANC-4"], locked=True, priorityAnchorRefs=["ANC-5"]))
        self.assertEqual(r["cases"][0]["expectations"]["fieldUpdate"]["value"], "unknown")


class NoRuleAxesAndRegistration(unittest.TestCase):
    def test_every_no_rule_axis_stays_unknown_and_is_declared(self):
        self.assertEqual(set(rme.NO_RULE_AXES),
                         {"hit_miss", "alignment", "permission", "lock_write", "shadow_commit_reset", "read_hw_update"})
        for axis in rme.NO_RULE_AXES:
            r = rme.explore(REG, explored(axis, expected=dict(), **SUPERSET))
            self.assertEqual(r["axes"][axis]["derivation"], "none")
            for key in rme.EXPECTATIONS:
                self.assertEqual(r["cases"][0]["expectations"][key]["value"], "unknown", (axis, key))
            self.assertFalse(r["cases"][0]["behaviorVerified"])
        self.assertEqual(rme.explore(REG, {})["axes"]["byte_enable"]["derivation"], "csr_model")

    def test_boundary_lock_write_and_shadow_commit_reset_use_only_anchored_values(self):
        for axis in ("lock_write", "shadow_commit_reset", "read_hw_update", "alignment", "hit_miss"):
            given = dict(fieldUpdate=dict(value=dict(A=1)), nonTargetBits=dict(value=0, anchorRefs=["ANC-9"]))
            r = rme.explore(REG, explored(axis, expected=given, **SUPERSET))
            e = r["cases"][0]["expectations"]
            self.assertEqual(e["fieldUpdate"]["value"], "unknown")
            self.assertEqual(e["nonTargetBits"]["value"], 0)
            self.assertEqual(e["nonTargetBits"]["basis"], ["ANC-9"])
            self.assertEqual(e["response"]["value"], "unknown")

    def test_registration_and_obligation_mapping(self):
        from types import SimpleNamespace
        from interaction_cases import register_csr_candidates
        from coverage_report import map_csr_candidates
        decl = dict(explored("lock_write", locked=True, data=1),
                    alignment=dict(status="not_applicable", reason="byte bus", anchorRefs=["A"]))
        r = rme.explore(REG, decl, {"lock_write": ["OB1", "OB-X"]}, "p", "v1")
        reg = register_csr_candidates(r, "p", "v1")
        self.assertEqual(reg["rejected"], [])
        self.assertEqual(len(reg["registered"]), len(rme.AXES))
        by = {c["id"]: c for c in reg["registered"]}
        self.assertEqual(by["CSR-lock_write-1"]["unknownChannels"], ["fieldUpdate", "nonTargetBits", "response"])
        self.assertEqual(by["CSR-lock_write-1"]["inputs"], dict(locked=True, data=1))
        self.assertEqual(by["CSR-hit_miss"]["explorationState"], "unexplored")
        self.assertEqual(by["CSR-alignment"]["explorationState"], "not_applicable")
        self.assertTrue(all(c["reviewState"] == "candidate" for c in by.values()))
        model = SimpleNamespace(profile="p", by_kind={"VerificationObligation": [dict(id="OB1", profileId="p"),
                                                                                 dict(id="OB2", profileId="p")]})
        res = map_csr_candidates(model, reg["registered"])
        self.assertEqual(res["mapped"], {"CSR-lock_write-1": ["OB1"]})
        self.assertEqual(res["danglingRefs"], {"CSR-lock_write-1": ["OB-X"]})
        self.assertIn("CSR-alignment", res["outOfScope"])
        self.assertIn("CSR-hit_miss", res["unmapped"])
        self.assertNotIn("CSR-alignment", res["unmapped"])
        self.assertEqual(res["obligationsWithoutCandidate"], ["OB2"])

    def test_profile_and_version_differences_are_rejected(self):
        from interaction_cases import register_csr_candidates
        r = rme.explore(REG, explored("lock_write", locked=True, data=1), None, "p", "v1")
        for args, reason in ((("other", "v1"), "profile_mismatch"), (("p", "v2"), "version_mismatch")):
            out = register_csr_candidates(r, *args)
            self.assertEqual(out["registered"], [])
            self.assertEqual(out["rejected"][0]["reason"], reason)
        self.assertEqual(register_csr_candidates(rme.explore(REG, {}), "p")["rejected"][0]["reason"], "profile_mismatch")
        self.assertEqual(register_csr_candidates(r, "p")["rejected"], [])


class GapFixes(unittest.TestCase):
    def test_race_on_non_w1c_bit_stays_unknown(self):
        reg = dict(width=8, fields=[dict(name="A", lsb=0, msb=3, access="RW", reset=0),
                                    dict(name="R", lsb=4, msb=4, access="RO", reset=0)])
        r = rme.explore(reg, explored("sw_clear_hw_set", old=16, swClear=16, hwSet=0, anchorRefs=["ANC-1"]))
        self.assertEqual(r["cases"][0]["expectations"]["fieldUpdate"]["value"], "unknown")
        r = rme.explore(REG, explored("sw_clear_hw_set", old=1, swClear=1, hwSet=0, anchorRefs=["ANC-1"]))
        self.assertEqual(r["cases"][0]["expectations"]["fieldUpdate"]["value"], "unknown")

    def test_single_w1c_bit_without_conflict_is_derived(self):
        r = rme.explore(REG, explored("sw_clear_hw_set", old=16, swClear=16, hwSet=0, anchorRefs=["ANC-1"]))
        fu = r["cases"][0]["expectations"]["fieldUpdate"]
        self.assertEqual((fu["value"], fu["basis"]), ({"F": 0}, ["ANC-1"]))

    def test_structural_overlap_blocks_derivation(self):
        reg = dict(width=8, fields=[dict(name="A", lsb=0, msb=3, access="RW", reset=0),
                                    dict(name="B", lsb=2, msb=5, access="RW", reset=0)])
        r = rme.explore(reg, explored("byte_enable", old=0, data=0xFF, byteEnable=1, anchorRefs=["ANC-1"]))
        e = r["cases"][0]["expectations"]
        self.assertEqual(e["fieldUpdate"]["value"], "unknown")
        self.assertEqual(e["nonTargetBits"]["value"], "unknown")

    def test_shadow_commit_and_reset_must_be_stated_booleans(self):
        for case in (dict(shadowPending=True, reset=False), dict(shadowPending=True, commit=True, reset=0),
                     dict(shadowPending=True, commit=1, reset=False)):
            with self.assertRaises(ValueError):
                rme.explore(REG, explored("shadow_commit_reset", **case))
        r = rme.explore(REG, explored("shadow_commit_reset", shadowPending=True, commit=True, reset=False))
        self.assertEqual(r["cases"][0]["expectations"]["response"]["value"], "unknown")

    def test_hit_miss_sides_come_from_offset_and_width(self):
        reg = dict(REG, offsetBytes=0x10)
        both = rme.explore(reg, {"hit_miss": dict(status="explored", cases=[dict(address=0x10), dict(address=0x20)])})
        self.assertEqual([c["inputs"]["hit"] for c in both["cases"]], [True, False])
        self.assertEqual(both["axes"]["hit_miss"]["missingSides"], [])
        hit_only = rme.explore(reg, {"hit_miss": dict(status="explored", cases=[dict(address=0x11)])})
        self.assertEqual(hit_only["axes"]["hit_miss"]["missingSides"], ["miss"])
        no_offset = rme.explore(REG, {"hit_miss": dict(status="explored", cases=[dict(address=0x10)])})
        self.assertNotIn("hit", no_offset["cases"][0]["inputs"])
        self.assertEqual(no_offset["axes"]["hit_miss"]["missingSides"], ["hit", "miss"])
        with self.assertRaises(ValueError):
            rme.explore(dict(REG, offsetBytes=-1), {"hit_miss": dict(status="explored", cases=[dict(address=0)])})


if __name__ == "__main__":
    unittest.main()
