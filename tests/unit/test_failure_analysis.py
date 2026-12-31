from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import failure_analysis as fa
import failure_analysis_model as fm

SESSION = dict(snapshotId="S1", profileId="P", runId="R1")
RUN = dict(runId="R1", snapshotId="S1", profileId="P", freshness="current", provenance="tool")
ROW = dict(status="fail", checkpointRef="CP-SB", instanceRef="top.sb", eventTime=100, expected=5, actual=4,
           logAnchorRefs=["L1"], waveRefs=["W1"])
SCOPE = dict(snapshotId="S1", profileId="P")
EVENTS = [dict(SCOPE, runId="R1", checkpointRef="CP-PTR", instanceRef="top.ptr", eventTime=50),
          dict(SCOPE, runId="R2", checkpointRef="CP-X", instanceRef="top.ptr", eventTime=10),
          dict(SCOPE, runId="R1", checkpointRef="CP-LATE", instanceRef="top.late", eventTime=200)]
GRAPH = {"top.sb": ["top.ptr"], "top.ptr": ["top.sb"]}


def path_edge(src, dst, kind="data", selection="whole", certainty="exact"):
    def endpoint(instance):
        return dict(instanceRef=instance, portOrSignalRef="sig", selection=dict(kind=selection))
    return dict(dependencyRef=f"{src}->{dst}", fromEndpoint=endpoint(src), toEndpoint=endpoint(dst), kind=kind,
                guardRefs=[], certainty=certainty, boundary=None, sourceSpans=[])


class FailureAnalysisTest(unittest.TestCase):
    def test_null_known_value_is_unavailable(self):
        row = dict(ROW, actual=dict(state='known', value=None))
        self.assertEqual(fa.restore_failure(row, 'R1')['actual'], dict(state='unavailable'))

    def test_scoped_evidence_and_foreign_mismatch_are_excluded(self):
        foreign = dict(runId="R2", snapshotId=SESSION["snapshotId"], profileId=SESSION["profileId"],
                       values={"W1": {100: 4}})
        events = [dict(EVENTS[0], profileId="other")]
        result = fa.analyze(SESSION, RUN, ROW, events, GRAPH, foreign, {"L1": {100: 4}})
        self.assertEqual(result["mismatches"], [])
        self.assertIn("wave", result["verification"]["missingEvidence"])

    def test_freshness_blocks(self):
        for change, reason in ((dict(freshness="stale"), "run_stale"), (dict(snapshotId="S0"), "snapshot_mismatch"),
                               (dict(profileId="Q"), "profile_mismatch"), (dict(provenance="synthetic"), "synthetic_run"),
                               (dict(runId="R2"), "run_mismatch")):
            ok, reasons = fa.check_freshness(SESSION, dict(RUN, **change))
            self.assertFalse(ok)
            self.assertIn(reason, reasons)
        self.assertEqual(fa.analyze(SESSION, None, ROW, EVENTS, GRAPH)["state"], "blocked")
        self.assertTrue(fa.check_freshness(SESSION, RUN)[0])

    def test_restore_unknown_and_non_fail(self):
        f = fa.restore_failure(dict(status="fail", checkpointRef="C"), "R1")
        self.assertEqual((f["expected"], f["actual"], "eventTime" in f),
                         ({"state": "unavailable"}, {"state": "unavailable"}, False))
        self.assertEqual(fa.restore_failure(ROW, "R1")["actual"], {"state": "known", "value": 4})
        with self.assertRaises(ValueError):
            fa.restore_failure(dict(ROW, status="pass"), "R1")

    def test_same_run_only_and_relation(self):
        m = fa.prior_mismatches(fa.restore_failure(ROW, "R1"), EVENTS)
        self.assertEqual([(e["checkpointRef"], e["relation"]) for e in m], [("CP-PTR", "before"), ("CP-LATE", "after")])
        f = fa.restore_failure(dict(ROW, eventTime=None), "R1")
        self.assertEqual({e["relation"] for e in fa.prior_mismatches(f, EVENTS)}, {"unknown"})

    def test_same_checkpoint_other_instance_kept(self):
        other = dict(EVENTS[0], checkpointRef="CP-SB", instanceRef="top.other", eventTime=10)
        m = fa.prior_mismatches(fa.restore_failure(ROW, "R1"), [other])
        self.assertEqual([(e["instanceRef"], e["relation"]) for e in m], [("top.other", "before")])

    def test_same_time_different_transaction_or_phase_is_not_the_failure_itself(self):
        failure = dict(fa.restore_failure(ROW, "R1"), transactionId="TX1", samplePhase="post")
        event = dict(failure, id="M1")
        events = [event, dict(event, id="M2", transactionId="TX2"),
                  dict(event, id="M3", samplePhase="pre")]
        result = fa.prior_mismatches(failure, events)
        self.assertEqual([(e["id"], e["relation"]) for e in result],
                         [("M2", "same_time"), ("M3", "same_time")])

    def test_upstream_cycle_safe(self):
        self.assertEqual(fa.upstream_paths(GRAPH, "top.sb"), {"top.ptr": ["top.sb", "top.ptr"]})
        self.assertEqual(fa.upstream_paths({}, "x"), {})

    def test_verify_missing_wave_is_missing_evidence(self):
        f = fa.restore_failure(ROW, "R1")
        v = fa.verify_values(f, None, {"L1": {100: 4}})
        self.assertIn("wave", v["missingEvidence"])
        v = fa.verify_values(f, {"W1": {100: 3}}, {"L1": {100: 4}})
        self.assertEqual([c["result"] for c in v["checks"]], ["differs", "match"])
        v = fa.verify_values(f, {"W1": {}}, {"L1": {100: 4}})
        self.assertIn("W1", v["missingEvidence"])

    def test_candidates_not_confirmed_and_checker_kept(self):
        r = fa.analyze(SESSION, RUN, ROW, EVENTS, GRAPH, {"W1": {100: 4}}, {"L1": {100: 4}})
        self.assertEqual(r["failure"]["checkpointRef"], "CP-SB")
        self.assertEqual(r["mismatches"][0]["checkpointRef"], "CP-PTR")
        self.assertTrue(all(c["reviewState"] == "candidate" for c in r["candidates"]))
        self.assertIn("checker_error", [c["hypothesis"] for c in r["candidates"]])
        self.assertEqual(r["candidates"][0]["upstreamRefs"], ["top.ptr"])
        self.assertEqual(r["failure"]["classification"], "unknown")
        self.assertEqual(r["reproduction"], "requires_explicit_63_operation")

    def test_later_mismatch_has_counter_evidence_and_missing_wave(self):
        r = fa.analyze(SESSION, RUN, ROW, EVENTS, {"top.sb": ["top.late"]}, None, None)
        c = r["candidates"][0]
        self.assertIn("mismatch_not_earlier:after", c["counterEvidenceRefs"])
        self.assertIn("wave", c["missingEvidenceRefs"])

    def test_human_classification(self):
        c = fa.classify(dict(hypothesis="h", reviewState="candidate"), "rtl", "yn217")
        self.assertEqual((c["reviewState"], "classification" in c), ("human_classified", False))
        self.assertEqual(fa.classify(dict(checkpointRef="CP-1"), "verification_env", "yn217")["classification"], "検証環境")
        self.assertEqual(fa.classify({}, "undetermined", "a")["reviewState"], "undetermined")
        with self.assertRaises(ValueError):
            fa.classify({}, "bogus", "a")
        with self.assertRaises(ValueError):
            fa.classify({}, "rtl", "")


class ProcedureGapTest(unittest.TestCase):
    def test_change_point_held_value_matches_at_event_time(self):
        v = fa.verify_values(fa.restore_failure(ROW, "R1"), {"W1": {50: 3, 90: 4}}, {"L1": {100: 4}})
        self.assertEqual([c["result"] for c in v["checks"]], ["match", "match"])
        self.assertEqual(v["missingEvidence"], [])

    def test_change_point_without_prior_change_is_unknown(self):
        v = fa.verify_values(fa.restore_failure(ROW, "R1"), {"W1": {150: 4}}, {"L1": {100: 4}})
        self.assertEqual(v["checks"][0]["result"], "unknown")
        self.assertIn("W1", v["missingEvidence"])

    def test_demo_and_incomplete_manifest_blocked(self):
        for prov in ("demo", "DEMO", "synthetic"):
            self.assertFalse(fa.check_freshness(SESSION, dict(RUN, provenance=prov))[0])
        ok, reasons = fa.check_freshness(dict(snapshotId=None, profileId="P", runId="R1"), dict(RUN, snapshotId=None))
        self.assertFalse(ok)
        self.assertIn("manifest_missing_snapshotId", reasons)
        self.assertIn("manifest_missing_runId", fa.check_freshness(SESSION, dict(RUN, runId=""))[1])

    def test_graph_from_path_edges_integration(self):
        edges = [path_edge("top.ptr", "top.model_loader", "data"),
                 path_edge("top.model_loader", "top.sb", "control"),
                 path_edge("top.sb", "top.ptr", "clock")]
        self.assertEqual(fa.build_dependency_graph(edges)["top.sb"], ["top.model_loader"])
        self.assertEqual(fa.upstream_paths(edges, "top.sb")["top.ptr"], ["top.sb", "top.model_loader", "top.ptr"])
        r = fa.analyze(SESSION, RUN, ROW, EVENTS, edges)
        up = [c for c in r["candidates"] if c["hypothesis"] == "upstream_mismatch"]
        self.assertEqual(up[0]["dependencyPaths"], ["top.sb -> top.model_loader -> top.ptr"])

    def test_bad_path_edges_rejected(self):
        bad_kind = path_edge("a", "b", "dynamic")
        no_to = dict(path_edge("a", "b"))
        del no_to["toEndpoint"]
        empty_instance = path_edge("", "b")
        dynamic_exact = path_edge("a", "b", selection="dynamic")
        for bad in (bad_kind, no_to, empty_instance, dynamic_exact, "x"):
            with self.assertRaises(ValueError):
                fa.build_dependency_graph([bad])
        self.assertEqual(fa.build_dependency_graph([path_edge("a", "b", selection="dynamic", certainty="unknown")]),
                         {"b": ["a"]})

    def test_restore_from_evidence_row(self):
        item = dict(runId="R1", status="fail", artifactId="A1", reason="mismatch", actual=4, eventTime=100)
        f = fa.restore_from_evidence(item, "CP-SB", expected=5)
        self.assertEqual((f["expected"], f["actual"], f["eventTime"]),
                         ({"state": "known", "value": 5}, {"state": "known", "value": 4}, 100))
        self.assertEqual(fm.check_failure_event(f), [])
        bare = fa.restore_from_evidence(dict(runId="R1", status="fail", artifactId="A1"), "CP-SB")
        self.assertEqual((bare["expected"], bare["actual"], "eventTime" in bare),
                         ({"state": "unavailable"}, {"state": "unavailable"}, False))
        with self.assertRaises(ValueError):
            fa.restore_from_evidence(dict(runId="R1", status="pass"), "CP-SB")

    def test_uncertain_dependency_and_guard_stay_undetermined(self):
        def upstream(edge):
            return [c for c in fa.analyze(SESSION, RUN, ROW, EVENTS, [edge], {"W1": {100: 4}}, {"L1": {100: 4}})["candidates"]
                    if c["hypothesis"] == "upstream_mismatch"][0]
        unknown = upstream(path_edge("top.ptr", "top.sb", certainty="unknown"))
        self.assertIn("dependency_certainty:unknown:top.ptr->top.sb", unknown["missingEvidenceRefs"])
        guarded = upstream(dict(path_edge("top.ptr", "top.sb"), guardRefs=["G1"]))
        self.assertIn("guard:G1:top.ptr->top.sb", guarded["missingEvidenceRefs"])
        self.assertEqual(upstream(path_edge("top.ptr", "top.sb"))["missingEvidenceRefs"], [])

    def test_rerun_history_and_request(self):
        r = fa.analyze(SESSION, RUN, ROW, EVENTS, GRAPH)
        self.assertEqual(r["reproductionRequest"]["state"], "not_executed")
        h = fa.record_rerun([r["failure"]], dict(runId="R3", status="pass"))
        self.assertEqual([x["runId"] for x in h], ["R1", "R3"])
        self.assertEqual(h[0]["actual"], {"state": "known", "value": 4})
        for bad in (dict(runId="R1", status="pass"), dict(runId="R4"), dict(status="pass")):
            with self.assertRaises(ValueError):
                fa.record_rerun(h, bad)

    def test_restored_failure_matches_contract(self):
        self.assertEqual(fm.check_failure_event(fa.restore_failure(ROW, "R1")), [])
        self.assertEqual(fm.check_failure_event(fa.restore_failure(dict(status="fail", checkpointRef="C"), "R1")), [])

    def test_navigation_links_skip_unknown(self):
        f = fa.restore_failure(dict(status="fail", checkpointRef="C"), "R1")
        links = fa.navigation_links(f)
        self.assertEqual([x["ref"] for x in links["forward"]], ["C"])
        full = fa.navigation_links(fa.restore_failure(ROW, "R1"))
        self.assertEqual([x["kind"] for x in full["backward"]], ["checkpoint", "instance", "log", "wave"])


from failure_analysis import build_view

S = dict(id="DS-1", snapshotId="SNAP-1", profileId="default", runId="RUN-2")
SC = dict(snapshotId="SNAP-1", profileId="default")


def fail(run="RUN-2", time=100, **kw):
    return dict(dict(runId=run, snapshotId="SNAP-1", profileId="default", checkpointRef="CP-1",
                     expected="1", actual="0", eventTime=time), **kw)


class FailureViewTest(unittest.TestCase):
    def test_missing_or_different_width_observations_are_unknown(self):
        self.assertEqual(fa.compare_observed(None, None), "unknown")
        self.assertEqual(fa.compare_observed("01", "0001"), "unknown")
        self.assertEqual(fa.compare_observed("0x", "0x"), "unknown")
        self.assertEqual(fa.compare_observed("01", "00"), "differs")

    def test_cluster_keeps_sampling_context_and_unknown_values_separate(self):
        base = dict(fail(), instanceRef="top.a", checkerId="CHK", condition="write", samplePhase="post")
        events = [dict(base, id="F1"), dict(base, id="F2", samplePhase="pre"),
                  dict(base, id="F3", checkerId="OTHER"), dict(base, id="F4", transactionId="T2"),
                  dict(base, id="F5", actual={"state": "unavailable"}),
                  dict(base, id="F6", actual={"state": "unavailable"})]
        self.assertEqual(build_view(S, events, [], [])["failureClusters"], [])

    def test_repeated_signatures_are_candidates_and_keep_each_failure(self):
        events = [dict(fail(time=10), id="F1", instanceRef="top.a", classification="RTL"),
                  dict(fail(time=20), id="F2", instanceRef="top.a", classification="RTL"),
                  dict(fail(time=30), id="F3", instanceRef="top.b", classification="RTL"),
                  dict(fail(time=40), id="F4", instanceRef=None, classification="RTL")]
        view = build_view(S, events, [], [])
        self.assertEqual([r["eventId"] for r in view["reportedFailures"]], ["F1", "F2", "F3", "F4"])
        self.assertEqual([g["indices"] for g in view["failureClusters"]], [[0, 1]])
        self.assertEqual(view["failureClusters"][0]["instanceRef"], "top.a")

    def test_first_mismatch_and_reported_fail_are_separate(self):
        mm = [dict(id="MM-B", runId="RUN-2", eventTime=50, **SC), dict(id="MM-A", runId="RUN-2", eventTime=20, **SC)]
        v = build_view(S, [fail()], mm, [])
        self.assertEqual(v["firstObservedMismatch"]["mismatchRefs"], ["MM-A"])
        self.assertEqual(v["reportedFailures"][0]["eventTime"], 100)
        self.assertEqual(v["reportedFailures"][0]["suggestedWindow"],
                         dict(start=90, end=110, runId="RUN-2", margin=10))
        self.assertEqual(v["waveRanges"], [dict(start=90, end=110, runId="RUN-2", margin=10)])

    def test_mismatch_order_requires_a_common_time_basis(self):
        mm = [dict(id="A", runId="RUN-2", eventTime=10, clockDomain="clk_a", **SC),
              dict(id="B", runId="RUN-2", eventTime=2, clockDomain="clk_b", **SC)]
        first = build_view(S, [fail()], mm, [])["firstObservedMismatch"]
        self.assertEqual(first["state"], "unknown")
        self.assertEqual(len(first["timeGroups"]), 2)
        failure = dict(fa.restore_failure(dict(ROW, clockDomain="clk_a"), "RUN-2"))
        self.assertEqual(fa.prior_mismatches(failure, [mm[1]])[0]["relation"], "unknown")
        for m in mm:
            m.update(timebaseId="global", timeUnit="ns")
        first = build_view(S, [fail()], mm, [])["firstObservedMismatch"]
        self.assertEqual(first["mismatchRefs"], ["B"])
        mm[0]["samplePhase"] = "pre"
        self.assertEqual(build_view(S, [fail()], mm, [])["firstObservedMismatch"]["state"], "unknown")

    def test_first_observations_keep_evidence_and_tied_times(self):
        mm = [dict(id="M2", runId="RUN-2", eventTime=20, waveRefs=["W1"], actual=4, **SC),
              dict(id="M1", runId="RUN-2", eventTime=20, logAnchorRefs=["L1"], **SC),
              dict(id="M3", runId="OTHER", eventTime=1, **SC)]
        first = build_view(S, [fail()], mm, [])["firstObservedMismatch"]
        self.assertEqual([m["id"] for m in first["observations"]], ["M1", "M2"])
        self.assertEqual(first["observations"][1]["waves"], ["W1"])
        self.assertEqual(first["observations"][1]["actual"], {"state": "known", "value": 4})
        self.assertEqual(first["observations"][1]["suggestedWindows"][0]["start"], 10)

    def test_unknown_without_time_or_mismatch(self):
        self.assertEqual(build_view(S, [fail()], [], [])["firstObservedMismatch"]["state"], "unknown")
        v = build_view(S, [fail(time=None)], [dict(id="M", runId="RUN-2", **SC)], [])
        self.assertEqual(v["firstObservedMismatch"]["state"], "unknown")
        self.assertEqual(v["waveRanges"], [])

    def test_insufficient_candidates_not_confirmed(self):
        base = dict(SC, failureRef="F", reviewState="approved", observedMismatchRefs=["M"])
        cs = [dict(base, id="1"), dict(base, id="2", missingEvidenceRefs=["log"]),
              dict(base, id="3", observedMismatchRefs=[]), dict(base, id="4", reviewState="draft")]
        got = [c["displayState"] for c in build_view(S, [fail(id="F")], [dict(id="M", runId="RUN-2", eventTime=5, **SC)], cs)["causalCandidates"]]
        self.assertEqual(got, ["confirmed", "insufficient_evidence", "insufficient_evidence", "unreviewed"])

    def test_approved_candidate_with_unresolved_refs_is_unresolved(self):
        base = dict(SC, reviewState="approved", observedMismatchRefs=["M"], failureRef="F", missingEvidenceRefs=[])
        cs = [dict(base, id="1", failureRef="NO-SUCH"), dict(base, id="2", observedMismatchRefs=["NO-SUCH"])]
        got = [c["displayState"] for c in build_view(S, [fail(id="F")], [dict(id="M", runId="RUN-2", eventTime=5, **SC)], cs)["causalCandidates"]]
        self.assertEqual(got, ["unresolved", "unresolved"])

    def test_other_run_and_profile_not_mixed_and_history_kept(self):
        v = build_view(S, [fail("RUN-1"), fail(), fail(profileId="other")],
                       [dict(id="X", runId="RUN-1", eventTime=1)], [dict(id="C", profileId="other")])
        self.assertEqual(len(v["priorRunFailures"]), 1)
        self.assertEqual(len(v["reportedFailures"]), 1)
        self.assertEqual(v["firstObservedMismatch"]["state"], "unknown")
        self.assertEqual(len(v["excluded"]), 3)
        self.assertEqual(v["causalCandidates"], [])

    def test_record_without_scope_is_not_matched(self):
        record = fail()
        del record["snapshotId"]
        v = build_view(S, [record], [], [])
        self.assertEqual(v["reportedFailures"], [])
        self.assertEqual(len(v["excluded"]), 1)

    def test_missing_required_field_rejected(self):
        with self.assertRaises(ValueError):
            build_view(S, [dict(runId="RUN-2")], [], [])


if __name__ == "__main__":
    unittest.main()
