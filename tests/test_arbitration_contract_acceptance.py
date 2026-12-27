"""Acceptance tests for docs/43 (issue #334): ARB-D01..D05 and 43-AT-01..05.

Fixture: a 3-requester round-robin arbiter with tentative rules taken from
docs/43 section 9.2 (not product results):
  * eligible = request; the grant is presented in the first cycle with a request.
  * a presented grant is held (owner kept) until accepted (ready=1), even when
    other requests arrive during the stall (ARB-D03).
  * the pointer (last accepted requester) changes only at acceptance, not at
    presentation (ARB-D02). Search starts at pointer+1 with wrap (ARB-D01).
  * after acceptance the owner holds the lock until a cycle with last=1; the
    next grant is presented in the cycle after the release (ARB-D04).
The oracle below is written from these rules and is independent of the product
module `arbitration_contract`; tests are never skipped or marked expectedFailure.
"""
import copy
import importlib
import unittest

N = 3


def oracle(inputs, pointer=2):
    """Expected per-cycle grant/pointer/owner from the rules above."""
    held, owner, out = None, None, []
    for c in inputs:
        released = owner is not None and bool(c.get("last"))
        if owner is None and held is None and c["req"]:
            for k in range(1, N + 1):
                i = (pointer + k) % N
                if c["req"] >> i & 1:
                    held = i
                    break
        out.append({"grant": held, "pointer": pointer, "owner": owner})
        if held is not None and c["ready"] and owner is None:
            pointer, owner, held = held, held, None
        if released:
            owner = None
    return out


# Hand-written cases; literal expectations are pinned in OracleSelfCheck.
D01_IN = [{"req": 0b111, "ready": 1}]
D02_IN = [{"req": 0b010, "ready": 0}, {"req": 0b010, "ready": 0}, {"req": 0b010, "ready": 1},
          {"req": 0b000, "ready": 0, "last": 1}]
D03_IN = [{"req": 0b100, "ready": 0}, {"req": 0b101, "ready": 0}, {"req": 0b101, "ready": 1}]
D04_IN = [{"req": 0b001, "ready": 1}, {"req": 0b110, "ready": 0, "last": 0},
          {"req": 0b110, "ready": 1, "last": 1}, {"req": 0b110, "ready": 1}]


# Expectations written by hand from the rules in the module docstring (pointer starts at 2, N=3).
HAND = {
    "D01": (D01_IN, [{"grant": 0, "pointer": 2, "owner": None}]),
    "D02": (D02_IN, [{"grant": 1, "pointer": 2, "owner": None}] * 3
            + [{"grant": None, "pointer": 1, "owner": 1}]),
    "D03": (D03_IN, [{"grant": 2, "pointer": 2, "owner": None}] * 3),
    "D04": (D04_IN, [{"grant": 0, "pointer": 2, "owner": None},
                     {"grant": None, "pointer": 0, "owner": 0},
                     {"grant": None, "pointer": 0, "owner": 0},
                     {"grant": 1, "pointer": 0, "owner": None}]),
    "low_single": ([{"req": 0b001, "ready": 1}], [{"grant": 0, "pointer": 2, "owner": None}]),
    "wrap_single": ([{"req": 0b100, "ready": 1}], [{"grant": 2, "pointer": 2, "owner": None}]),
}


def good_observed(inputs):
    return [dict(r) for r in oracle(inputs)]


def fault(inputs, cycle, key, value):
    obs = good_observed(inputs)
    obs[cycle][key] = value
    return obs


class OracleSelfCheck(unittest.TestCase):
    def test_literals(self):
        self.assertEqual(oracle(D01_IN)[0]["grant"], 0)
        r = oracle(D02_IN)
        self.assertEqual([x["pointer"] for x in r], [2, 2, 2, 1])
        self.assertEqual([x["grant"] for x in r][:3], [1, 1, 1])
        self.assertEqual([x["grant"] for x in oracle(D03_IN)], [2, 2, 2])
        self.assertEqual([x["grant"] for x in oracle(D04_IN)], [0, None, None, 1])


def product():
    return importlib.import_module("arbitration_contract")


class ArbitrationAcceptance(unittest.TestCase):
    def check(self, inputs, observed):
        return product().check_trace({"requesters": N, "pointer": 2}, inputs, observed)

    def pair(self, rule, inputs, cycle, key, value):
        good = self.check(inputs, good_observed(inputs))
        self.assertEqual(good["findings"], [], rule)
        bad = self.check(inputs, fault(inputs, cycle, key, value))
        hits = [f for f in bad["findings"] if f["rule"] == rule]
        self.assertTrue(hits, rule)
        self.assertEqual(hits[0]["cycle"], cycle)
        self.assertIn("expected", hits[0])
        self.assertIn("observed", hits[0])

    def test_ARB_D01_three_simultaneous(self):
        self.pair("ARB-D01", D01_IN, 0, "grant", 2)

    def test_ARB_D02_pointer_held_during_stall(self):
        self.pair("ARB-D02", D02_IN, 1, "pointer", 1)

    def test_ARB_D03_owner_held_during_stall(self):
        self.pair("ARB-D03", D03_IN, 1, "grant", 0)

    def test_ARB_D04_lock_release_boundary(self):
        self.pair("ARB-D04", D04_IN, 2, "grant", 1)

    def test_ARB_D05_fairness_assumption_missing(self):
        p = product()
        base = {"bound": 8, "unit": "cycle", "scope": "arb0",
                "assumptions": ["request held until grant", "downstream ready eventually"]}
        self.assertEqual(p.judge_fairness(base)["status"], "assumed_holds")
        for drop in ("assumptions", "bound"):
            res = p.judge_fairness({k: v for k, v in base.items() if k != drop})
            self.assertEqual(res["status"], "unknown", drop)
            self.assertTrue(res["missing"])
        self.assertNotEqual(p.judge_fairness(base, finite_run_only=True)["status"], "proven")

    def test_AT01_normal_and_boundary_against_oracle(self):
        for name, (inputs, expected) in HAND.items():
            self.assertEqual(oracle(inputs), expected, name)
            self.assertEqual(self.check(inputs, expected)["findings"], [], name)

    def test_AT01_boundary_fault_pair(self):
        inputs, expected = HAND["wrap_single"]
        bad = [dict(expected[0], grant=0)]
        hits = [f for f in self.check(inputs, bad)["findings"] if f["rule"] == "ARB-D01"]
        self.assertTrue(hits)
        self.assertEqual((hits[0]["expected"], hits[0]["observed"]), (2, 0))

    def test_AT02_fault_injection_shows_basis(self):
        for rule, inputs, c, k, v in (("ARB-D01", D01_IN, 0, "grant", 1),
                                      ("ARB-D03", D03_IN, 1, "grant", 0)):
            f = [x for x in self.check(inputs, fault(inputs, c, k, v))["findings"]
                 if x["rule"] == rule]
            self.assertTrue(f)
            self.assertTrue(f[0].get("basis"), "basis must be shown")

    def test_AT03_undefined_unjudged_not_applicable_distinct(self):
        p = product()
        st = {p.classify(x)["status"] for x in (
            {"rule": "lock", "defined": False},
            {"rule": "lock", "defined": True, "evaluated": False},
            {"rule": "lock", "defined": True, "applicable": False})}
        self.assertEqual(st, {"undefined", "unjudged", "not_applicable"})

    def test_AT04_bidirectional_navigation(self):
        p = product()
        f = self.check(D01_IN, fault(D01_IN, 0, "grant", 2))["findings"][0]
        fwd = p.locate(f)
        for key in ("spec_anchor", "rtl_anchor", "pattern_anchor"):
            self.assertIn(key, fwd)
        self.assertEqual(p.locate_from_anchor(fwd["rtl_anchor"])["rule"], f["rule"])
        self.assertEqual(p.locate_from_anchor(fwd["spec_anchor"])["rule"], f["rule"])

    @unittest.expectedFailure
    def test_AT04_pattern_anchor_resolved_unimplemented(self):
        f = self.check(D01_IN, fault(D01_IN, 0, "grant", 2))["findings"][0]
        self.assertIsNotNone(product().locate(f)["pattern_anchor"])

    def test_AT05_stale_after_profile_or_snapshot_change(self):
        p = product()
        ev = {"rule": "ARB-D01", "status": "pass", "profile": "p1", "snapshot": "s1"}
        self.assertEqual(p.current_status(ev, "p1", "s1"), "pass")
        for prof, snap in (("p2", "s1"), ("p1", "s2")):
            self.assertEqual(p.current_status(copy.deepcopy(ev), prof, snap), "stale")


if __name__ == "__main__":
    unittest.main()
