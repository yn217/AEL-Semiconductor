import copy
import unittest

from test_chiplet_instance_loader_380 import scoped
from sael.core.chiplet_scoped_analysis import analyze_chiplet
from sael.core.chiplet_contract import EVENTS


def fixture():
    records = scoped()
    records.append(dict(records[0], id="DIE-B", instancePath=["top", "DieB"]))
    records[2]["acceptAllowed"] = dict(status="specified", value=False)
    scope = dict(snapshot="S1", profile="P1", sourceAnchors=["ANC-1"])
    ends = {("LINK-1", die): dict(scope, width=1, format="flit", creditUnit="flit", laneMap=[0])
            for die in ("DIE-A", "DIE-B")}
    recovery = {event: dict(inflight="drop", creditReinit=True, acceptCondition="trained")
                for event in EVENTS}
    runtime = {"LINK-1": dict(scope, recovery=recovery, linkActive=True, acceptAllowed=False)}
    return records, ends, runtime


def analyze(records, ends, runtime):
    return analyze_chiplet(records, snapshot="S1", profile="P1",
                           endpoint_facts=ends, runtime_facts=runtime)


class ScopedChipletTest(unittest.TestCase):
    def test_training_state_rejects_conflicting_accept_observation(self):
        records, ends, runtime = fixture()
        runtime["LINK-1"].update(trainingState=records[2]["state"], acceptAllowed=True)
        link = analyze(records, ends, runtime)["links"][0]
        self.assertEqual(link["status"], "fail")
        self.assertIn("TRAINING_ACCEPT_MISMATCH", [f["code"] for f in link["findings"]])

    def test_explicit_facts_and_accept_are_independent(self):
        result = analyze(*fixture())
        link = result["links"][0]
        self.assertEqual(link["status"], "pass")
        self.assertEqual(link["accept"], "denied")
        self.assertEqual(link["standardConformance"], "not_assessed")
        self.assertEqual({p["status"] for p in link["physical"]}, {"external"})
        self.assertFalse(result["behaviorVerified"])

    def test_mismatch_and_missing_evidence(self):
        records, ends, runtime = fixture()
        ends[("LINK-1", "DIE-B")]["width"] = 2
        link = analyze(records, ends, runtime)["links"][0]
        self.assertEqual(link["status"], "fail")
        self.assertIn("WIDTH_MISMATCH", [f["code"] for f in link["findings"]])
        ends[("LINK-1", "DIE-B")]["snapshot"] = "old"
        runtime["LINK-1"]["sourceAnchors"] = []
        link = analyze(records, ends, runtime)["links"][0]
        self.assertEqual(link["status"], "unknown")
        self.assertEqual(link["accept"], "unknown")

    def test_unresolved_die_cannot_be_proven_by_supplied_facts(self):
        records, ends, runtime = fixture()
        records.pop()
        result = analyze(records, ends, runtime)
        self.assertTrue(result["problems"])
        self.assertEqual(result["links"][0]["status"], "unknown")
