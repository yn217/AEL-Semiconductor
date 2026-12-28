import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import regression_model as rm


def target(**kw):
    return dict(testRef="T1", profileId="P1", seed=1, compileDigest="c", runOptionsDigest="r", **kw)


def plan(**kw):
    base = dict(id="RP1", revision=1, snapshotId="S1", profileRefs=["P1"], testRefs=["T1"],
                seedPolicy={}, requiredTargets=[target()], runnerPolicy={})
    return {**base, **kw}


def attempt(**kw):
    base = dict(attemptId="A1", targetKey="K1", start="2026-01-01T00:00:00Z", executionStatus="queued", diagnostics=[])
    return {**base, **kw}


class PlanTest(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(rm.validate_plan(plan()), [])

    def test_missing_and_unknown(self):
        p = plan(); del p["snapshotId"]; p["extra"] = 1
        self.assertEqual(len(rm.validate_plan(p)), 2)

    def test_target_outside_plan_profile_or_test(self):
        self.assertTrue(rm.validate_plan(plan(requiredTargets=[dict(target(), profileId="P2")])))
        self.assertTrue(rm.validate_plan(plan(requiredTargets=[dict(target(), testRef="T9")])))

    def test_duplicate_target_and_seed_difference(self):
        self.assertTrue(rm.validate_plan(plan(requiredTargets=[target(), target()])))
        self.assertEqual(rm.validate_plan(plan(requiredTargets=[target(), dict(target(), seed=2)])), [])

    def test_boundaries(self):
        for bad in (dict(profileRefs=[]), dict(testRefs=["T1", "T1"]), dict(revision=True), dict(id=" "),
                    dict(requiredTargets=[dict(target(), seed=None)]), dict(runnerPolicy=3)):
            self.assertTrue(rm.validate_plan(plan(**bad)), bad)
        self.assertEqual(rm.validate_plan(plan(requiredTargets=[])), [])
        self.assertTrue(rm.validate_plan([]))


class AttemptTest(unittest.TestCase):
    def test_all_statuses(self):
        for s in rm.EXECUTION_STATUSES:
            self.assertEqual(rm.validate_attempts([attempt(executionStatus=s)]), [])
        self.assertTrue(rm.validate_attempts([attempt(executionStatus="passed")]))
        self.assertTrue(rm.validate_attempts([attempt(executionStatus="fail")]))

    def test_fields(self):
        self.assertTrue(rm.validate_attempts([attempt(end="2025-12-31T00:00:00Z")]))
        self.assertTrue(rm.validate_attempts([attempt(exitCode="0")]))
        self.assertTrue(rm.validate_attempts([attempt(start="bad")]))
        a = attempt(); del a["diagnostics"]
        self.assertTrue(rm.validate_attempts([a]))
        self.assertEqual(rm.validate_attempts([attempt(end="2026-01-01T00:00:00Z", exitCode=0, runId="R", manifestRef="m")]), [])

    def test_run_id_reuse_and_duplicates(self):
        errs = rm.validate_attempts([attempt(runId="R"), attempt(attemptId="A2", runId="R")])
        self.assertTrue(any("runId reused" in e for e in errs))
        self.assertTrue(any("duplicate attemptId" in e for e in rm.validate_attempts([attempt(), attempt()])))

    def test_retry_keeps_first_attempt_separate(self):
        first = attempt(runId="R1", executionStatus="completed")
        retry = attempt(attemptId="A2", retryOf="A1", runId="R2")
        self.assertEqual(rm.validate_attempts([first, retry]), [])

    def test_retry_errors(self):
        self.assertTrue(rm.validate_attempts([attempt(retryOf="A9")]))
        self.assertTrue(rm.validate_attempts([attempt(retryOf="A1")]))
        cyc = [attempt(retryOf="A2"), attempt(attemptId="A2", retryOf="A1")]
        self.assertTrue(any("cycle" in e for e in rm.validate_attempts(cyc)))
        other = [attempt(), attempt(attemptId="A2", retryOf="A1", targetKey="K2")]
        self.assertTrue(rm.validate_attempts(other))

    def test_unknown_target_key(self):
        self.assertTrue(rm.validate_attempts([attempt()], target_keys={"K2"}))
        self.assertEqual(rm.validate_attempts([attempt()], target_keys={"K1"}), [])


class VerdictTest(unittest.TestCase):
    def run_(self, *statuses, run_id="R"):
        return dict(runId=run_id, results=[dict(patternId="P", checkpointId=f"c{i}", status=s)
                                           for i, s in enumerate(statuses)])

    def test_derivation(self):
        a = attempt(runId="R", executionStatus="completed", exitCode=0)
        self.assertEqual(rm.derive_verdict(a, [self.run_("pass", "pass")])["verdict"], "pass")
        self.assertEqual(rm.derive_verdict(a, [self.run_("pass", "fail")])["verdict"], "fail")
        self.assertEqual(rm.derive_verdict(a, [self.run_("pass", "not_run")])["verdict"], "incomplete")

    def test_exit_zero_without_results_is_unknown(self):
        a = attempt(runId="R", executionStatus="completed", exitCode=0)
        self.assertEqual(rm.derive_verdict(a, [])["verdict"], "unknown")
        self.assertEqual(rm.derive_verdict(a, [dict(runId="R", results=[])])["verdict"], "unknown")
        self.assertEqual(rm.derive_verdict(attempt(), [self.run_("pass")])["verdict"], "unknown")
        self.assertEqual(rm.derive_verdict(a, [self.run_("pass"), self.run_("pass")])["verdict"], "unknown")

    def test_missing_required_checkpoint_is_incomplete(self):
        a = attempt(runId="R", executionStatus="completed", exitCode=0)
        req = ["P/c0", "P/c1"]
        self.assertEqual(rm.derive_verdict(a, [self.run_("pass", "pass")], required=req)["verdict"], "pass")
        self.assertEqual(rm.derive_verdict(a, [self.run_("pass")], required=req)["verdict"], "incomplete")

    def test_independent_of_execution_status(self):
        for s in ("timeout", "infra_error"):
            a = attempt(runId="R", executionStatus=s)
            self.assertEqual(rm.derive_verdict(a, [self.run_("pass")])["verdict"], "pass")


class SchemaTest(unittest.TestCase):
    def test_schema_matches_constants(self):
        d = json.loads((ROOT / "contracts/schemas/regression-management-candidate.schema.json").read_text(encoding="utf-8"))["$defs"]
        self.assertEqual(tuple(d["TestAttempt"]["properties"]["executionStatus"]["enum"]), rm.EXECUTION_STATUSES)
        self.assertEqual(tuple(d["RegressionPlan"]["required"]), rm.PLAN_FIELDS)
        self.assertEqual(tuple(d["TestTarget"]["required"]), rm.TARGET_FIELDS)
        self.assertEqual(set(d["TestAttempt"]["properties"]), set(rm.ATTEMPT_REQUIRED + rm.ATTEMPT_OPTIONAL))


if __name__ == "__main__":
    unittest.main()
