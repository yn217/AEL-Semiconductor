from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from checkpoint_evidence import CheckpointEvidence


class CheckpointEvidenceTest(unittest.TestCase):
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
        self.assertEqual((page["state"], page["currentCount"], page["total"]), ("multiple", 2, 4))
        self.assertEqual([r["runId"] for r in page["items"]], ["RUN-B", "RUN-C"])
        self.assertEqual(page["items"][0]["commandCheck"], "unverified")
        self.assertEqual(index.page("VP-ONE", "CP-02")["state"], "not_run")
        with self.assertRaises(ValueError):
            index.page("VP-ONE", "CP-01", size=101)

    def test_command_checks_are_independent_of_result(self):
        run = dict(id="RUN", runId="RUN", profileId="default", provenance="tool",
                   results=[dict(patternId="VP", checkpointId="CP", status="fail", reason="failure")])
        model = SimpleNamespace(by_kind={"EvidenceRun": [run]}, runs={"RUN": "current"},
                                command_checks={"RUN": "matched"}, profile="default")
        page = CheckpointEvidence(model).page("VP", "CP")
        self.assertEqual((page["state"], page["items"][0]["commandCheck"]), ("fail", "matched"))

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
