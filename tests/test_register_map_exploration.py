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
    def test_disabled_and_read_only_bits_are_non_target(self):
        reg = dict(width=16, fields=[dict(name="A", lsb=0, msb=3, access="RW"),
                                    dict(name="RO", lsb=4, msb=7, access="RO"),
                                    dict(name="B", lsb=8, msb=11, access="RW")])
        result = rme.explore(reg, explored("byte_enable", old=0xffff, data=0, byteEnable=1))
        self.assertEqual(result["cases"][0]["expectations"]["nonTargetBits"]["value"],
                         dict(mask=0xfff0, value=0xfff0))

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


class NoRuleAxesAndRegistration(unittest.TestCase):
    def test_every_no_rule_axis_stays_unknown_and_is_declared(self):
        self.assertEqual(set(rme.NO_RULE_AXES),
                         {"hit_miss", "alignment", "permission", "lock_write", "shadow_commit_reset", "read_hw_update"})
        for axis in rme.NO_RULE_AXES:
            r = rme.explore(REG, explored(axis, old=1, data=2, address=0x3, locked=True, shadowPending=True))
            self.assertEqual(r["axes"][axis]["derivation"], "none")
            for key in rme.EXPECTATIONS:
                self.assertEqual(r["cases"][0]["expectations"][key]["value"], "unknown", (axis, key))
            self.assertFalse(r["cases"][0]["behaviorVerified"])
        self.assertEqual(rme.explore(REG, {})["axes"]["byte_enable"]["derivation"], "csr_model")

    def test_boundary_lock_write_and_shadow_commit_reset_use_only_anchored_values(self):
        for axis in ("lock_write", "shadow_commit_reset", "read_hw_update", "alignment", "hit_miss"):
            given = dict(fieldUpdate=dict(value=dict(A=1)), nonTargetBits=dict(value=0, anchorRefs=["ANC-9"]))
            r = rme.explore(REG, explored(axis, expected=given))
            e = r["cases"][0]["expectations"]
            self.assertEqual(e["fieldUpdate"]["value"], "unknown")
            self.assertEqual(e["nonTargetBits"]["value"], 0)
            self.assertEqual(e["nonTargetBits"]["basis"], ["ANC-9"])
            self.assertEqual(e["response"]["value"], "unknown")

    def test_registration_and_obligation_mapping(self):
        from types import SimpleNamespace
        from interaction_cases import register_csr_candidates
        from coverage_report import map_csr_candidates
        decl = dict(explored("lock_write"), alignment=dict(status="not_applicable", reason="byte bus", anchorRefs=["A"]))
        r = rme.explore(REG, decl, {"lock_write": ["OB1", "OB-X"]}, "p", "v1")
        reg = register_csr_candidates(r, "p", "v1")
        self.assertEqual(reg["rejected"], [])
        self.assertEqual(len(reg["registered"]), len(rme.AXES))
        by = {c["id"]: c for c in reg["registered"]}
        self.assertEqual(by["CSR-lock_write-1"]["unknownChannels"], ["fieldUpdate", "nonTargetBits", "response"])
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
        r = rme.explore(REG, explored("lock_write"), None, "p", "v1")
        for args, reason in ((("other", "v1"), "profile_mismatch"), (("p", "v2"), "version_mismatch")):
            out = register_csr_candidates(r, *args)
            self.assertEqual(out["registered"], [])
            self.assertEqual(out["rejected"][0]["reason"], reason)
        self.assertEqual(register_csr_candidates(rme.explore(REG, {}), "p")["rejected"][0]["reason"], "profile_mismatch")
        self.assertEqual(register_csr_candidates(r, "p")["rejected"], [])


if __name__ == "__main__":
    unittest.main()
