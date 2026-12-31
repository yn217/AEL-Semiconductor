from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from design_space_study import enumerate_candidates, evaluate, roofline_upper_bound

COND = dict(scenarioRef="S1", fidelity="L0", modelVersion="m1", seed=1, inputRevision="r1")
STUDY = dict(id="ST", revision=1, condition=COND,
             axes=[dict(id="bw", unit="GB/s", values=[32, 64]), dict(id="units", unit="count", values=[4, 8])],
             objectives=[dict(metric="tops", direction="max"), dict(metric="area", direction="min")],
             constraints=[dict(metric="area", operator="<=", limit=10)])


def rec(tops, area, cond=COND):
    return dict(condition=cond, metrics=dict(tops=tops, area=area))


class DesignSpaceStudyTest(unittest.TestCase):
    def test_roofline_synthetic(self):
        self.assertEqual(roofline_upper_bound(4e12, 32e9, 64), 2.048e12)
        self.assertEqual(roofline_upper_bound(4e12, 64e9, 64), 4e12)
        with self.assertRaises(ValueError):
            roofline_upper_bound(-1, 1, 1)

    def test_enumerate(self):
        self.assertEqual(len(enumerate_candidates(STUDY)), 4)

    def test_pareto_and_unknown(self):
        m = {"bw=32|units=4": rec(2, 5), "bw=32|units=8": rec(3, 6), "bw=64|units=4": rec(2, 7),
             "bw=64|units=8": rec(None, 8)}
        r = evaluate(STUDY, m)
        self.assertEqual(r["paretoFront"], ["bw=32|units=4", "bw=32|units=8"])
        d = {x["candidateRef"]: x for x in r["results"]}
        self.assertEqual(d["bw=64|units=4"]["pareto"], "dominated")
        self.assertEqual(d["bw=64|units=8"]["status"], "partial")
        self.assertEqual(r["unjudged"], ["bw=64|units=8"])

    def test_constraint_fail_and_missing(self):
        r = evaluate(STUDY, {"bw=32|units=4": rec(2, 11)})
        self.assertEqual(r["paretoFront"], [])
        self.assertEqual(len(r["unjudged"]), 3)
        self.assertEqual(r["infeasible"], ["bw=32|units=4"])
        d = {x["candidateRef"]: x for x in r["results"]}
        self.assertEqual(d["bw=32|units=8"]["status"], "not_run")
        self.assertEqual(d["bw=32|units=4"]["constraintResults"][0]["result"], "fail")

    def test_stale_condition(self):
        r = evaluate(STUDY, {"bw=32|units=4": rec(2, 5, dict(COND, seed=2))})
        self.assertEqual(r["results"][0]["status"], "stale")
        self.assertEqual(r["paretoFront"], [])

    def test_extra_evaluation_conditions_are_fenced(self):
        study = dict(STUDY, condition=dict(COND, pvt="ss", load="idle"))
        measured = dict(COND, pvt="ff", load="idle")
        r = evaluate(study, {"bw=32|units=4": rec(2, 5, measured)})
        self.assertEqual(r["results"][0]["status"], "stale")
        self.assertEqual(r["results"][0]["measurementCondition"]["pvt"], "ff")
        self.assertFalse(r["results"][0]["conditionMatch"])
        self.assertEqual(r["paretoFront"], [])

    def test_missing_measurement_and_incompatible_constraint_are_unknown(self):
        study = dict(STUDY, constraints=[dict(metric="area", operator="<=", limit=10,
                                               scenarioRef="S2", requiredFidelity="L3")])
        result = evaluate(study, {"bw=32|units=4": dict(condition=COND),
                                  "bw=32|units=8": rec(3, 6)})
        rows = {r["candidateRef"]: r for r in result["results"]}
        self.assertEqual(rows["bw=32|units=4"]["metrics"], {"area": None, "tops": None})
        self.assertEqual(rows["bw=32|units=8"]["constraintStatus"], "unknown")
        self.assertEqual(rows["bw=32|units=8"]["status"], "partial")
        self.assertEqual(result["paretoFront"], [])
        self.assertEqual(len(result["unjudged"]), 4)

    def test_matching_constraint_scope_is_evaluated(self):
        study = dict(STUDY, constraints=[dict(metric="area", operator="<=", limit=10,
                                               scenarioRef="S1", requiredFidelity="L0")])
        result = evaluate(study, {"bw=32|units=4": rec(2, 5), "bw=32|units=8": rec(4, 12)})
        self.assertEqual(result["paretoFront"], ["bw=32|units=4"])
        self.assertEqual(result["infeasible"], ["bw=32|units=8"])
        self.assertEqual(result["results"][0]["constraintStatus"], "pass")

    def test_duplicate_objective_is_rejected(self):
        study = dict(STUDY, objectives=[dict(metric="area", direction="min"), dict(metric="area", direction="max")])
        with self.assertRaisesRegex(ValueError, "Duplicate objective"):
            enumerate_candidates(study)

    def test_known_constraint_failure_is_separate_from_missing_measurements(self):
        result = evaluate(STUDY, {"bw=32|units=4": rec(None, 11)})
        row = result["results"][0]
        self.assertEqual((row["status"], row["constraintStatus"], row["pareto"]),
                         ("partial", "fail", "infeasible"))
        self.assertNotIn(row["candidateRef"], result["unjudged"])

    def test_invalid_measurement_conditions_are_stale(self):
        result = evaluate(STUDY, {"bw=32|units=4": rec(2, 5, dict(COND, temperature=float("nan")))})
        self.assertEqual(result["results"][0]["status"], "stale")
        self.assertEqual(result["paretoFront"], [])

    def test_errors(self):
        for bad in (dict(STUDY, axes=STUDY["axes"][:1]), dict(STUDY, condition={}),
                    dict(STUDY, objectives=[]),
                    dict(STUDY, constraints=[dict(metric="a", operator="~", limit=1)])):
            with self.assertRaises(ValueError):
                enumerate_candidates(bad)
        with self.assertRaises(ValueError):
            evaluate(STUDY, {"nope": rec(1, 1)})


class CandidateIdentityTest(unittest.TestCase):
    def test_scoped_runs_bind_study_units_and_revision(self):
        from sael.analysis.design_space_study import candidate_fingerprint, evaluate_scoped
        study = dict(STUDY, metricUnits=dict(tops="count", area="mm2"))
        candidate = enumerate_candidates(study)[0]
        run = dict(candidateFingerprint=candidate_fingerprint(study, candidate), runRef="RUN-1",
                   runStatus="completed", inputRevision="r1", condition=COND,
                   metrics=dict(tops=dict(value=2, unit="count"), area=dict(value=5000000, unit="um2")))
        result = evaluate_scoped(study, {candidate["id"]: run})
        self.assertEqual(result["results"][0]["metrics"]["area"], 5)
        stale = evaluate_scoped(dict(study, revision=2), {candidate["id"]: run})
        self.assertEqual(stale["results"][0]["status"], "not_run")
        bad = dict(run, metrics=dict(run["metrics"], area=dict(value=5, unit="ns")))
        self.assertEqual(evaluate_scoped(study, {candidate["id"]: bad})["results"][0]["constraintStatus"], "unknown")

    def test_candidate_limit(self):
        axes = [dict(id="a", unit="count", values=list(range(17))),
                dict(id="b", unit="count", values=list(range(16)))]
        with self.assertRaisesRegex(ValueError, "Candidate limit"):
            enumerate_candidates(dict(STUDY, axes=axes))

    def test_distinct_typed_values_cannot_overwrite_candidate_ids(self):
        study = dict(axes=[dict(id="depth", unit="entries", values=[1, "1"]),
                           dict(id="width", unit="bits", values=[8])],
                     condition=dict(scenarioRef="s", fidelity="L0", modelVersion="v1", inputRevision="r1"),
                     objectives=[dict(metric="area", direction="min")])
        with self.assertRaisesRegex(ValueError, "IDs collide"):
            enumerate_candidates(study)


if __name__ == "__main__":
    unittest.main()

