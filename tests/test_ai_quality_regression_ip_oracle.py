"""docs/88 v0.34: source-linked candidates and local checker controls."""
import tests  # checkout bootstrap
from copy import deepcopy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from sael.ai.ai_quality_ip_oracle import assess_local_pair, quality_inventory
from sael.verification.ip_oracle_contract import LOCAL_VERSION
from sael.verification.ip_oracle_runner import source_digest


def request(ip, state, inputs, observed):
    return dict(caseId="local", fixtureId=ip, snapshotId="S1", profileId="default",
                sourceDigest=source_digest(ip), oracleVersion=LOCAL_VERSION,
                initialState=dict(kind="local", state=state),
                event=dict(domain="clk", edge=1, phase="post", inputs=inputs, observed=observed))


class QualityIpOracleTest(unittest.TestCase):
    def test_catalog_is_linked_to_five_sources_without_gold_or_execution(self):
        inventory = quality_inventory()
        self.assertEqual((inventory["ipCount"], inventory["scenarioCount"]), (5, 33))
        self.assertEqual((inventory["rtlExecution"], inventory["independentGold"]),
                         ("not_run", "unapproved"))
        for row in inventory["scenarios"]:
            self.assertEqual(len(row["sourceAnchors"]), len(row["requirementRefs"]))
            for anchor in row["sourceAnchors"]:
                self.assertIn(anchor["requirementRef"], anchor["text"])
                self.assertGreaterEqual(anchor["endLine"], anchor["startLine"])
                self.assertTrue((ROOT / anchor["path"]).is_file())
            self.assertEqual(row["semanticReview"], "pending_independent_review")

    def test_five_local_controls_and_observation_faults(self):
        cases = [
            (request("sync_fifo", dict(queue=[], wptr=0, rptr=0, rdData=0),
                     dict(reset=False, wr=True, rd=True, data=7),
                     dict(wrAccept=True, rdAccept=False, queue=[7], wptr=1, rptr=0,
                          rdValid=False, rdData=0)), "rdAccept", True),
            (request("async_fifo", dict(pointer=15),
                     dict(domain="read", ready=True, request=True, fullOrEmpty=False),
                     dict(accept=True, pointer=0, gray=0, grayChangedBits=1)), "grayChangedBits", 2),
            (request("axi_write_arbiter", dict(phase="WRITE", owner=0, pointer=0, beats=0, length=1),
                     dict(reset=False, wValid=True, wReady=False, wLast=True),
                     dict(awReady=[False, False], owner=0, phase="WRITE", beats=0, pointer=0)), "phase", "RESP"),
            (request("l2_mshr", dict(entries=[dict(phase="WAIT_REFILL", line=2, waiters=[1])]
                                        + [dict(phase="FREE")] * 3),
                     dict(line=2), dict(requestDecision="merge")), "requestDecision", "allocate"),
            (request("noc_credit", dict(credits=[0, 2], owner=None),
                     dict(reset=False, offer=dict(vc=0, sender=[0, 0], flit="single", ready=True), returned=[1, 0]),
                     dict(credits=[1, 2], owner=None, sent=[False, False])), "sent", [True, False]),
        ]
        for control, checkpoint, wrong in cases:
            with self.subTest(ip=control["fixtureId"]):
                fault = deepcopy(control)
                fault["event"]["observed"][checkpoint] = wrong
                report = assess_local_pair(control, fault, checkpoint)
                self.assertEqual(report["status"], "detected")
                self.assertEqual(report["rtlMutationResult"], "not_run")
                self.assertEqual(report["goldApproval"], "unapproved")
                self.assertEqual(assess_local_pair(control, control, checkpoint)["status"], "not_detected")

    def test_bad_controls_missing_observations_and_changed_basis_do_not_detect(self):
        control = request("l2_mshr", dict(entries=[dict(phase="FREE")] * 4), dict(line=3),
                          dict(requestDecision="allocate"))
        bad = deepcopy(control)
        bad["event"]["observed"]["requestDecision"] = "stall"
        self.assertEqual(assess_local_pair(bad, control, "requestDecision")["status"], "invalid")
        missing = deepcopy(control)
        missing["event"]["observed"] = {}
        self.assertEqual(assess_local_pair(control, missing, "requestDecision")["status"], "unknown")
        for change in (dict(snapshotId="S0"), dict(profileId="other"), dict(sourceDigest="old")):
            self.assertEqual(assess_local_pair(control, dict(bad, **change), "requestDecision")["status"], "unknown")
        stale = dict(control, sourceDigest="old")
        self.assertEqual(assess_local_pair(stale, stale, "requestDecision")["status"], "unknown")
        changed = deepcopy(bad)
        changed["event"]["inputs"]["line"] = 4
        self.assertEqual(assess_local_pair(control, changed, "requestDecision")["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
