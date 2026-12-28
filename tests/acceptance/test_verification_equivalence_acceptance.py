"""docs/82 section 5 / 7.4 acceptance: AI-82-01..04, EQ-D01..D06.

Expected values come from the spec text, not from implementation output.
Items needing classification/merge APIs that do not exist yet fail (no skip/xfail).
The names classify_pair and propose_merge in verification_equivalence are the
assumed entry points (EquivalenceCandidate / MergeProposal, docs/82 7.2, 7.3).
"""
import json
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import verification_equivalence as ve
from verification_equivalence import compare_exact
from ai_verification_generation import GenerationRun, GenerationError, target_key, validate_candidate

CASES = {c["id"]: c for c in json.loads(
    (Path(__file__).resolve().parents[1] / "contracts" / "ai-harness-cases.json").read_text(encoding="utf-8"))["cases"]}


def base():
    return dict(profileId="P1", scopeRef="SCOPE", preconditionRefs=["C1"],
                stimulusSequence=[dict(id="S0", type="write", value=1), dict(id="S1", type="read", value=0)],
                temporalRelations=[dict(kind="same_edge", **{"from": "S0", "to": "S1"})],
                resourceRelations=[], expectedChecks=[dict(id="E1", stepRef="S1", text="full is 1")],
                obligationRefs=["O1"], semanticVersion="1")


def api(name):
    fn = getattr(ve, name, None)
    if fn is None:
        raise AssertionError("verification_equivalence.%s is not implemented (docs/82 7.2/7.3)" % name)
    return fn


def cand(key, **kw):
    c = {"preconditions": ["idle"], "stimulus": ["push"], "expected": [{"checkpoint": "after_push", "check": "full=1"}], "observables": ["full"],
         "obligationRefs": [json.loads(key)[0]], "profiles": ["P1"], "method": "sim", "limitations": [],
         "sourceAnchorRefs": ["A1"], "expectedOrigin": "approved_spec", "detectionRationale": "flag stuck"}
    c.update(kw)
    return c


def make_run(n):
    ks = [target_key("OB-%d" % i, "P1", "v1") for i in range(n)]
    return GenerationRun("S1", "P1", iter(ks), anchors={k: {"A1"} for k in ks}, batch_limit=2), ks


def swapped_same_edge():
    s = base()
    s["temporalRelations"][0].update({"from": "S1", "to": "S0"})
    return s


class Ai82(unittest.TestCase):
    def test_ai_82_01_symmetric_vs_order_reversal(self):
        self.assertEqual(compare_exact(base(), swapped_same_edge())["result"], "exact")
        a, b = base(), swapped_same_edge()
        a["temporalRelations"][0]["kind"] = b["temporalRelations"][0]["kind"] = "before"
        self.assertEqual(compare_exact(a, b)["result"], "not_exact")

    def test_ai_82_01_different_checkpoint_not_dropped(self):
        other = base()
        other["expectedChecks"].append(dict(id="E2", stepRef="S0", text="empty is 0"))
        self.assertEqual(compare_exact(base(), other)["differingFields"], ["expectedChecks"])
        r = api("classify_pair")(base(), other)
        self.assertNotEqual(r["classification"], "exact")
        self.assertTrue(r["unmatchedRight"])

    def test_ai_82_02_resume_keeps_targets(self):
        run, ks = make_run(5)
        b1 = run.next_batch(budget=2)
        self.assertEqual(len(b1["targets"]), 2)
        run.submit("S1", {k: [cand(k)] for k in b1["targets"]})
        restored = json.loads(run.to_json())
        run.enumerate_targets()
        self.assertEqual(set(run.targets), set(ks))
        self.assertEqual(run.counts()["targetsRegistered"], 5)
        self.assertEqual(run.counts()["byState"]["awaiting_independent"], 2)
        self.assertEqual(run.counts()["byState"]["queued"], 3)
        self.assertTrue(set(restored["targets"]) <= set(ks))

    def test_ai_82_02_from_json_restores_without_loss(self):
        run, ks = make_run(5)
        b1 = run.next_batch(budget=2)
        run.submit("S1", {k: [cand(k)] for k in b1["targets"]})
        run.next_batch(budget=1)
        restored = GenerationRun.from_json(run.to_json(), keys=iter(ks), expected_keys=ks[:3])
        self.assertTrue(set(ks[:3]) <= set(restored.targets))
        restored.enumerate_targets()
        self.assertEqual(set(restored.targets), set(ks))
        self.assertEqual(restored.counts()["targetsRegistered"], 5)
        for k in b1["targets"]:
            self.assertEqual(restored.targets[k]["state"], "awaiting_independent")
            self.assertEqual(len(restored.candidates[k]), 1)
        self.assertEqual(restored.counts()["byState"]["in_flight"], 0)
        self.assertEqual(restored.counts()["byState"]["queued"], 3)

    def test_ai_82_02_fault_lost_target_detected_on_resume(self):
        run, ks = make_run(3)
        run.next_batch(budget=2)
        d = json.loads(run.to_json())
        dropped = next(iter(d["targets"]))
        del d["targets"][dropped]
        with self.assertRaises(GenerationError):
            GenerationRun.from_json(json.dumps(d), expected_keys=ks[:2])

    def test_ai_82_02_fault_budget_stop_is_partial(self):
        run, _ = make_run(3)
        r = run.next_batch(budget=0)
        self.assertTrue(r["partial"])
        self.assertTrue(run.counts()["partial"])

    def test_ai_82_03_missing_anchor_rejected(self):
        k = target_key("OB-1", "P1", "v1")
        self.assertEqual(validate_candidate(cand(k), k, {"A1"}), [])
        bad = validate_candidate(cand(k, sourceAnchorRefs=["NOPE"]), k, {"A1"})
        self.assertTrue(any("not found" in x for x in bad))

    def test_ai_82_03_version_mismatch_rejected(self):
        run, _ = make_run(1)
        k = run.next_batch()["targets"][0]
        with self.assertRaises(GenerationError):
            run.submit("S0-old", {k: [cand(k)]})
        run.submit("S1", {k: [cand(k)]})

    def test_ai_82_04_no_auto_approval(self):
        run, _ = make_run(1)
        k = run.next_batch()["targets"][0]
        run.submit("S1", {k: [cand(k)]})
        run.independent_review(k, "rev", "gen", lambda c: {"sideEffect": True, "retention": True, "conditionInversion": True})
        c = run.counts()
        self.assertEqual(c["humanApproved"], 0)
        self.assertEqual(run.targets[k]["state"], "needs_review")
        self.assertIsNone(c["obligationsSatisfied"])

    def test_ai_82_04_fault_self_review_refused(self):
        run, _ = make_run(1)
        k = run.next_batch()["targets"][0]
        run.submit("S1", {k: [cand(k)]})
        with self.assertRaises(GenerationError):
            run.independent_review(k, "gen", "gen", lambda c: {})
        self.assertEqual(run.counts()["humanApproved"], 0)


class EqD(unittest.TestCase):
    def test_eq_d01(self):
        self.assertEqual(compare_exact(base(), swapped_same_edge())["result"], "exact")
        a, b = base(), swapped_same_edge()
        a["temporalRelations"][0]["kind"] = b["temporalRelations"][0]["kind"] = "before"
        self.assertEqual(compare_exact(a, b)["result"], "not_exact")

    def test_eq_d02(self):
        case = CASES["EQ-D02"]["expected"]
        other = base()
        other["expectedChecks"] = [dict(id="E1", stepRef="S1", text="full is 0")]
        self.assertEqual(compare_exact(base(), other)["differingFields"], ["expectedChecks"])
        r = api("classify_pair")(base(), other)
        self.assertEqual(r["classification"], case["classification"])
        self.assertIs(api("propose_merge")(base(), other, approved=False).get("autoMerge", False), case["autoMerge"])

    def test_eq_d03(self):
        wide, narrow = base(), base()
        narrow["preconditionRefs"] = ["C1", "C2"]
        def solver(inclusion_left_in_right):
            def run(task):
                holds = inclusion_left_in_right if task["task"] == "leftInRight" else not inclusion_left_in_right
                return dict(taskId=task["task"], status="unsat" if holds else "sat", assumptionStatus="consistent", snapshotId="S", profileId="P1")
            return run
        r1 = api("classify_pair")(wide, narrow, solver=solver(True), snapshot_id="S")
        r2 = api("classify_pair")(narrow, wide, solver=solver(False), snapshot_id="S")
        self.assertEqual((r1["classification"], r2["classification"]), ("left_included", "right_included"))
        self.assertNotEqual(r1["direction"], r2["direction"])
        # a syntactic subset of preconditionRefs alone is not evidence of inclusion
        self.assertEqual(api("classify_pair")(wide, narrow)["classification"], "unknown")

    def test_eq_d03_fault_no_inclusion_and_identical(self):
        wide, narrow = base(), base()
        narrow["preconditionRefs"] = ["C1", "C2"]
        both_sat = lambda task: dict(taskId=task["task"], status="sat", assumptionStatus="consistent", snapshotId="S", profileId="P1")
        r = api("classify_pair")(wide, narrow, solver=both_sat, snapshot_id="S")
        self.assertNotIn(r["classification"], ("left_included", "right_included", "exact"))
        self.assertIsNone(r["direction"])
        same = api("classify_pair")(base(), deepcopy(base()), solver=both_sat, snapshot_id="S")
        self.assertEqual(same["classification"], "exact")
        self.assertIsNone(same["direction"])

    def test_eq_d04(self):
        other = base()
        other["profileId"] = "P2"
        self.assertEqual(compare_exact(base(), other)["differingFields"], ["profileId"])
        self.assertIn(api("classify_pair")(base(), other)["classification"], ("distinct", "unknown"))
        self.assertEqual(api("classify_pair")(base(), base())["classification"], "exact")

    def test_eq_d05(self):
        narrow = base()
        narrow["preconditionRefs"] = ["C1", "C2"]
        r = api("classify_pair")(base(), narrow, solver=lambda task: {"status": "timeout"}, snapshot_id="S")
        self.assertEqual(r["classification"], "unknown")

    def test_eq_d05_fault_decided_solver_is_not_unknown(self):
        narrow = base()
        narrow["preconditionRefs"] = ["C1", "C2"]
        decided = lambda task: dict(taskId=task["task"], status="unsat", assumptionStatus="consistent", snapshotId="S", profileId="P1")
        self.assertEqual(api("classify_pair")(base(), narrow, solver=decided, snapshot_id="S")["classification"], "equivalence_candidate")
        timeout = lambda task: {"status": "timeout"}
        self.assertEqual(api("classify_pair")(base(), narrow, solver=timeout, snapshot_id="S")["classification"], "unknown")

    def test_eq_d06_fault_unapproved_and_missing_ids(self):
        left, right = base(), base()
        right["obligationRefs"] = ["O2"]
        ev = {"right": ["run-1"]}
        p = api("propose_merge")(left, right, legacyEvidence=ev, ids={"left": "PT-1", "right": "PT-2"})
        self.assertFalse(p["approvalGranted"])
        self.assertFalse(p["autoMerge"])
        self.assertTrue(p["humanApprovalRequired"])
        self.assertFalse(p["migratedResults"])
        self.assertTrue(any("obligations differ" in b for b in p["blockers"]))
        self.assertEqual(sorted(p["originalIds"]), ["PT-1", "PT-2"])
        ev["right"].append("mutated")
        self.assertEqual(p["legacyEvidence"]["right"], ["run-1"])
        self.assertEqual(p["originalObligations"], dict(left=["O1"], right=["O2"]))
        self.assertEqual(api("propose_merge")(left, right, ids={"left": "PT-1"})["originalIds"], ["PT-1"])

    def test_eq_d06(self):
        left, right = base(), base()
        right["obligationRefs"] = ["O2"]
        p = api("propose_merge")(left, right, survivor="left", approved=True,
                                 legacyEvidence={"right": ["run-1"]}, ids={"left": "PT-1", "right": "PT-2"})
        self.assertEqual(sorted(p["originalIds"]), ["PT-1", "PT-2"])
        self.assertEqual(p["legacyEvidence"]["right"], ["run-1"])
        self.assertFalse(p.get("migratedResults", False))

    def test_refuted_pattern_is_not_merge_candidate(self):
        p = api("propose_merge")(base(), deepcopy(base()), ids={"left": "PT-1", "right": "PT-2"}, refutations=["PT-2"])
        self.assertTrue(any("refuted" in b for b in p["blockers"]))
        self.assertFalse(p["autoMerge"])
        self.assertEqual(p["originalObligations"], dict(left=["O1"], right=["O1"]))
        self.assertEqual(api("propose_merge")(base(), deepcopy(base()))["blockers"], [])


if __name__ == "__main__":
    unittest.main()
