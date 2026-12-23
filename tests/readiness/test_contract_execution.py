import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contract_execution import (AttemptStore, acceptance_status, build_manifest, evaluate_cases,
                                run_attempt, validate_ledger, verify_manifest)

PY = sys.executable
H = "a" * 64
FIELDS = {
    "schemaVersion": "0.99j", "runId": "r1", "attemptId": "a1", "runnerId": "x",
    "baselineCommit": "b" * 40, "runnerBlob": "c" * 40, "planDigest": H, "inputManifestDigest": H,
    "environmentDigest": H, "oracleDigest": None, "isolationProfileId": None, "argv": ["python", "x.py"],
    "cwd": ".", "timeoutMs": 1000, "seed": None, "startedAt": None, "endedAt": "2026-12-23T00:00:00Z",
    "durationMs": 5, "terminationReason": "normal_exit", "exitCode": 0, "truncated": False,
    "executionStatus": "completed", "evidenceClass": "L1", "executionMode": "investigation"}
ARTS = {"out": ("stdout", b"hello", True, "reviewable")}


class RunAttemptTests(unittest.TestCase):
    def run_py(self, code, timeout=5000, cap=10000):
        with tempfile.TemporaryDirectory() as d:
            return run_attempt([PY, "-c", code], d, timeout, cap)

    def test_normal_and_nonzero(self):
        r = self.run_py("print('hi')")
        self.assertEqual((r["terminationReason"], r["exitCode"], r["stdout"].strip()), ("normal_exit", 0, b"hi"))
        r = self.run_py("import sys; sys.exit(3)")
        self.assertEqual((r["terminationReason"], r["exitCode"]), ("nonzero_exit", 3))

    def test_timeout(self):
        r = self.run_py("import time; time.sleep(30)", timeout=300)
        self.assertEqual((r["terminationReason"], r["executionStatus"], r["exitCode"]), ("timeout", "timeout", None))

    def test_output_limit(self):
        r = self.run_py("import sys\nwhile True: sys.stdout.write('x'*1000); sys.stdout.flush()", cap=5000)
        self.assertEqual(r["terminationReason"], "output_limit")
        self.assertTrue(r["truncated"])
        self.assertLessEqual(len(r["stdout"]) + len(r["stderr"]), 5000)

    def test_missing_executable_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            r = run_attempt(["no-such-binary-xyz"], d, 1000, 100)
        self.assertEqual(r["executionStatus"], "blocked")

    def test_private_tmp_and_secret_env(self):
        import os
        os.environ["CONTRACT_TEST_SECRET"] = "s3cret"
        try:
            r = self.run_py("import os,tempfile;print(os.environ.get('CONTRACT_TEST_SECRET'),tempfile.gettempdir())")
        finally:
            del os.environ["CONTRACT_TEST_SECRET"]
        self.assertTrue(r["stdout"].startswith(b"None "))


class EvaluateCaseTests(unittest.TestCase):
    exp = {"c1": "1", "c2": "2"}

    def test_te01_pass(self):
        v, _ = evaluate_cases(["c1", "c2"], self.exp, [{"caseId": "c1", "actual": "1"}, {"caseId": "c2", "actual": "2"}])
        self.assertEqual(v, "pass")

    def test_te02_missing_case_unknown(self):
        self.assertEqual(evaluate_cases(["c1", "c2"], self.exp, [{"caseId": "c1", "actual": "1"}])[0], "unknown")

    def test_te03_duplicate_error(self):
        o = [{"caseId": "c1", "actual": "1"}, {"caseId": "c1", "actual": "1"}]
        self.assertEqual(evaluate_cases(["c1", "c2"], self.exp, o)[0], "error")

    def test_te04_mismatch_fail_keeps_case(self):
        v, per = evaluate_cases(["c1", "c2"], self.exp, [{"caseId": "c1", "actual": "9"}, {"caseId": "c2", "actual": "2"}])
        self.assertEqual((v, per), ("fail", {"c1": "fail", "c2": "pass"}))

    def test_extra_case_unknown_and_legacy_none(self):
        o = [{"caseId": "c1", "actual": "1"}, {"caseId": "c2", "actual": "2"}, {"caseId": "c3", "actual": "3"}]
        self.assertEqual(evaluate_cases(["c1", "c2"], self.exp, o)[0], "unknown")
        self.assertEqual(evaluate_cases(["c1"], {"c1": "1"}, None)[0], "unknown")


class ManifestTests(unittest.TestCase):
    def test_roundtrip_ok(self):
        m = build_manifest(FIELDS, ARTS)
        self.assertEqual(verify_manifest(m, {"out": b"hello"}), [])

    def test_te08_log_hash_mismatch(self):
        m = build_manifest(FIELDS, ARTS)
        self.assertIn("artifact_hash_mismatch:out", verify_manifest(m, {"out": b"HELLO"}))
        self.assertIn("artifact_missing:out", verify_manifest(m, {}))

    def test_tamper_and_schema(self):
        m = build_manifest(FIELDS, ARTS)
        m["exitCode"] = 1
        self.assertIn("manifest_digest_mismatch", verify_manifest(m, {"out": b"hello"}))
        bad = dict(FIELDS)
        del bad["runId"]
        self.assertTrue(verify_manifest(build_manifest(bad, ARTS), {"out": b"hello"})[0].startswith("schema:"))

    def test_te09_retry_keeps_old_failure(self):
        with tempfile.TemporaryDirectory() as d:
            s = AttemptStore(d)
            fail = build_manifest(dict(FIELDS, terminationReason="nonzero_exit", exitCode=1), ARTS)
            s.record(fail)
            with self.assertRaises(FileExistsError):
                s.record(build_manifest(FIELDS, ARTS))
            s.record(build_manifest(dict(FIELDS, attemptId="a2"), ARTS))
            got = s.attempts("r1")
            self.assertEqual([a["attemptId"] for a in got], ["a1", "a2"])
            self.assertEqual(got[0]["exitCode"], 1)


def ledger():
    return {
        "requirements": [{"requirementId": "R1", "acceptanceRefs": ["A1"]}],
        "acceptances": [{"acceptanceId": "A1", "requirementRefs": ["R1"], "requiredCases": ["C1", "C2"],
                         "productImplementation": "present", "independentAcceptance": "approved"}],
        "cases": [
            {"caseId": "C1", "kind": "product_test", "acceptanceRefs": ["A1"], "attemptRefs": ["T1"]},
            {"caseId": "C2", "kind": "product_test", "acceptanceRefs": ["A1"], "attemptRefs": ["T1"]}],
        "attempts": [{"attemptId": "T1", "endedAt": "2026-12-23T00:00:00Z", "caseIds": ["C1", "C2"],
                      "artifactIds": ["X1"], "caseVerdicts": {"C1": "pass", "C2": "pass"}}],
        "artifacts": [{"artifactId": "X1", "attemptRefs": ["T1"]}]}


class LedgerTests(unittest.TestCase):
    def test_consistent(self):
        self.assertEqual(validate_ledger(ledger()), [])

    def test_one_way_dangling_duplicate_missing_verdict(self):
        l = ledger(); l["requirements"][0]["acceptanceRefs"] = []
        l["acceptances"][0]["requirementRefs"] = ["R1"]
        self.assertIn("one_way:acceptance:A1->requirement:R1", validate_ledger(l))
        l = ledger(); l["attempts"][0]["artifactIds"] = ["NOPE"]
        self.assertIn("dangling:attempt:T1->artifact:NOPE", validate_ledger(l))
        l = ledger(); l["cases"].append(copy.deepcopy(l["cases"][0]))
        self.assertIn("duplicate:cases:C1", validate_ledger(l))
        l = ledger(); del l["attempts"][0]["caseVerdicts"]["C2"]
        self.assertIn("missing_case_verdict:T1:C2", validate_ledger(l))

    def test_pass_and_te14_all_cases_needed(self):
        l = ledger()
        self.assertEqual(acceptance_status(l, "A1"), "pass")
        l["attempts"][0]["caseVerdicts"]["C2"] = "unknown"
        self.assertEqual(acceptance_status(l, "A1"), "incomplete")
        l["attempts"][0]["caseVerdicts"]["C2"] = "fail"
        self.assertEqual(acceptance_status(l, "A1"), "fail")

    def test_te10_reference_only_is_product_unmet(self):
        l = ledger()
        for c in l["cases"]:
            c["kind"] = "candidate_vector"
        self.assertEqual(acceptance_status(l, "A1"), "product_unmet")
        l = ledger(); l["acceptances"][0]["productImplementation"] = "absent"
        self.assertEqual(acceptance_status(l, "A1"), "product_unmet")

    def test_te15_unapproved_oracle_held_and_unmapped(self):
        l = ledger(); l["acceptances"][0]["independentAcceptance"] = "not_approved"
        self.assertEqual(acceptance_status(l, "A1"), "held")
        l = ledger(); l["acceptances"][0]["requiredCases"] = []
        self.assertEqual(acceptance_status(l, "A1"), "unmapped")

    def test_retry_pass_supersedes_in_status_not_history(self):
        l = ledger()
        l["attempts"][0]["caseVerdicts"]["C1"] = "fail"
        l["attempts"].append({"attemptId": "T2", "endedAt": "2026-12-24T00:00:00Z", "caseIds": ["C1"],
                              "artifactIds": ["X1"], "caseVerdicts": {"C1": "pass"}})
        l["cases"][0]["attemptRefs"].append("T2")
        l["artifacts"][0]["attemptRefs"].append("T2")
        self.assertEqual(validate_ledger(l), [])
        self.assertEqual(acceptance_status(l, "A1"), "pass")
        self.assertEqual(l["attempts"][0]["caseVerdicts"]["C1"], "fail")


if __name__ == "__main__":
    unittest.main()
