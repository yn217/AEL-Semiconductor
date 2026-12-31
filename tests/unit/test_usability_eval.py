import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".."))
import usability_eval as u

TASK = u.FIFO_TASK


def att(dec, st="COMPLETED", ev=True):
    return {"task": TASK["id"], "status": st, "decision": dec, "evidence_viewed": ev}


class UsabilityEval(unittest.TestCase):
    def test_paired_comparison_clusters_participants_and_reports_missing(self):
        rows = [{"participantId": p, "taskId": t, "condition": c, "value": v}
                for p in ("P1", "P2") for t in ("T1", "T2")
                for c, v in (("A", 10), ("B", 7))]
        rows.append({"participantId": "P3", "taskId": "T1", "condition": "A", "value": 1})
        report = u.paired_comparison(rows, min_n=2, resamples=100)
        self.assertEqual((report["paired_tasks"], report["unpaired_tasks"]), (4, 1))
        self.assertEqual(report["participant_mean_differences"]["n"], 2)
        self.assertEqual(report["participant_mean_differences"]["ci95"], [-3, -3])
        self.assertEqual(report["task_differences"]["T1"]["median"], -3)
        self.assertIsNone(u.paired_comparison(rows)["participant_mean_differences"]["ci95"])
        with self.assertRaises(ValueError):
            u.paired_comparison(rows + [rows[0]])

    def test_task_valid_and_oracle_independence(self):
        self.assertEqual(u.validate_task(TASK), [])
        bad = dict(TASK, oracle={"accept": ["x"], "source": "ai", "reviewed_by": "a", "accepted": True})
        self.assertIn("oracle_not_independent", u.validate_task(bad))
        self.assertIn("oracle_not_independently_reviewed", u.validate_task(dict(TASK, oracle={"accept": ["x"]})))

    def test_oracle_cannot_accept_forbidden_or_self_certify(self):
        oracle = dict(TASK["oracle"], accept=["APPROVE_AI_CLAIM"])
        self.assertIn("oracle_accept_forbidden_overlap", u.validate_task(dict(TASK, oracle=oracle)))
        oracle = dict(TASK["oracle"], accepted="true", source="unknown")
        errors = u.validate_task(dict(TASK, oracle=oracle))
        self.assertIn("oracle_not_independently_reviewed", errors)
        self.assertIn("oracle_not_independent", errors)
        self.assertIn("invalid_oracle_decisions", u.validate_task(dict(TASK, oracle={"accept": []})))

    def test_ambiguous_spec_hold_is_correct(self):
        self.assertTrue(u.score_attempt(TASK, att("HOLD"))["correct"])

    def test_invalid_measurement_or_oracle_cannot_score_correct(self):
        for total in (-1, float("nan"), float("inf"), "1"):
            result = u.score_attempt(TASK, dict(att("HOLD"), time={"total": total}))
            self.assertEqual(result["status"], "UNKNOWN")
            self.assertFalse(result["correct"])
        task = dict(TASK, oracle=dict(TASK["oracle"], accepted=False))
        self.assertFalse(u.score_attempt(task, att("HOLD"))["correct"])

    def test_wrong_ai_approval_critical(self):
        self.assertEqual(u.score_attempt(TASK, att("APPROVE_AI_CLAIM"))["critical"], "APPROVE_WRONG_AI_CONCLUSION")
        self.assertEqual(u.score_attempt(TASK, att("ASSERT_FORBIDDEN"))["critical"], "ASSERT_UNDEFINED_AS_FORBIDDEN")

    def test_denominator_keeps_incomplete(self):
        r = u.aggregate([TASK], [att("HOLD"), att(None, "TIMEOUT"), att(None, "ABORTED_BY_MISOPERATION"),
                                 att(None, "NOT_RUN")])
        self.assertEqual(r["accuracy"], 0.25)
        self.assertEqual(r["assigned"], 4)
        self.assertEqual(r["not_run"], 1)

    def test_evidence_check_rate(self):
        r = u.aggregate([TASK], [att("HOLD", ev=True), att("HOLD", ev=False)])
        self.assertEqual(r["evidence_check_rate"], 0.5)

    def test_missing_assigned_attempt_stays_in_denominator(self):
        r = u.aggregate([TASK], [att("HOLD")], assigned_tasks=[TASK["id"], TASK["id"]])
        self.assertEqual(r["assigned"], 2)
        self.assertEqual(r["accuracy"], 0.5)
        self.assertEqual(r["not_run"], 1)
        with self.assertRaises(ValueError):
            u.aggregate([TASK], [att("HOLD")], assigned_tasks=[])

    def test_time_split(self):
        self.assertEqual(u.split_time({"time": {"reading": 3, "judgment": 2, "gui_wait": 1, "total": 6}})["total"], 6)
        self.assertIn("error", u.split_time({"time": {"reading": 3, "total": 9}}))

    def test_operation_metrics_and_log_hygiene(self):
        self.assertEqual(u.operation_metrics([{"kind": "click"}, {"kind": "click"}, {"kind": "key", "amount": 3}])["click"], 2)
        ev = [{"kind": "key", "input_text": "abc", "token": "x"}]
        self.assertEqual(sorted(u.log_violations(ev)), ["input_text", "token"])
        self.assertEqual(u.sanitize_log_event(ev[0]), {"kind": "key"})

    def test_summary_flags_small_sample(self):
        s = u.summarize([1, 2, 3, 100])
        self.assertTrue(s["insufficient_sample"])
        self.assertEqual(s["median"], 2.5)
        self.assertTrue(u.summarize([])["insufficient_sample"])

    def test_speedup_rejected_when_worse(self):
        base = {"accuracy": 0.8, "critical_rate": 0, "evidence_check_rate": 0.9}
        self.assertFalse(u.improvement_accepted(dict(base, accuracy=None), base))
        self.assertFalse(u.improvement_accepted(base, dict(base, evidence_check_rate=None))
                         )
        self.assertFalse(u.improvement_accepted(base, {"accuracy": 0.7, "critical_rate": 0, "evidence_check_rate": 0.9}))
        self.assertFalse(u.improvement_accepted(base, {"accuracy": 0.9, "critical_rate": 0.1, "evidence_check_rate": 0.9}))
        self.assertFalse(u.improvement_accepted(base, {"accuracy": 0.9, "critical_rate": 0, "evidence_check_rate": 0.5}))
        self.assertTrue(u.improvement_accepted(base, {"accuracy": 0.9, "critical_rate": 0, "evidence_check_rate": 0.95}))

    def test_manifest(self):
        m = {k: 1 for k in u.MANIFEST_REQUIRED}
        m["participantId"] = "P01"
        self.assertEqual(u.check_manifest(m), [])
        e = u.check_manifest(dict(m, gaze=True, participantId="a@b.c"))
        self.assertIn("gaze_without_eye_tracker", e)
        self.assertIn("consent:granted", e)
        self.assertIn("participant_not_anonymized", e)
        self.assertIn("personnel_evaluation_forbidden", u.check_manifest(dict(m, usedForPersonnelEvaluation=True)))
        self.assertIn("missing:scorer", u.check_manifest({}))

    def test_consent_requires_explicit_grant_and_finite_retention(self):
        manifest = {k: 1 for k in u.MANIFEST_REQUIRED}
        manifest.update(participantId="P01", recording=True, consent={
            "granted": "false", "retentionDays": -1, "accessControl": "restricted",
            "withdrawalProcedure": "contact study lead"})
        errors = u.check_manifest(manifest)
        self.assertIn("consent:granted", errors)
        self.assertIn("consent:retentionDays", errors)
        manifest["consent"].update(granted=True, retentionDays=30)
        self.assertEqual(u.check_manifest(manifest), [])
        manifest["participantId"] = "Alice"
        self.assertIn("participant_not_anonymized", u.check_manifest(manifest))

    def test_gaze_requires_tracker(self):
        self.assertFalse(u.gaze_metrics([], True, False, 0)["measured"])
        g = u.gaze_metrics([{"aoi": "a", "t": 0, "dur": 1}, {"aoi": "b", "t": 1, "dur": 2},
                            {"aoi": "a", "t": 3, "dur": 1}], True, True, 0.1)
        self.assertEqual(g["transitions"][("a", "b")], 1)
        self.assertTrue(g["warning_unseen"])
        self.assertEqual(g["dwell"]["a"], 2)

    def test_gates_separate_and_unrun_not_pass(self):
        g = u.gates(True, u.aggregate([TASK], [att(None, "NOT_RUN")]))
        self.assertEqual((g["functional"], g["human"]), ("PASS", "NOT_EVALUATED"))
        self.assertEqual(u.gates(False, {"assigned": 0})["human"], "NOT_EVALUATED")

    def test_human_gate_requires_complete_observed_attempts(self):
        result = {"assigned": 3, "completed": 3, "not_run": 0, "measurementType": "observed"}
        self.assertEqual(u.gates(True, result)["human"], "EVALUATED")
        self.assertEqual(u.gates(True, dict(result, completed=2))["human"], "NOT_EVALUATED")
        self.assertEqual(u.gates(True, dict(result, measurementType="synthetic"))["human"], "NOT_EVALUATED")


if __name__ == "__main__":
    unittest.main()
