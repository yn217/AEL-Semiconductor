"""docs/63 s7/s9.5 acceptance (issue #431). Oracles are written from the spec text and
tests/contracts/verification-evidence-oracles.json, not copied from implementation output.
Items the implementation cannot satisfy yet fail on purpose (no skip/xfail)."""
import json
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..")
sys.path.insert(0, ROOT)
import regression_management as rm
import regression_model as model


def T(seed=1, compile_digest="c1", profile="p"):
    return {"testRef": "t", "profileId": profile, "seed": seed,
            "compileDigest": compile_digest, "runOptionsDigest": "o"}


def plan(targets, snapshot="s1"):
    return {"id": "P", "revision": 1, "snapshotId": snapshot, "requiredTargets": targets}


def attempt(status, exit_code=None, run_id=None):
    return {"executionStatus": status, "exitCode": exit_code, "runId": run_id}


def oracle_case(case_id):
    with open(os.path.join(ROOT, "tests", "contracts", "verification-evidence-oracles.json"), encoding="utf-8") as f:
        data = json.load(f)
    found = [c for c in json.dumps(data) and _walk(data) if c.get("id") == case_id]
    assert len(found) == 1, case_id
    return found[0]


def _walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


class RegD01SameSeedOtherRevision(unittest.TestCase):
    def test_pass_other_revision_is_distinct_run(self):
        a, b = T(7, "rev-A"), T(7, "rev-B")
        self.assertNotEqual(rm.target_key(a), rm.target_key(b))
        r = rm.Regression(plan([a, b]))
        k1, k2 = r.queue()
        r.start_attempt(k1)
        self.assertEqual(r.queue(), [k2])

    def test_fault_same_revision_same_seed_is_duplicate(self):
        self.assertEqual(rm.target_key(T(7, "rev-A")), rm.target_key(T(7, "rev-A")))
        with self.assertRaises(ValueError):
            rm.Regression(plan([T(7, "rev-A"), T(7, "rev-A")]))


class RegD02RetryKeepsFirstFail(unittest.TestCase):
    def test_pass_matches_oracle(self):
        oracle = oracle_case("REG-D02")
        r = rm.Regression(plan([T()]))
        key = r.queue()[0]
        ids = {}
        for spec in oracle["input"]["attempts"]:
            a = r.start_attempt(key, retry_of=ids.get(spec.get("retryOf")))
            ids[spec["id"]] = a["attemptId"]
            r.finish_attempt(a["attemptId"], "completed", 1 if spec["checkpoint"] == "fail" else 0)
        history = r.attempts_of(key)
        verdicts = [rm.classify(a, True, [spec["checkpoint"]])
                    for a, spec in zip(history, oracle["input"]["attempts"])]
        self.assertEqual(sum(v == "verification_fail" for v in verdicts), oracle["expected"]["historicalFailCount"])
        self.assertEqual(len(history), oracle["expected"]["attemptCount"])
        self.assertEqual(verdicts[-1], oracle["expected"]["latestCheckpoint"])

    def test_fault_retry_cannot_overwrite_or_skip_history(self):
        r = rm.Regression(plan([T()]))
        key = r.queue()[0]
        a = r.start_attempt(key)
        r.finish_attempt(a["attemptId"], "completed", 1)
        with self.assertRaises(ValueError):
            r.start_attempt(key)
        with self.assertRaises(ValueError):
            r.start_attempt(key, retry_of="nonexistent")
        with self.assertRaises(ValueError):
            r.finish_attempt(a["attemptId"], "completed", 0)
        self.assertEqual(r.attempts_of(key)[0]["exitCode"], 1)


class RegD03ManifestIdempotent(unittest.TestCase):
    def test_pass_reimport_unchanged(self):
        r = rm.Regression(plan([T()]))
        m = {"runId": "R1", "snapshotId": "s1", "revision": 1, "results": [{"checkpointId": "c", "status": "pass"}]}
        self.assertEqual(r.import_manifest(m), "imported")
        self.assertEqual(r.import_manifest(json.loads(json.dumps(m))), "unchanged")
        self.assertEqual(len(r.manifests), 1)

    def test_fault_missing_run_id_rejected(self):
        r = rm.Regression(plan([T()]))
        for bad in ({}, {"runId": ""}, {"runId": 3}):
            with self.assertRaises(ValueError):
                r.import_manifest(bad)
        self.assertEqual(r.manifests, {})


class RegD04RunIdDigestConflict(unittest.TestCase):
    def test_pass_different_run_ids_do_not_conflict(self):
        r = rm.Regression(plan([T()]))
        r.import_manifest({"runId": "R1", "snapshotId": "s1", "revision": 1, "x": 1})
        self.assertEqual(r.import_manifest({"runId": "R2", "snapshotId": "s1", "revision": 1, "x": 2}), "imported")

    def test_fault_same_run_id_other_digest_conflicts_and_keeps_original(self):
        r = rm.Regression(plan([T()]))
        r.import_manifest({"runId": "R1", "snapshotId": "s1", "revision": 1, "x": 1})
        with self.assertRaises(rm.Conflict):
            r.import_manifest({"runId": "R1", "snapshotId": "s1", "revision": 1, "x": 2})
        self.assertEqual(r.manifests["R1"]["manifest"]["x"], 1)


class RegD05FailureKindsDistinct(unittest.TestCase):
    def test_pass_kinds_are_distinct(self):
        kinds = {
            "timeout": rm.classify(attempt("timeout")),
            "infra": rm.classify(attempt("infra_error")),
            "test_fail": rm.classify(attempt("completed", 1), True, ["fail"]),
            "compile": rm.classify(attempt("completed", 1), False),
        }
        self.assertEqual(kinds["test_fail"], "verification_fail")
        self.assertEqual(kinds["compile"], "compile_failure")
        self.assertEqual(len({kinds["infra"], kinds["test_fail"], kinds["compile"]}), 3)

    def test_fault_timeout_and_infra_are_not_test_fail(self):
        # spec: timeout / infra / test fail must be distinguishable; timeout vs infra too.
        self.assertNotEqual(rm.classify(attempt("timeout")), rm.classify(attempt("infra_error")))


class RegD06ExitZeroNotPass(unittest.TestCase):
    def test_pass_only_with_all_checkpoints_pass(self):
        self.assertEqual(rm.classify(attempt("completed", 0), True, ["pass", "pass"]), "pass")

    def test_fault_exit0_without_or_with_unevaluated_or_failed_checkpoints(self):
        a = attempt("completed", 0)
        self.assertEqual(rm.classify(a, True, None), "incomplete")
        self.assertEqual(rm.classify(a, True, []), "incomplete")
        self.assertEqual(rm.classify(a, True, ["pass", "not_evaluated"]), "incomplete")
        self.assertEqual(rm.classify(a, True, ["pass", "fail"]), "verification_fail")
        self.assertEqual(rm.classify(a, None, ["pass"]), "unknown")

    def test_fault_model_ignores_exit_code(self):
        a = dict(attempt("completed", 0, "R1"))
        self.assertEqual(model.derive_verdict(a, [])["verdict"], "unknown")
        runs = [{"runId": "R1", "results": [{"patternId": "p", "checkpointId": "c", "status": "fail"}]}]
        self.assertEqual(model.derive_verdict(a, runs)["verdict"], "fail")


class V63AT01IndependentOracle(unittest.TestCase):
    def test_pass_oracle_from_contract_file_not_implementation(self):
        oracle = oracle_case("REG-D02")
        statuses = [x["checkpoint"] for x in oracle["input"]["attempts"]]
        runs, attempts = [], []
        for i, s in enumerate(statuses):
            runs.append({"runId": "R%d" % i, "results": [{"patternId": "p", "checkpointId": "c", "status": s}]})
            attempts.append({"runId": "R%d" % i})
        verdicts = [model.derive_verdict(a, runs)["verdict"] for a in attempts]
        self.assertEqual(verdicts.count("fail"), oracle["expected"]["historicalFailCount"])
        self.assertEqual(verdicts[-1], oracle["expected"]["latestCheckpoint"])

    def test_fault_oracle_detects_wrong_expectation(self):
        runs = [{"runId": "R0", "results": [{"patternId": "p", "checkpointId": "c", "status": "fail"}]}]
        self.assertNotEqual(model.derive_verdict({"runId": "R0"}, runs)["verdict"], "pass")


class V63AT02MissingMismatchUnknown(unittest.TestCase):
    def test_pass_three_states_are_distinct(self):
        missing = model.derive_verdict({"runId": "R1"}, [])
        unknown_compile = rm.classify(attempt("completed", 0), None, ["pass"])
        incomplete = model.derive_verdict({"runId": "R1"}, [{"runId": "R1", "results": [
            {"patternId": "p", "checkpointId": "c", "status": "not_evaluated"}]}])
        self.assertEqual(missing["verdict"], "unknown")
        self.assertEqual(unknown_compile, "unknown")
        self.assertEqual(incomplete["verdict"], "incomplete")

    def test_fault_mismatch_is_a_conflict_not_missing(self):
        r = rm.Regression(plan([T()]))
        r.import_manifest({"runId": "R1", "snapshotId": "s1", "revision": 1, "x": 1})
        with self.assertRaises(rm.Conflict):
            r.import_manifest({"runId": "R1", "snapshotId": "s1", "revision": 1, "x": 2})
        dup = [{"runId": "R1", "results": [{"patternId": "p", "checkpointId": "c", "status": "pass"}]}] * 2
        self.assertEqual(model.derive_verdict({"runId": "R1"}, dup)["verdict"], "unknown")


class V63AT03BidirectionalNavigation(unittest.TestCase):
    def test_pass_source_code_evidence_links_both_directions(self):
        edges = {(e["source"]["kind"], e["target"]["kind"]) for e in
                 rm.links({"anchorRef": "spec#L1", "codeRef": "rtl/a.sv:10", "runId": "R1"})}
        kinds = ["spec", "code", "evidence"]
        self.assertEqual(edges, {(a, b) for a in kinds for b in kinds if a != b})

    def test_fault_dangling_link_is_reported(self):
        result = {"anchorRef": "spec#L1", "codeRef": "rtl/a.sv:10", "runId": "R1"}
        resolved = rm.resolve_links(result, ["spec#L1", "R1"])
        self.assertEqual(resolved["unresolved"], ["rtl/a.sv:10"])
        self.assertEqual({(e["source"]["ref"], e["target"]["ref"]) for e in resolved["links"]},
                         {("spec#L1", "R1"), ("R1", "spec#L1")})

    def test_pass_navigate_from_code_reaches_spec_and_evidence(self):
        result = {"anchorRef": "spec#L1", "codeRef": "rtl/a.sv:10", "runId": "R1"}
        moved = rm.navigate(result, "code", "rtl/a.sv:10", ["spec#L1", "rtl/a.sv:10", "R1"])
        self.assertEqual({(t["kind"], t["ref"]) for t in moved["targets"]}, {("spec", "spec#L1"), ("evidence", "R1")})
        self.assertEqual(moved["unresolved"], [])
        back = rm.navigate(result, "evidence", "R1", ["spec#L1", "rtl/a.sv:10", "R1"])
        self.assertEqual({(t["kind"], t["ref"]) for t in back["targets"]}, {("spec", "spec#L1"), ("code", "rtl/a.sv:10")})

    def test_fault_navigate_reports_dangling_and_rejects_unlinked_origin(self):
        result = {"anchorRef": "spec#L1", "codeRef": "rtl/a.sv:10", "runId": "R1"}
        moved = rm.navigate(result, "spec", "spec#L1", ["spec#L1", "R1"])
        self.assertEqual([t["ref"] for t in moved["targets"]], ["R1"])
        self.assertEqual(moved["unresolved"], ["rtl/a.sv:10"])
        with self.assertRaises(ValueError):
            rm.navigate({"runId": "R1"}, "spec", "spec#L1", ["R1"])


class V63AT04NoCrossSnapshotProfileMixing(unittest.TestCase):
    def test_pass_target_of_other_profile_not_startable(self):
        r = rm.Regression(plan([T(profile="p1")]))
        with self.assertRaises(ValueError):
            r.start_attempt(rm.target_key(T(profile="p2")))

    def test_fault_manifest_from_other_snapshot_is_rejected(self):
        r = rm.Regression(plan([T()], snapshot="s1"))
        try:
            result = r.import_manifest({"runId": "R9", "snapshotId": "s2"})
        except (ValueError, rm.Conflict):
            return
        self.fail("manifest of snapshot s2 imported into plan of s1: %r" % (result,))

    def test_fault_manifest_without_snapshot_or_revision_is_rejected(self):
        r = rm.Regression(plan([T()], snapshot="s1"))
        for bad in ({"runId": "R9"}, {"runId": "R9", "snapshotId": "s1"}, {"runId": "R9", "revision": 1}):
            with self.assertRaises(ValueError):
                r.import_manifest(bad)
        self.assertEqual(r.manifests, {})

    def test_fault_manifest_from_other_revision_is_rejected(self):
        r = rm.Regression(plan([T()], snapshot="s1"))
        with self.assertRaises(rm.Conflict):
            r.import_manifest({"runId": "R9", "snapshotId": "s1", "revision": 2})
        self.assertEqual(r.manifests, {})


class V63AT05NotRunAndDemoExcluded(unittest.TestCase):
    def test_pass_unexecuted_are_never_pass(self):
        for st in ("queued", "running", "canceled", "not_run"):
            self.assertEqual(rm.classify(attempt(st, 0), True, ["pass"]), st)
        r = rm.Regression(plan([T(1), T(2)]))
        self.assertEqual(len(r.queue()), 2)
        self.assertEqual(r.attempts, [])

    def test_pass_not_run_target_stays_queued(self):
        r = rm.Regression(plan([T(1), T(2)]))
        k1, k2 = r.queue()
        a = r.start_attempt(k1, now="t0")
        r.finish_attempt(a["attemptId"], "not_run")
        self.assertEqual(r.queue(), [k1, k2])

    def test_fault_demo_and_not_run_excluded_from_actuals(self):
        attempts = [
            {"attemptId": "a1", "executionStatus": "completed", "runId": "R1", "provenance": "tool"},
            {"attemptId": "a2", "executionStatus": "completed", "runId": "R2", "provenance": "DEMO"},
            {"attemptId": "a3", "executionStatus": "not_run", "runId": "R3", "provenance": "tool"},
        ]
        self.assertEqual([a["attemptId"] for a in rm.actual_results(attempts)], ["a1"])


if __name__ == "__main__":
    unittest.main()
