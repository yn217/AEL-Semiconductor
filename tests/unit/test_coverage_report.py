from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from coverage_report import report, summary
from sael.verification.coverage_report import _cell


class DenominatorTest(unittest.TestCase):
    def test_incomplete_large_population_never_displays_full_coverage(self):
        self.assertEqual(_cell(999999, 1000000, 'missing')['percent'], 99.99)
        self.assertEqual(_cell(1000000, 1000000, 'missing')['percent'], 100.0)

    def test_empty_and_unknown_denominators_are_distinct(self):
        self.assertEqual(_cell(0, 0, 'unknown')['state'], 'not_applicable')
        self.assertEqual(_cell(0, 0, 'unknown')['denominator'], 0)
        self.assertIsNone(_cell(0, 0, 'unknown')['percent'])
        self.assertIsNone(_cell(0, None, 'unknown')['denominator'])
        self.assertEqual(_cell(0, None, 'unknown')['state'], 'unknown')


def fixture():
    req = dict(id="REQ", kind="Requirement", lifecycle="active", verificationScope="leaf",
               applicability={"profiles": ["p"]}, acceptance=[{"id": f"AC-{i}"} for i in range(3)])
    obs = [dict(id=f"OB-{i}", kind="VerificationObligation", requirementId="REQ",
                acceptanceId=f"AC-{i}", profileId="p", applicability=state, reviewId=review)
           for i, state, review in ((0, "applicable", None), (1, "NA", "REV-NA"))]
    pattern = dict(id="PAT", kind="VerificationPattern", profiles=["p"],
                   expected=[dict(id="CP", obligationRefs=["OB-0"])])
    traces = [dict(id=key, kind="Trace", relation=relation, scope=["p"],
                   **{"from": {"id": "REQ"}, "to": {"id": target}})
              for key, relation, target in (("TR-V", "verified_by", "PAT"), ("TR-I", "implemented_by", "RTL"))]
    runs = [dict(id="RUN-1", runId="R1", profileId="p", provenance="simulation",
                 results=[dict(patternId="PAT", checkpointId="CP", status="pass")])]
    kinds = dict(Requirement=[req], VerificationObligation=obs, VerificationPattern=[pattern],
                 Trace=traces, EvidenceRun=runs)
    records = {r["id"]: r for rows in kinds.values() for r in rows}
    reviews = {key: dict(id="REV-NA" if key == "OB-1" else "REV-" + key, decision="approved")
               for key in ("REQ", "PAT", "TR-V", "TR-I", "OB-1")}
    return SimpleNamespace(records=records, profile="p", by_kind=kinds, reviews=reviews,
                           valid_traces={"TR-V", "TR-I"}, resolved=set(), runs={"RUN-1": "current"})


class CoverageReportTest(unittest.TestCase):
    def test_duplicate_logical_run_ids_cannot_merge_checkpoints(self):
        model = fixture()
        model.by_kind['VerificationPattern'][0]['expected'].append(dict(id='CP2', obligationRefs=['OB-0']))
        model.by_kind['EvidenceRun'].append(dict(id='RUN-2', runId='R1', profileId='p', provenance='simulation',
            results=[dict(patternId='PAT', checkpointId='CP2', status='pass')]))
        model.runs['RUN-2'] = 'current'
        row = report(model, run_id='R1')['rows'][0]
        self.assertFalse(row['passed'])
        self.assertEqual(row['execution']['state'], 'AMBIGUOUS')

    def test_run_denominator_is_independent_and_empty_runs_are_incomplete(self):
        model = fixture()
        for name, results in (("EMPTY", []), ("DUP", [
                dict(patternId="PAT", checkpointId="CP", status="pass"),
                dict(patternId="PAT", checkpointId="CP", status="pass")]),
                ("FAIL", [dict(patternId="PAT", checkpointId="CP", status="fail")])):
            model.by_kind["EvidenceRun"].append(dict(id=name, runId=name, profileId="p",
                provenance="simulation", results=results))
            model.runs[name] = "current"
        dims = report(model)["summary"]["dimensions"]
        self.assertEqual(dims["runs"], dict(numerator=1, denominator=4, percent=25.0))
        self.assertEqual(dims["runStates"], dict(passed=1, failed=1, ambiguous=1, incomplete=1))
        scoped = report(model, requirement_ids=["REQ"])["summary"]["dimensions"]
        self.assertEqual(scoped["runs"]["denominator"], 3)

    def test_execution_is_independent_of_implementation_and_excludes_demo_and_old_runs(self):
        model = fixture()
        model.reviews.pop("TR-I")
        for name, provenance, freshness in (("DEMO", "synthetic", "current"), ("OLD", "simulation", "stale")):
            model.by_kind["EvidenceRun"].append(dict(id=name, runId=name, profileId="p", provenance=provenance,
                results=[dict(patternId="PAT", checkpointId="CP", status="fail")]))
            model.runs[name] = freshness
        result = report(model)
        self.assertFalse(result["rows"][0]["implementation"])
        self.assertFalse(result["rows"][0]["passed"])
        self.assertEqual(result["rows"][0]["execution"]["state"], "PASS")
        self.assertEqual(result["summary"]["executionStates"]["PASS"], 1)
        model.by_kind["EvidenceRun"][0]["results"][0]["status"] = "fail"
        self.assertEqual(report(model)["rows"][0]["execution"]["state"], "FAIL")

    def test_recorded_pass_is_not_qualified_without_comparison_counts(self):
        model = fixture()
        run = model.by_kind["EvidenceRun"][0]
        audit = report(model)["summary"]["dimensions"]["checkpointAudit"]
        self.assertEqual(audit, dict(suspect=1, unverified=0, qualified=0))
        model.command_checks = {run["id"]: "matched"}
        run["results"][0].update(artifactId="LOG", span=dict(
            startLine=1, startColumn=1, endLine=1, endColumn=2))
        dims = report(model)["summary"]["dimensions"]
        self.assertEqual(dims["checkpointPass"]["numerator"], 1)
        self.assertEqual(dims["checkpointAudit"], dict(suspect=0, unverified=1, qualified=0))
        run["results"].append(dict(run["results"][0]))
        self.assertEqual(report(model)["summary"]["dimensions"]["checkpointAudit"]["unverified"], 0)

    def test_duplicate_and_synthetic_results_cannot_establish_pass(self):
        model = fixture()
        results = model.by_kind["EvidenceRun"][0]["results"]
        results.append(dict(results[0], status="fail"))
        row = report(model)["rows"][0]
        self.assertFalse(row["evaluated"])
        self.assertFalse(row["passed"])
        self.assertIn("duplicate_checkpoint_result", row["reasons"])
        self.assertIn("fail", row["reasons"])
        summary = report(model)["summary"]
        self.assertEqual(summary["dimensions"]["evidenceStates"]["ambiguous"], 1)
        self.assertEqual(summary["dimensions"]["checkpointEvidence"]["numerator"], 0)
        self.assertEqual(summary["dimensions"]["checkpointPass"]["numerator"], 0)
        self.assertEqual(summary["gaps"]["insufficient_evidence"], 1)
        model.by_kind["EvidenceRun"][0]["provenance"] = "synthetic"
        with self.assertRaises(ValueError):
            report(model, run_id="R1")

    def test_inconclusive_result_is_insufficient_evidence(self):
        model = fixture()
        model.by_kind["EvidenceRun"][0]["results"][0]["status"] = "inconclusive"
        result = report(model)
        self.assertIn("checkpoint_result_unresolved", result["rows"][0]["reasons"])
        self.assertEqual(result["summary"]["gaps"]["insufficient_evidence"], 1)
        self.assertEqual(result["summary"]["gaps"]["unexecuted"], 0)
        self.assertEqual(result["summary"]["dimensions"]["checkpointEvidence"]["numerator"], 0)

    def test_partial_checkpoint_results_are_insufficient_not_unexecuted(self):
        model = fixture()
        model.by_kind["VerificationPattern"][0]["expected"].append(dict(id="CP-2", obligationRefs=["OB-0"]))
        result = report(model)
        self.assertIn("checkpoint_evidence_missing", result["rows"][0]["reasons"])
        self.assertFalse(result["rows"][0]["passed"])
        self.assertEqual(result["summary"]["gaps"]["insufficient_evidence"], 1)
        self.assertEqual(result["summary"]["gaps"]["unexecuted"], 0)
        self.assertEqual(result["summary"]["dimensions"]["checkpointEvidence"]["denominator"], 2)

    def test_mixed_and_zero_applicable_denominators(self):
        model = fixture()
        rates = report(model)["summary"]["rates"]
        self.assertEqual(rates["applicability"], dict(numerator=2, denominator=3, percent=66.67))
        for metric in ("plan", "implementation", "evaluated", "passed"):
            self.assertEqual(rates[metric], dict(numerator=1, denominator=None, percent=None))
        self.assertIsNone(report(model)["summary"]["dimensions"]["obligations"]["percent"])
        model.by_kind["VerificationObligation"][0].update(applicability="NA", reviewId="REV-OB-0")
        model.reviews["OB-0"] = dict(id="REV-OB-0", decision="approved")
        summary_result = report(model)["summary"]
        self.assertEqual(summary_result["counts"]["na"], 2)
        self.assertEqual(summary_result["counts"]["undecided"], 1)
        self.assertEqual(summary_result["rates"]["passed"], dict(numerator=0, denominator=None, percent=None))
        model.by_kind["Requirement"] = []
        self.assertEqual(report(model)["summary"]["rates"]["applicability"],
                         dict(numerator=0, denominator=0, percent=None))

    def test_mixed_states_group_and_row_counts_match_summary(self):
        model = fixture()
        model.reviews.pop("TR-I")
        result = report(model)
        counts = result["summary"]["counts"]
        self.assertEqual((counts["applicable"], counts["na"], counts["undecided"]), (1, 1, 1))
        self.assertEqual(counts["plan"], 1)
        self.assertEqual((counts["implementation"], counts["evaluated"], counts["passed"]), (0, 0, 0))
        self.assertEqual(result["summary"]["rates"]["passed"], dict(numerator=0, denominator=None, percent=None))
        self.assertEqual(result["summary"]["gaps"]["insufficient_evidence"], 1)
        self.assertEqual(len(result["rows"]), 3)
        self.assertEqual(sum(g["counts"]["undecided"] for g in result["groups"]), counts["undecided"])
        self.assertEqual(report(model, summary_only=True)["summary"]["counts"], counts)

    def test_gap_categories_are_separate_and_empty_is_zero(self):
        model = fixture()
        zero = dict(unlinked=0, insufficient_evidence=0, unexecuted=0, failed=0)
        self.assertEqual(report(model)["summary"]["gaps"], zero)
        model.by_kind["EvidenceRun"][0]["results"][0]["status"] = "fail"
        self.assertEqual(report(model)["summary"]["gaps"], dict(zero, failed=1))
        model.by_kind["EvidenceRun"][0]["results"] = []
        self.assertEqual(report(model)["summary"]["gaps"], dict(zero, unexecuted=1))
        model.reviews.pop("TR-V")
        self.assertEqual(report(model)["summary"]["gaps"], dict(zero, unlinked=1))
        group = report(model)["groups"][0]
        self.assertIn("gaps", group)
        model.by_kind["Requirement"] = []
        result = report(model)["summary"]
        self.assertEqual(result["gaps"], zero)
        self.assertIsNone(result["rates"]["passed"]["percent"])

    def test_denominators_and_approved_na(self):
        model = fixture()
        result = report(model, "obligation")
        self.assertEqual(result["summary"]["counts"], dict(applicable=1, na=1, undecided=1,
            plan=1, implementation=1, evaluated=1, passed=1))
        self.assertEqual(result["summary"]["rates"]["applicability"]["denominator"], 3)
        self.assertEqual(summary(model), result["summary"])
        model.reviews.pop("OB-1")
        self.assertEqual(report(model)["summary"]["counts"]["undecided"], 2)

    def test_stale_unapproved_and_multiple_runs_do_not_pass(self):
        model = fixture()
        model.by_kind["EvidenceRun"].append(dict(id="RUN-2", runId="R2", profileId="p",
            provenance="simulation", results=[dict(patternId="PAT", checkpointId="CP", status="fail")]))
        model.runs["RUN-2"] = "current"
        result = report(model)
        self.assertEqual(result["summary"]["counts"]["evaluated"], 0)
        self.assertIn("fail", result["rows"][0]["reasons"])
        self.assertEqual(report(model, run_id="R2")["summary"]["counts"]["evaluated"], 1)
        self.assertEqual(report(model, run_id="R2")["summary"]["counts"]["passed"], 0)
        model.runs["RUN-1"] = "stale"
        with self.assertRaises(ValueError):
            report(model, run_id="R1")
        model.reviews.pop("TR-I")
        self.assertEqual(report(model)["summary"]["counts"]["implementation"], 0)

    def test_distinct_dimension_units_and_ambiguous_evidence(self):
        model = fixture()
        checker = dict(id="SVA", kind="Artifact", artifactKind="sva", profiles=["p"])
        trace = dict(id="TR-C", kind="Trace", relation="observed_by", scope=["p"],
                     **{"from": {"id": "PAT", "fieldId": "CP"}, "to": {"id": "SVA"}})
        model.by_kind["Artifact"] = [checker]
        model.by_kind["Trace"].append(trace)
        model.records.update(SVA=checker, **{"TR-C": trace})
        model.reviews.update({k: dict(decision="approved") for k in ("SVA", "TR-C")})
        model.valid_traces.add("TR-C")
        dims = report(model)["summary"]["dimensions"]
        self.assertEqual(dims["obligations"], dict(numerator=1, denominator=None, percent=None))
        for key in ("patterns", "checkers", "checkpointEvidence", "checkpointPass"):
            self.assertEqual(dims[key], dict(numerator=1, denominator=1, percent=100.0))
        model.by_kind["EvidenceRun"].append(dict(id="RUN-2", runId="R2", profileId="p",
            provenance="simulation", results=[dict(patternId="PAT", checkpointId="CP", status="fail")]))
        model.runs["RUN-2"] = "current"
        dims = report(model)["summary"]["dimensions"]
        self.assertEqual(dims["evidenceStates"]["ambiguous"], 1)
        self.assertEqual(dims["checkpointPass"]["numerator"], 0)
        self.assertEqual(report(model, run_id="R2")["summary"]["dimensions"]["evidenceStates"]["failed"], 1)
        model.by_kind["Requirement"] = []
        model.by_kind["Artifact"] = []
        self.assertIsNone(report(model)["summary"]["dimensions"]["checkers"]["percent"])

    def test_zero_denominator_is_null(self):
        model = fixture()
        model.by_kind["Requirement"] = []
        self.assertIsNone(report(model)["summary"]["rates"]["passed"]["percent"])

    def test_pattern_groups_do_not_borrow_another_patterns_pass(self):
        model = fixture()
        pattern = dict(id="PAT-2", kind="VerificationPattern", profiles=["p"],
                       expected=[dict(id="CP-2", obligationRefs=["OB-0"])])
        trace = dict(id="TR-V2", kind="Trace", relation="verified_by", scope=["p"],
                     **{"from": {"id": "REQ"}, "to": {"id": "PAT-2"}})
        model.by_kind["VerificationPattern"].append(pattern)
        model.by_kind["Trace"].append(trace)
        model.records.update({"PAT-2": pattern, "TR-V2": trace})
        model.reviews.update({key: dict(id="REV-" + key, decision="approved") for key in ("PAT-2", "TR-V2")})
        model.valid_traces.add("TR-V2")
        groups = {g["id"]: g for g in report(model, "pattern")["groups"]}
        self.assertEqual(groups["PAT"]["counts"]["passed"], 1)
        self.assertEqual(groups["PAT-2"]["counts"]["passed"], 0)
        model.reviews.pop("PAT-2")
        groups = {g["id"]: g for g in report(model, "pattern")["groups"]}
        self.assertEqual(groups["PAT-2"]["counts"]["plan"], 0)

    def test_partial_checkpoint_mapping_and_deprecated_obligation(self):
        model = fixture()
        model.by_kind["VerificationPattern"][0]["expected"].append(dict(id="CP-2", obligationRefs=["OB-0"]))
        model.by_kind["Trace"][0]["to"]["fieldId"] = "CP"
        self.assertEqual(report(model)["summary"]["counts"]["plan"], 0)
        model.by_kind["VerificationObligation"][0]["lifecycle"] = "deprecated"
        self.assertEqual(report(model)["summary"]["counts"]["applicable"], 0)


if __name__ == "__main__":
    unittest.main()
