import copy
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
from threading import Thread
from types import SimpleNamespace
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import change_impact


def snapshot(records, sources, name):
    digests = {key: hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
               for key, value in records.items()}
    return SimpleNamespace(root="project", profile="default", snapshot_id=name, records=records,
                           record_digests=digests, sources={k: SimpleNamespace(hash=v) for k, v in sources.items()},
                           resolved=set(records))


class DeterministicImpactTest(unittest.TestCase):
    def setUp(self):
        self.records = {
            "RTL": dict(kind="Artifact"), "SPEC": dict(kind="Artifact"),
            "A": dict(kind="Anchor", artifact="RTL"), "B": dict(kind="Anchor", artifact="RTL"),
            "S": dict(kind="Anchor", artifact="SPEC"),
            "R": dict(kind="Requirement", sourceAnchors=["S"]),
            "OTHER": dict(kind="Requirement", sourceAnchors=[]),
            "T": dict(kind="Trace", **{"from": {"id": "R"}, "to": {"id": "RTL"}}, anchors=[{"anchorId": "A"}]),
            "T2": dict(kind="Trace", **{"from": {"id": "OTHER"}, "to": {"id": "RTL"}}, anchors=[{"anchorId": "B"}]),
            "P": dict(kind="VerificationPattern", requirements=["R"]),
            "E": dict(kind="EvidenceRun", results=[{"patternId": "P"}], artifacts=[]),
        }
        self.baseline = snapshot(self.records, {"RTL": "old", "SPEC": "same"}, "old")

    def test_source_change_reaches_links_requirements_patterns_and_evidence(self):
        current = snapshot(copy.deepcopy(self.records), {"RTL": "new", "SPEC": "same"}, "new")
        rows = {r["id"]: r for r in change_impact.compare(self.baseline, current)}
        self.assertEqual(rows["RTL"]["change"], "source_changed")
        for key in ("A", "T", "R", "P", "E", "OTHER"):
            self.assertEqual(rows[key]["change"], "review_candidate")
            self.assertEqual(rows[key]["root"], "RTL")

    def test_removed_trace_preserves_old_path_without_expanding_shared_artifact(self):
        records = copy.deepcopy(self.records)
        del records["T"]
        current = snapshot(records, {"RTL": "old", "SPEC": "same"}, "new")
        rows = {r["id"]: r for r in change_impact.compare(self.baseline, current)}
        self.assertEqual(rows["T"]["change"], "removed")
        self.assertFalse(rows["T"]["present"])
        self.assertIn("R", rows)
        self.assertNotIn("OTHER", rows)
        self.assertNotIn("B", rows)
        page = change_impact.page(self.baseline, current, 0, 2)
        self.assertEqual(len(page["items"]), 2)
        self.assertEqual(page["total"], len(rows))

    def test_explanation_retains_removed_edge_and_versions(self):
        records = copy.deepcopy(self.records)
        del records["T"]
        current = snapshot(records, {"RTL": "old", "SPEC": "same"}, "new")
        rows = change_impact.compare(self.baseline, current)
        explained = {r["id"]: r for r in change_impact.explain_page(rows, 0)}
        path = explained["R"]["dependencyPath"]
        self.assertFalse(path["truncated"])
        self.assertEqual(path["steps"][-1], dict(source="T", target="R", reason="trace_owner", versions=["before"]))

    def test_anchor_text_and_surrounding_context_are_distinguished(self):
        records = copy.deepcopy(self.records)
        for key in ("A", "B"):
            records[key]["locator"] = dict(type="range", textHash="original-" + key)
        baseline = snapshot(records, {"RTL": "old", "SPEC": "same"}, "old")
        updated = copy.deepcopy(records)
        updated["B"]["locator"]["textHash"] = "changed-B"
        current = snapshot(updated, {"RTL": "new", "SPEC": "same"}, "new")
        current.resolved.remove("B")
        rows = {r["id"]: r for r in change_impact.compare(baseline, current)}
        self.assertEqual(rows["A"]["anchorTextState"], "unchanged")
        self.assertEqual(rows["A"]["reason"], "source_context")
        self.assertEqual(rows["B"]["anchorTextState"], "unresolved")
        current.resolved.add("B")
        rows = {r["id"]: r for r in change_impact.compare(baseline, current)}
        self.assertEqual(rows["B"]["anchorTextState"], "changed")
        self.assertIn("T", rows)  # Context still requires review.

    def test_checkpoint_scope_uses_obligation_and_run_links(self):
        records = copy.deepcopy(self.records)
        records.update({
            "O1": dict(kind="VerificationObligation", requirementId="R"),
            "O2": dict(kind="VerificationObligation", requirementId="OTHER"),
        })
        records["P"]["requirements"] = ["R", "OTHER"]
        records["P"]["expected"] = [
            dict(id="CP1", obligationRefs=["O1"]), dict(id="CP2", obligationRefs=["O2"]),
            dict(id="CP3", obligationRefs=[])]
        records["E"]["results"] = [dict(patternId="P", checkpointId="CP1", status="pass")]
        records["E"]["provenance"] = "real"
        baseline = snapshot(records, {"RTL": "old", "SPEC": "same"}, "old")
        updated = copy.deepcopy(records)
        updated["R"]["title"] = "changed requirement"
        current = snapshot(updated, {"RTL": "old", "SPEC": "same"}, "new")
        baseline.runs = {"E": "current"}
        current.runs = {"E": "stale"}
        rows = {r["id"]: r for r in change_impact.compare(baseline, current)}
        review = rows["P"]["checkpointReview"]
        self.assertEqual([(c["id"], c["scope"]) for c in review["items"]],
                         [("CP1", "linked"), ("CP3", "unmapped")])
        self.assertEqual(review["items"][0]["evidenceRunIds"], ["E"])
        versions = review["items"][0]["evidenceVersions"]
        self.assertEqual(versions["before"]["items"][0]["runState"], "current")
        self.assertEqual(versions["after"]["items"][0]["runState"], "stale")
        self.assertEqual(review["items"][0]["requirementIds"], ["R"])
        self.assertIn("E", rows)

    def test_revalidation_summary_does_not_treat_one_new_pass_as_all_resolved(self):
        records = copy.deepcopy(self.records)
        records["P"]["expected"] = [dict(id="CP" + str(i), obligationRefs=[]) for i in range(52)]
        records["E"]["results"] = [dict(patternId="P", checkpointId="CP0", status="pass")]
        baseline = snapshot(records, {"RTL": "old", "SPEC": "same"}, "old")
        updated = copy.deepcopy(records)
        updated["R"]["title"] = "changed"
        updated["NEW"] = dict(kind="EvidenceRun", results=[
            dict(patternId="P", checkpointId="CP1", status="pass")])
        updated["FAIL"] = dict(kind="EvidenceRun", results=[
            dict(patternId="P", checkpointId="CP1", status="fail")])
        current = snapshot(updated, {"RTL": "old", "SPEC": "same"}, "new")
        current.runs = {"E": "current", "NEW": "current", "FAIL": "current"}
        review = {r["id"]: r for r in change_impact.compare(baseline, current)}["P"]["checkpointReview"]
        self.assertEqual(len(review["items"]), 50)
        self.assertEqual(review["evidenceSummary"], dict(
            checkpoints=52, withCurrentResult=2, withoutCurrentResult=50,
            withChangedCurrentResult=1, withCurrentFailure=1,
            withConflictingCurrentResults=1, unmapped=52))
        self.assertEqual(review["items"][0]["revalidationEvidence"]["changedCurrentRunCount"], 0)
        self.assertEqual(review["items"][1]["revalidationEvidence"]["changedCurrentRunIds"], ["FAIL", "NEW"])
        self.assertEqual(review["approval"], "not_established")

    def test_profile_and_invalid_comparison(self):
        records = copy.deepcopy(self.records)
        records["OTHER"]["applicability"] = {"profiles": ["other"]}
        current = snapshot(records, {"RTL": "old", "SPEC": "same"}, "new")
        rows = {r["id"]: r for r in change_impact.compare(self.baseline, current)}
        self.assertEqual(rows["OTHER"]["change"], "removed")
        with self.assertRaises(ValueError):
            change_impact.compare(current, current)
        with self.assertRaises(ValueError):
            change_impact.page(self.baseline, current, -1)

    def test_real_snapshot_http(self):
        import model_loader
        import serve
        with tempfile.TemporaryDirectory() as tmp:
            project = shutil.copytree(Path(__file__).resolve().parents[2] / "examples/sync_fifo",
                                      Path(tmp) / "fixture", ignore=shutil.ignore_patterns(".sael-cache"))
            state = serve.State(SimpleNamespace(project=project, profile=None))
            old = state.publish(model_loader.load(project))
            source = project / "rtl/sync_fifo.sv"
            source.write_text(source.read_text("utf8") + "\n// impact test\n", encoding="utf8")
            current = state.publish(model_loader.load(project, previous=old))
            with ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
                server.state = state
                server.project = project
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    url = f"http://127.0.0.1:{server.server_port}/api/v1/change-impact?snapshot={current.snapshot_id}"
                    with self.assertRaises(HTTPError) as denied:
                        urlopen(url)
                    self.assertEqual(denied.exception.code, 401)
                    with urlopen(Request(url, headers={"X-SAEL-Session": state.token})) as response:
                        data = json.load(response)
                    self.assertEqual(data["baselineSnapshotId"], old.snapshot_id)
                    self.assertTrue(any(r["kind"] == "Requirement" for r in data["items"]))
                    self.assertTrue(any(r["kind"] == "Trace" for r in data["items"]))
                    self.assertIs(state.impact_report(old, current), state.impact_report(old, current))
                finally:
                    server.shutdown()
                    thread.join(2)


if __name__ == "__main__":
    unittest.main()
