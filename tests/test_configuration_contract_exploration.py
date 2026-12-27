from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from types import SimpleNamespace
import configuration_exploration as ce
from interaction_cases import register_configuration_candidates
from decision_table import configuration_candidate_rows
from coverage_report import map_configuration_candidates


def by(result, kind, subject):
    return next(c for c in result["candidates"] if c["kind"] == kind and c["subjectRef"] == subject)


DEPTH = dict(id="DEPTH", legalDomain=dict(min=1, max=16), defaultValue=8)


class ExplorationTests(unittest.TestCase):
    def test_missing_domain_and_partial_forbidden_bindings_do_not_prove_legality(self):
        r = ce.explore([dict(id="X", defaultValue=2)], [dict(id="C", forbidden=[{"OTHER": None}])])
        self.assertEqual(by(r, "default", "X")["legalStatus"], "unknown")

    def test_boundaries_default_and_non_pow2(self):
        r = ce.explore([DEPTH])
        self.assertEqual(by(r, "min", "DEPTH")["bindings"], {"DEPTH": 1})
        self.assertEqual(by(r, "max", "DEPTH")["bindings"], {"DEPTH": 16})
        self.assertEqual(by(r, "default", "DEPTH")["bindings"], {"DEPTH": 8})
        self.assertEqual(by(r, "non_power_of_two", "DEPTH")["bindings"], {"DEPTH": 3})
        self.assertEqual(by(r, "below_min", "DEPTH")["legalStatus"], "illegal")
        self.assertEqual(by(r, "above_max", "DEPTH")["bindings"], {"DEPTH": 17})
        self.assertEqual(by(r, "min", "DEPTH")["legalStatus"], "legal")

    def test_unbounded_or_missing_is_unknown_not_invented(self):
        r = ce.explore([dict(id="W", legalDomain={})])
        for kind in ("min", "max", "default", "non_power_of_two"):
            c = by(r, kind, "W")
            self.assertEqual((c["legalStatus"], c["explorationStatus"], c["bindings"]),
                             ("unknown", "undetermined", {}))
        self.assertEqual(by(r, "default", "W")["undeterminedReason"], "default_undefined")

    def test_no_non_pow2_in_domain(self):
        r = ce.explore([dict(id="P", legalDomain=dict(min=1, max=2), defaultValue=1)])
        self.assertEqual(by(r, "non_power_of_two", "P")["notApplicableReason"],
                         "no_non_power_of_two_in_domain")

    def test_unexplored_vs_not_applicable_vs_explored(self):
        r = ce.explore([DEPTH, dict(id="X", legalDomain={})], evaluated={"cfg:DEPTH:min"})
        self.assertEqual(by(r, "min", "DEPTH")["explorationStatus"], "explored")
        self.assertEqual(by(r, "max", "DEPTH")["explorationStatus"], "unexplored")
        self.assertEqual(by(r, "max", "X")["explorationStatus"], "undetermined")

    def test_enable_disable(self):
        r = ce.explore([dict(id="EN", typeRef="enable")])
        self.assertEqual(by(r, "enable", "EN")["bindings"], {"EN": 1})
        self.assertEqual(by(r, "disable", "EN")["bindings"], {"EN": 0})

    def test_dependency_and_cycle(self):
        w = dict(id="AW", legalDomain=dict(min=1, max=4), defaultValue=2, dependencyRefs=["DEPTH"])
        r = ce.explore([DEPTH, w])
        c = by(r, "dependency_max", "AW.DEPTH")
        self.assertEqual((c["bindings"], c["derivedParameterRefs"]), ({"DEPTH": 16}, ["AW"]))
        r = ce.explore([dict(id="A", dependencyRefs=["B"]), dict(id="B", dependencyRefs=["A"])])
        self.assertEqual(r["diagnostics"][0]["code"], "invalid_dependency")
        self.assertFalse([c for c in r["candidates"] if c["kind"].startswith("dependency")])
        with self.assertRaises(ValueError):
            ce.dependency_order([dict(id="A", dependencyRefs=["Z"])])

    def test_forbidden_combination_and_unevaluable_predicate(self):
        r = ce.explore([DEPTH], [dict(id="K1", forbidden=[{"DEPTH": 1, "AW": 4}])])
        self.assertEqual(by(r, "forbidden_combination", "K1.0")["legalStatus"], "illegal")
        r = ce.explore([DEPTH], [dict(id="K2", predicateRef="p")])
        self.assertEqual(by(r, "min", "DEPTH")["legalStatus"], "unknown")
        self.assertEqual(by(r, "below_min", "DEPTH")["legalStatus"], "illegal")

    def test_partial_forbidden_binding_is_unknown_and_conflicting_one_is_legal(self):
        aw = dict(id="AW", legalDomain=dict(min=1, max=4), defaultValue=4)
        r = ce.explore([DEPTH, aw], [dict(id="K", forbidden=[{"DEPTH": 1, "AW": 4}])])
        self.assertEqual(by(r, "min", "DEPTH")["legalStatus"], "unknown")
        self.assertEqual(by(r, "default", "AW")["legalStatus"], "unknown")
        self.assertEqual(by(r, "max", "DEPTH")["legalStatus"], "legal")

    def test_same_definition_instances(self):
        inst = [dict(id="u0", definitionRef="fifo", bindings={"DEPTH": 1}),
                dict(id="u1", definitionRef="fifo", bindings={"DEPTH": 3}),
                dict(id="s0", definitionRef="solo"),
                dict(id="d0", definitionRef="dup", bindings={"D": 1}),
                dict(id="d1", definitionRef="dup", bindings={"D": 1})]
        r = ce.explore([], instances=inst)
        c = by(r, "same_definition_instances", "fifo")
        self.assertEqual(c["explorationStatus"], "unexplored")
        self.assertEqual(c["instanceRefs"], ["u0", "u1"])
        self.assertEqual(by(r, "same_definition_instances", "solo")["notApplicableReason"], "single_instance")
        self.assertEqual(by(r, "same_definition_instances", "dup")["notApplicableReason"],
                         "identical_bindings")

    def test_obligation_mapping(self):
        obs = [dict(id="OB1", parameterRefs=["DEPTH"], candidateKinds=["min"]),
               dict(id="OB2", parameterRefs=["DEPTH"])]
        r = ce.explore([DEPTH], obligations=obs)
        self.assertEqual(by(r, "min", "DEPTH")["obligationRefs"], ["OB1", "OB2"])
        self.assertEqual(by(r, "max", "DEPTH")["obligationRefs"], ["OB2"])
        self.assertEqual(by(ce.explore([DEPTH]), "min", "DEPTH")["obligationStatus"], "unmapped")

    def test_duplicate_parameter_id(self):
        r = ce.explore([DEPTH, DEPTH])
        self.assertEqual(r["diagnostics"][0]["code"], "invalid_dependency")

    def test_normal_form_domain_and_default(self):
        p = dict(id="NF", type="UInt", legalDomain=dict(type="integerRange", minimum="1", maximum="16"),
                 defaultValue=dict(type="UInt", value=8))
        r = ce.explore([p])
        self.assertEqual(by(r, "min", "NF")["bindings"], {"NF": 1})
        self.assertEqual(by(r, "max", "NF")["bindings"], {"NF": 16})
        self.assertEqual(by(r, "default", "NF")["bindings"], {"NF": 8})
        self.assertEqual(by(r, "non_power_of_two", "NF")["bindings"], {"NF": 3})

    def test_normal_form_non_decimal_bound_is_undetermined(self):
        p = dict(id="NB", type="UInt", legalDomain=dict(type="integerRange", minimum="0x1", maximum="16"),
                 defaultValue=dict(type="UInt", value=8))
        r = ce.explore([p])
        self.assertEqual((by(r, "min", "NB")["explorationStatus"], by(r, "min", "NB")["legalStatus"]),
                         ("undetermined", "unknown"))
        self.assertEqual(by(r, "default", "NB")["bindings"], {})

    def test_derived_dependency_and_derived_override_are_unknown(self):
        w = dict(id="W", legalDomain=dict(min=1, max=2), defaultValue=1, derivedExpr="clog2(D)")
        d = dict(id="D", legalDomain=dict(min=1, max=16), defaultValue=8)
        e = dict(id="E", legalDomain=dict(min=1, max=16), defaultValue=8, dependencyRefs=["W"])
        r = ce.explore([d, w, e])
        self.assertEqual(by(r, "dependency_max", "E.W")["legalStatus"], "unknown")
        self.assertEqual(by(r, "dependency_max", "E.W")["explorationStatus"], "undetermined")
        self.assertEqual(by(r, "min", "W")["legalStatus"], "unknown")
        self.assertEqual(by(r, "below_min", "W")["legalStatus"], "unknown")

    def test_stale_when_snapshot_changes_and_explored_when_unchanged(self):
        r1 = ce.explore([DEPTH], profile="p", snapshot="S1")
        digests = {c["id"]: ce.candidate_digest(c) for c in r1["candidates"]}
        same = ce.explore([DEPTH], profile="p", snapshot="S1", evaluated=digests)
        self.assertEqual(by(same, "min", "DEPTH")["explorationStatus"], "explored")
        changed = ce.explore([DEPTH], profile="p", snapshot="S2", evaluated=digests)
        self.assertEqual(by(changed, "min", "DEPTH")["explorationStatus"], "stale")
        self.assertEqual(changed["summary"]["stale"], len(digests))

    def test_candidates_carry_instance_scope_anchor_and_approval_state(self):
        p = dict(DEPTH, instanceScope="u0", sourceAnchor="fifo.sv:12")
        c = by(ce.explore([p]), "min", "DEPTH")
        self.assertEqual((c["instanceScope"], c["sourceAnchor"], c["approvalState"]),
                         ("u0", "fifo.sv:12", "unapproved"))


class RegistrationTests(unittest.TestCase):
    def explore(self, **kw):
        return ce.explore([DEPTH, dict(id="X", legalDomain={})],
                          obligations=[dict(id="OB1", parameterRefs=["DEPTH"], candidateKinds=["min"])], **kw)

    def test_explore_carries_profile_and_snapshot_or_none(self):
        bound = self.explore(profile="p", snapshot="s1")["candidates"]
        self.assertEqual({(c["profileId"], c["snapshotId"]) for c in bound}, {("p", "s1")})
        unbound = self.explore()["candidates"]
        self.assertEqual({(c["profileId"], c["snapshotId"]) for c in unbound}, {(None, None)})

    def test_registration_to_33_35_keeps_status_and_obligations(self):
        cands = self.explore(profile="p", snapshot="s1")["candidates"]
        reg = register_configuration_candidates(cands, "p", "s1")
        self.assertEqual((len(reg["registered"]), reg["rejected"], reg["behaviorVerified"]), (len(cands), [], False))
        by_id = {r["id"]: r for r in reg["registered"]}
        self.assertEqual(by_id["cfg:DEPTH:min"]["obligationRefs"], ["OB1"])
        self.assertEqual(by_id["cfg:DEPTH:max"]["obligationRefs"], [])
        self.assertEqual(by_id["cfg:DEPTH:below_min"]["legalStatus"], "illegal")
        na = by_id["cfg:X:min"]
        self.assertEqual((na["explorationState"], na["legalStatus"], na["reason"]),
                         ("undetermined", "unknown", "unbounded_domain"))
        self.assertEqual({r["reviewState"] for r in reg["registered"]}, {"candidate"})
        self.assertEqual(by_id["cfg:DEPTH:min"]["explorationState"], "unexplored")

    def test_explore_to_decision_table_rows(self):
        cands = self.explore(profile="p", snapshot="s1")["candidates"]
        reg = register_configuration_candidates(cands, "p", "s1")["registered"]
        rows, regs = configuration_candidate_rows("T-CFG", "p", reg)
        expected = {c["id"] for c in reg if c["explorationState"] == "unexplored"}
        self.assertEqual(set(regs), expected)
        self.assertIn("cfg:DEPTH:min", regs)
        self.assertNotIn("cfg:X:min", regs)
        row = next(r for r in rows if r["candidateId"] == "cfg:DEPTH:min")
        self.assertEqual((row["legalStatus"], row["verified"], row["candidateValue"]), ("legal", False, None))
        self.assertEqual(len({r["id"] for r in rows}), len(rows))

    def test_explored_candidates_are_not_registered_as_rows(self):
        cands = self.explore(profile="p", snapshot="s1", evaluated={"cfg:DEPTH:min"})["candidates"]
        reg = register_configuration_candidates(cands, "p", "s1")["registered"]
        _, regs = configuration_candidate_rows("T-CFG", "p", reg)
        self.assertNotIn("cfg:DEPTH:min", regs)
        self.assertIn("cfg:DEPTH:max", regs)

    def test_registration_rejects_other_profile_version_and_duplicates(self):
        cands = self.explore(profile="p", snapshot="s1")["candidates"]
        self.assertEqual(len(register_configuration_candidates(cands, "q", "s1")["rejected"]), len(cands))
        self.assertEqual({r["reason"] for r in register_configuration_candidates(cands, "p", "s2")["rejected"]},
                         {"version_mismatch"})
        unbound = self.explore()["candidates"]
        self.assertEqual({r["reason"] for r in register_configuration_candidates(unbound, "p")["rejected"]},
                         {"profile_mismatch"})
        with self.assertRaises(ValueError):
            register_configuration_candidates(cands * 2, "p")

    def test_mapping_to_real_09_obligation_records(self):
        reg = register_configuration_candidates(self.explore(profile="p")["candidates"], "p")["registered"]
        model = SimpleNamespace(profile="p", by_kind={"VerificationObligation": [
            dict(id="OB1", profileId="p"), dict(id="OB-EXTRA", profileId="p")]})
        res = map_configuration_candidates(model, reg)
        self.assertEqual(res["mapped"], {"cfg:DEPTH:min": ["OB1"]})
        self.assertIn("cfg:DEPTH:max", res["unmapped"])
        self.assertNotIn("cfg:X:min", res["outOfScope"])
        self.assertIn("cfg:X:min", res["unmapped"])
        self.assertEqual(res["obligationsWithoutCandidate"], ["OB-EXTRA"])

    def test_mapping_dangling_when_obligation_missing_or_other_profile(self):
        reg = register_configuration_candidates(self.explore(profile="p")["candidates"], "p")["registered"]
        for records in ([], [dict(id="OB1", profileId="other")], [dict(id="OB1", profileId="p", lifecycle="deprecated")]):
            model = SimpleNamespace(profile="p", by_kind={"VerificationObligation": records})
            res = map_configuration_candidates(model, reg)
            self.assertEqual((res["mapped"], res["danglingRefs"]), ({}, {"cfg:DEPTH:min": ["OB1"]}))
            self.assertIn("cfg:DEPTH:min", res["unmapped"])


if __name__ == "__main__":
    unittest.main()
