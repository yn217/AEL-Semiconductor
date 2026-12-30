from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from checkpoint_evidence import CheckpointEvidence


class CheckpointEvidenceTest(unittest.TestCase):
    def test_same_run_conflicting_verdicts_flag_pass_without_rewriting(self):
        runs = [dict(id=rid, runId="RUN", profileId="p", provenance="tool",
                     results=[dict(patternId="VP", checkpointId="CP", status=status, reason="recorded")])
                for rid, status in (("record1", "pass"), ("record2", "fail"))]
        model = SimpleNamespace(by_kind={"EvidenceRun": runs}, profile="p",
                                runs={r["id"]: "current" for r in runs},
                                command_checks={r["id"]: "matched" for r in runs})
        page = CheckpointEvidence(model).page("VP", "CP")
        self.assertEqual(page["auditState"], "CONFLICT")
        passed = next(r for r in page["items"] if r["status"] == "pass")
        self.assertEqual(passed["resultAudit"]["status"], "SUSPECT")
        self.assertIn("contradictory_run_verdicts", passed["resultAudit"]["reasons"])
        self.assertEqual({r["status"] for r in page["items"]}, {"pass", "fail"})

    def test_group_pages_include_all_groups_and_members(self):
        runs = []
        states = {}
        for i in range(125):
            for j in range(2):
                rid = f"RUN-{i:03}-{j}"
                runs.append(dict(id=rid, runId=rid, profileId="p", provenance="tool",
                    tool="sim", inputs=["x"], results=[dict(patternId="VP", checkpointId="CP",
                    status="fail", reason=f"reason-{i}")]))
                states[rid] = "current"
        index = CheckpointEvidence(SimpleNamespace(by_kind={"EvidenceRun": runs}, runs=states, profile="p",
                                   command_checks={r["id"]: "matched" for r in runs}))
        compact = index.page("VP", "CP", status_filter="fail", compact=True)["failureGroups"]
        self.assertEqual(compact, dict(total=125, items=[]))
        first = index.group_page("VP", "CP", size=100)
        last = index.group_page("VP", "CP", start=100, size=100)
        self.assertEqual((first["total"], len(last["items"])), (125, 25))
        signature = last["items"][-1]["signature"]
        a = index.group_page("VP", "CP", size=1, group_id=signature)
        b = index.group_page("VP", "CP", start=1, size=1, group_id=signature)
        self.assertEqual(a["total"], 2)
        self.assertNotEqual(a["indices"], b["indices"])
        with self.assertRaises(ValueError):
            index.group_page("VP", "CP", group_id="unknown")

    def test_repeated_failure_groups_require_current_matching_recorded_inputs(self):
        base = dict(freshness="current", provenance="measured", reason="timeout",
                    commandCheck="matched", manifest=dict(inputs=["rtl-v1"], tool="sim", seed=7))
        rows = [base, dict(base), dict(base, freshness="stale"), dict(base, provenance="synthetic"),
                dict(base, manifest=dict(inputs=["rtl-v2"], tool="sim", seed=7))]
        groups = CheckpointEvidence.failure_groups(rows)
        self.assertEqual(groups["total"], 1)
        self.assertEqual(groups["items"][0]["indices"], [0, 1])

    def test_freshness_profiles_and_multiple_runs(self):
        runs, states = [], {}
        def add(name, state, status, profile="default", provenance="tool"):
            runs.append(dict(id=name, runId=name, profileId=profile, provenance=provenance,
                results=[dict(patternId="VP-ONE", checkpointId="CP-01", status=status, reason="result")]))
            states[name] = state
        add("RUN-A", "current", "pass")
        add("RUN-B", "current", "fail")
        add("RUN-C", "stale", "pass")
        add("RUN-D", "demo", "pass", provenance="synthetic")
        add("RUN-E", "current", "pass", profile="other")
        index = CheckpointEvidence(SimpleNamespace(by_kind={"EvidenceRun": runs}, runs=states, profile="default"))
        page = index.page("VP-ONE", "CP-01", 1, 2)
        self.assertEqual((page["state"], page["currentCount"], page["total"]), ("multiple", 2, 5))
        self.assertEqual([r["runId"] for r in page["items"]], ["RUN-B", "RUN-C"])
        self.assertEqual(page["items"][0]["commandCheck"], "unverified")
        filtered = index.page("VP-ONE", "CP-01", 0, 1, "fail")
        self.assertEqual((filtered["state"], filtered["total"], filtered["allCount"], filtered["failureCount"]),
                         ("multiple", 1, 5, 1))
        self.assertEqual(filtered["items"][0]["runId"], "RUN-B")
        with self.assertRaises(ValueError):
            index.page("VP-ONE", "CP-01", status_filter="pass")
        self.assertEqual(index.page("VP-ONE", "CP-02")["state"], "not_run")
        with self.assertRaises(ValueError):
            index.page("VP-ONE", "CP-01", size=101)

    def test_one_fixture_with_every_state_per_checkpoint(self):
        # C17 (#147, AT-014/015/016/030, UIA-09): one fixture mixes current PASS/FAIL,
        # not run, stale, other profile, demo and deprecated runs. A run that merely
        # finished must not turn a checkpoint it did not report into PASS.
        runs, states = [], {}
        def add(name, state, results, profile="default", provenance="tool", lifecycle=None):
            run = dict(id=name, runId=name, profileId=profile, provenance=provenance,
                       results=[dict(patternId="VP-MIX", checkpointId=cp, status=st, reason="r")
                                for cp, st in results])
            if lifecycle:
                run["lifecycle"] = lifecycle
            runs.append(run)
            states[name] = state
        add("RUN-CUR", "current", [("CP-PASS", "pass"), ("CP-FAIL", "fail"), ("CP-NOTRUN", "not_run")])
        add("RUN-OLD", "stale", [("CP-PASS", "pass"), ("CP-STALE", "pass")])
        add("RUN-DEMO", "demo", [("CP-DEMO", "pass")], provenance="synthetic")
        add("RUN-OTHER", "current", [("CP-OTHER", "pass"), ("CP-PASS", "pass")], profile="other")
        add("RUN-DEPR", "current", [("CP-DEPR", "pass")], lifecycle="deprecated")
        index = CheckpointEvidence(SimpleNamespace(by_kind={"EvidenceRun": runs}, runs=states, profile="default"))
        state = lambda cp: index.page("VP-MIX", cp)["state"]
        self.assertEqual(state("CP-PASS"), "pass")
        self.assertEqual(state("CP-FAIL"), "fail")
        self.assertEqual(state("CP-NOTRUN"), "not_run")
        self.assertEqual(state("CP-STALE"), "stale")
        self.assertEqual(state("CP-DEMO"), "demo")
        self.assertEqual(state("CP-OTHER"), "other_profile")
        self.assertEqual(index.page("VP-MIX", "CP-OTHER")["currentCount"], 0)
        for unreported in ("CP-DEPR", "CP-NONE"):
            self.assertEqual(state(unreported), "not_run")
        # The stale run stays listed beside the current one but is not counted as current.
        page = index.page("VP-MIX", "CP-PASS")
        self.assertEqual((page["currentCount"], page["total"]), (1, 3))
        other = next(item for item in page["items"] if item["runId"] == "RUN-OTHER")
        self.assertEqual((other["freshness"], other["profileId"]), ("other_profile", "other"))
        # A current synthetic (demo-provenance) run never counts as PASS.
        runs.append(dict(id="RUN-SYN", runId="RUN-SYN", profileId="default", provenance="synthetic",
                         results=[dict(patternId="VP-MIX", checkpointId="CP-SYN", status="pass", reason="r")]))
        states["RUN-SYN"] = "current"
        index = CheckpointEvidence(SimpleNamespace(by_kind={"EvidenceRun": runs}, runs=states, profile="default"))
        self.assertEqual(index.page("VP-MIX", "CP-SYN")["state"], "not_run")

    def test_command_checks_are_independent_of_result(self):
        run = dict(id="RUN", runId="RUN", profileId="default", provenance="tool",
                   results=[dict(patternId="VP", checkpointId="CP", status="fail", reason="failure")])
        model = SimpleNamespace(by_kind={"EvidenceRun": [run]}, runs={"RUN": "current"},
                                command_checks={"RUN": "matched"}, profile="default")
        page = CheckpointEvidence(model).page("VP", "CP")
        self.assertEqual((page["state"], page["items"][0]["commandCheck"]), ("fail", "matched"))

    def test_recorded_pass_does_not_certify_evidence(self):
        run = dict(id='RUN', runId='RUN-1', profileId='default', provenance='tool',
                   results=[dict(patternId='VP', checkpointId='CP', status='pass', reason='observed')])
        model = SimpleNamespace(by_kind={'EvidenceRun': [run]}, runs={'RUN': 'current'}, profile='default',
                                command_checks={'RUN': 'unverified'})
        page = CheckpointEvidence(model).page('VP', 'CP')
        self.assertEqual((page['state'], page['auditState']), ('pass', 'SUSPECT'))
        model.command_checks['RUN'] = 'matched'
        run['results'][0].update(artifactId='LOG', span=dict(startLine=1, startColumn=1, endLine=1, endColumn=2))
        self.assertEqual(CheckpointEvidence(model).page('VP', 'CP')['auditState'], 'UNVERIFIED')

    def test_manifest_retains_tool_origin_and_source_references(self):
        run = dict(id='RUN', revision=3, runId='RUN-1', profileId='default', provenance='imported',
                   tool=dict(name='simulator', version='1.2'), artifacts=['LOG-1'], commandArtifactId='CMD-1',
                   results=[dict(patternId='VP', checkpointId='CP', status='pass', reason='observed')])
        model = SimpleNamespace(by_kind={'EvidenceRun': [run]}, runs={'RUN': 'current'}, profile='default')
        manifest = CheckpointEvidence(model).page('VP', 'CP')['items'][0]['manifest']
        for key in ('id', 'revision', 'runId', 'profileId', 'provenance', 'tool', 'artifacts', 'commandArtifactId'):
            self.assertEqual(manifest[key], run[key])

    def test_pass_warnings_do_not_replace_recorded_result(self):
        runs = [dict(id=name, runId=name, profileId="p", provenance=provenance,
                     results=[dict(patternId="VP", checkpointId="CP", status="pass", reason="recorded")])
                for name, provenance in (("OLD", "tool"), ("DEMO", "synthetic"), ("CUR", "tool"))]
        model = SimpleNamespace(by_kind={"EvidenceRun": runs}, profile="p",
                                runs={"OLD": "stale", "DEMO": "demo", "CUR": "current"},
                                command_checks={"CUR": "matched"})
        rows = {r["runId"]: r for r in CheckpointEvidence(model).page("VP", "CP")["items"]}
        self.assertEqual(rows["OLD"]["warnings"], ["noncurrent_pass", "command_unverified"])
        self.assertEqual(rows["DEMO"]["warnings"], ["synthetic_pass", "command_unverified"])
        self.assertEqual(rows["CUR"]["warnings"], [])
        self.assertTrue(all(r["status"] == "pass" for r in rows.values()))

    def test_stale_and_demo_pass_do_not_count(self):
        for state, provenance in (("stale", "tool"), ("demo", "synthetic"), ("blocked", "tool")):
            run = dict(id="RUN", runId="RUN", profileId="default", provenance=provenance,
                       results=[dict(patternId="VP", checkpointId="CP", status="pass", reason="old")])
            index = CheckpointEvidence(SimpleNamespace(by_kind={"EvidenceRun": [run]},
                                       runs={"RUN": state}, profile="default"))
            self.assertEqual(index.page("VP", "CP")["state"], state)
            self.assertEqual(index.page("VP", "CP")["currentCount"], 0)


if __name__ == "__main__":
    unittest.main()
