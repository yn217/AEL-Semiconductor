"""EXT-102 (#219): design-rule checks, INTENT cases of tests/contracts/design-intent-rule-cases.json. Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import design_rule_check as drc

B = lambda v: dict(type="Bool", value=v)
OBS = dict(domainRef="clk", event="cycle", cycleOffset=0, phase="sampled")
KEY = ("clk", 0, "sampled")


def rule(**kw):
    base = dict(id="R1", revision=1, decisionRef="D1", profileId="p", componentRef="fifo", instancePath=None,
                kind="forbid_event", scope={}, condition="full && rst_n", predicate="wr_accept", observation=OBS,
                severity="error")
    base.update(kw)
    return base


def decision(**kw):
    base = dict(id="D1", profileId="p", componentRef="fifo", instancePath=None, selectedAlternativeId=None,
                alternatives=[dict(id="A", disposition="deferred", tradeoffs=""),
                              dict(id="B", disposition="rejected", tradeoffs="area")], supersedesRef=None)
    base.update(kw)
    return base


def obs(**v):
    return {KEY: {k: B(x) for k, x in v.items()}}


class Rules(unittest.TestCase):
    def test_typed_dependency_traversal_and_register_boundary(self):
        scope = {"from": "a", "to": "c", "dependencyKind": "data", "traversal": "transitive",
                 "crossRegister": False, "sliceRef": "fifo"}
        candidate = rule(kind="forbid_dependency", condition="", observation=None, scope=scope)
        graph = dict(sliceRef="fifo", complete=True, edges=[
            {"from": "a", "to": "b", "kind": "data", "registerBoundary": False},
            {"from": "b", "to": "c", "kind": "data", "registerBoundary": True}])
        self.assertEqual(drc.evaluate_rule(candidate, graph=graph)["status"], "pass")
        scope["crossRegister"] = True
        result = drc.evaluate_rule(candidate, graph=graph)
        self.assertEqual((result["status"], result["witnessPath"]), ("fail", ["a", "b", "c"]))
        scope["traversal"] = "direct"
        self.assertEqual(drc.evaluate_rule(candidate, graph=graph)["status"], "pass")
        graph["sliceRef"] = "other"
        self.assertEqual(drc.evaluate_rule(candidate, graph=graph)["status"], "unknown")

    def test_decision_structure(self):  # INTENT-1,2,3
        self.assertEqual(drc.validate_decision(decision()), [])
        two = [dict(id="A", disposition="selected"), dict(id="B", disposition="selected")]
        self.assertIn("MULTIPLE_SELECTED", drc.validate_decision(decision(alternatives=two, selectedAlternativeId="A")))
        no_reason = [dict(id="B", disposition="rejected", tradeoffs=" ")]
        self.assertIn("REJECTED_WITHOUT_REASON", drc.validate_decision(decision(alternatives=no_reason)))

    def test_forbid_event_pass_fail_separate_from_invariant(self):  # INTENT-11,12
        ok = drc.evaluate_rule(rule(), obs(full=True, rst_n=True, wr_accept=False))
        self.assertEqual(ok["status"], "pass")
        bad = drc.evaluate_rule(rule(), obs(full=True, rst_n=True, wr_accept=True))
        self.assertEqual((bad["status"], bad["diagnostics"][0]["code"]), ("fail", "prohibition_violation"))
        inv = drc.evaluate_rule(rule(kind="invariant", predicate="!wr_accept"), obs(full=True, rst_n=True, wr_accept=True))
        self.assertEqual((inv["status"], inv["diagnostics"][0]["code"]), ("fail", "invariant_violation"))

    def test_not_applicable_unknown_not_run(self):  # INTENT-9,10
        self.assertEqual(drc.evaluate_rule(rule(), obs(full=False, rst_n=True, wr_accept=True))["status"], "not_applicable")
        self.assertEqual(drc.evaluate_rule(rule(), obs(rst_n=True, wr_accept=True))["status"], "unknown")
        self.assertEqual(drc.evaluate_rule(rule())["status"], "not_run")

    def test_condition_precedes_both_rule_categories(self):
        # Fixed candidate vectors. A violating predicate must not turn an
        # inapplicable or unresolved condition into a rule failure.
        for kind, predicate, diagnostic in (
                ("forbid_event", "wr_accept", "prohibition_violation"),
                ("invariant", "!wr_accept", "invariant_violation")):
            candidate = rule(kind=kind, predicate=predicate)
            before = drc.digest(candidate)
            with self.subTest(kind=kind):
                inactive = drc.evaluate_rule(candidate, obs(full=False, rst_n=True, wr_accept=True))
                unresolved = drc.evaluate_rule(candidate, obs(rst_n=True, wr_accept=True))
                violation = drc.evaluate_rule(candidate, obs(full=True, rst_n=True, wr_accept=True))
                normal = drc.evaluate_rule(candidate, obs(full=True, rst_n=True, wr_accept=False))
                self.assertEqual(inactive["status"], "not_applicable")
                self.assertEqual(inactive["diagnostics"], [])
                self.assertEqual(unresolved["status"], "unknown")
                self.assertEqual(unresolved["diagnostics"][0]["code"], "CONDITION_UNKNOWN")
                self.assertEqual((violation["status"], violation["diagnostics"][0]["code"]),
                                 ("fail", diagnostic))
                self.assertEqual((normal["status"], normal["provenAllStates"]), ("pass", False))
                self.assertEqual(drc.digest(candidate), before)

    def test_finite_trace_pass_is_not_proof(self):  # INTENT-16
        res = drc.evaluate_rule(rule(), obs(full=True, rst_n=True, wr_accept=False))
        self.assertEqual((res["scope"], res["provenAllStates"]), ("observed_only", False))

    def test_natural_language_not_evaluated(self):  # INTENT-19
        res = drc.evaluate_rule(rule(predicate="the write must be ignored when full"), obs(full=True, rst_n=True))
        self.assertEqual(res["status"], "unknown")
        self.assertEqual(res["diagnostics"][0]["code"], "NOT_EVALUABLE")

    def test_domain_mismatch_and_environment(self):  # INTENT-20
        self.assertEqual(drc.evaluate_rule(rule(), obs(full=True), environment_ok="false")["status"], "unknown")
        self.assertEqual(drc.evaluate_rule(rule(kind="forbid_dependency", scope={}),
                                           graph={"complete": True, "edges": []})["status"], "unknown")
        other = {("clk_b", 0, "sampled"): {"full": B(True)}}
        self.assertEqual(drc.evaluate_rule(rule(), other)["diagnostics"][0]["code"], "DOMAIN_MISMATCH")
        env = drc.evaluate_rule(rule(), obs(full=True, rst_n=True, wr_accept=True), environment_ok=False)
        self.assertEqual(env["diagnostics"][0]["code"], "ENVIRONMENT_ASSUMPTION_VIOLATED")

    def test_dependency_graph(self):  # INTENT-13,14,15
        r = rule(kind="forbid_dependency", condition="", observation=None, scope={"from": "rd_en", "to": "wr_accept"})
        edges = [("rd_en", "x"), ("x", "wr_accept")]
        self.assertEqual(drc.evaluate_rule(r, graph=dict(complete=False, edges=edges))["status"], "fail")
        self.assertEqual(drc.evaluate_rule(r, graph=dict(complete=False, edges=[]))["status"], "unknown")
        self.assertEqual(drc.evaluate_rule(r, graph=dict(complete=True, edges=[]))["status"], "pass")
        self.assertEqual(drc.evaluate_rule(r)["status"], "not_run")

    def test_dependency_condition_and_invalid_graph(self):
        r = rule(kind="forbid_dependency", condition="full", observation=None,
                 scope={"from": "x", "to": "x"})
        graph = dict(complete=True, edges=[])
        self.assertEqual(drc.evaluate_rule(r, graph=graph)["status"], "unknown")
        self.assertEqual(drc.evaluate_rule(r, graph=graph, scope_bindings={"full": B(False)})["status"], "not_applicable")
        self.assertEqual(drc.evaluate_rule(r, graph=graph, scope_bindings={"full": B(True)})["status"], "pass")
        graph["edges"] = [("x", "y"), ("y", "x")]
        self.assertEqual(drc.evaluate_rule(r, graph=graph, scope_bindings={"full": B(True)})["status"], "fail")
        graph["edges"] = [None]
        self.assertEqual(drc.evaluate_rule(r, graph=graph, scope_bindings={"full": B(True)})["status"], "unknown")

    def test_stale_on_change(self):  # INTENT-6
        r = rule()
        res = drc.evaluate_rule(r, obs(full=True, rst_n=True, wr_accept=False))
        self.assertEqual(drc.current_status(res, r), "pass")
        self.assertEqual(drc.current_status(res, rule(revision=2, predicate="!rd_en")), "stale")

    def test_scope_and_structure_validation(self):  # INTENT-8
        self.assertEqual(drc.validate_rule(rule(), decision()), [])
        self.assertIn("SCOPE_MISMATCH", drc.validate_rule(rule(componentRef="other"), decision()))
        self.assertIn("BAD_OBSERVATION", drc.validate_rule(rule(observation=None), decision()))
        self.assertIn("BAD_OBSERVATION", drc.validate_rule(rule(observation=dict(OBS, cycleOffset="0")), decision()))

    def test_supersedes_cycle(self):  # INTENT-7
        self.assertFalse(drc.supersedes_cycle([dict(id="A", supersedesRef=None), dict(id="B", supersedesRef="A")]))
        self.assertTrue(drc.supersedes_cycle([dict(id="A", supersedesRef="B"), dict(id="B", supersedesRef="A")]))

    def test_approval_cannot_be_forged(self):  # INTENT-5
        r, d = rule(), decision()
        good = dict(state="approved", reviewerType="human", ruleDigest=drc.digest(r), decisionDigest=drc.digest(d))
        self.assertTrue(drc.approval_valid(r, d, good))
        self.assertFalse(drc.approval_valid(r, d, dict(good, reviewerType="ai")))
        self.assertFalse(drc.approval_valid(rule(predicate="x"), d, good))
        self.assertFalse(drc.approval_valid(r, d, None))

    def test_conflicts_are_candidates(self):
        a, b = rule(id="R1"), rule(id="R2", kind="invariant")
        self.assertEqual(drc.rule_conflicts([a, b]), [dict(rules=["R1", "R2"], status="candidate")])


if __name__ == "__main__":
    unittest.main()
