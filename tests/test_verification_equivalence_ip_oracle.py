"""docs/82 v0.34 local IP rules, with independently specified observations."""
import tests  # checkout bootstrap
import copy
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from sael.verification.ip_oracle_contract import LOCAL_VERSION, evaluate_local, scenario_inventory
from sael.verification.ip_oracle_runner import source_digest


def request(ip, state, inputs, observed):
    return dict(caseId="local-vector", fixtureId=ip, profileId="default",
                sourceDigest=source_digest(ip), oracleVersion=LOCAL_VERSION,
                initialState=dict(kind="local", state=state),
                event=dict(domain="clk", edge=7, phase="post", inputs=inputs, observed=observed))


class LocalOracleTests(unittest.TestCase):
    def assert_control_and_fault(self, req, key, wrong):
        result = evaluate_local(req)
        self.assertEqual(result["status"], "pass", result)
        self.assertEqual(result["reachability"], "not_established")
        fault = copy.deepcopy(req)
        fault["event"]["observed"][key] = wrong
        result = evaluate_local(fault)
        self.assertEqual(result["status"], "fail", result)
        self.assertEqual([r["checkpointId"] for r in result["results"] if r["status"] == "fail"], [key])
        self.assertEqual(result["rtlMutationResult"], "not_run")

    def test_inventory_is_linked_but_never_gold_or_executed(self):
        cases = scenario_inventory()
        self.assertEqual(len({c["id"] for c in cases}), 33)
        self.assertEqual(Counter(c["ip"] for c in cases),
                         dict(sync_fifo=5, async_fifo=6, axi_write_arbiter=7, l2_mshr=7, noc_credit=8))
        self.assertTrue(all(c["executionStatus"] == "not_run" and c["goldApproval"] == "unapproved"
                            and c["integrationStatus"] == "not_integrated" for c in cases))
        self.assertTrue(all(len(c['sourceBaselineDigest']) == 64 and
                            isinstance(c['sourceMatchesBaseline'], bool) for c in cases))

    def test_sync_full_read_does_not_bypass_write(self):
        req = request("sync_fifo", dict(queue=list(range(8)), wptr=0, rptr=0, rdData=0),
                      dict(reset=False, wr=True, rd=True, data=99),
                      dict(wrAccept=False, rdAccept=True, queue=list(range(1, 8)),
                           wptr=0, rptr=1, rdValid=True, rdData=0))
        self.assert_control_and_fault(req, "wrAccept", True)

    def test_async_wrap_and_local_flag(self):
        req = request("async_fifo", dict(pointer=15),
                      dict(domain="write", ready=True, request=True, fullOrEmpty=False),
                      dict(accept=True, pointer=0, gray=0, grayChangedBits=1))
        self.assert_control_and_fault(req, "grayChangedBits", 4)
        req["event"]["inputs"]["fullOrEmpty"] = True
        req["event"]["observed"] = dict(accept=False, pointer=15, gray=8, grayChangedBits=0)
        self.assertEqual(evaluate_local(req)["status"], "pass")

    def test_axi_round_robin_and_stalled_last(self):
        req = request("axi_write_arbiter", dict(phase="IDLE", owner=None, pointer=1, beats=0),
                      dict(reset=False, awValid=[True, True], awAcceptEnable=True),
                      dict(awReady=[False, True], owner=1, phase="AW_PENDING", beats=0, pointer=1))
        self.assert_control_and_fault(req, "owner", 0)
        req = request("axi_write_arbiter",
                      dict(phase="WRITE", owner=1, pointer=1, beats=0, length=1),
                      dict(reset=False, wValid=True, wReady=False, wLast=True),
                      dict(awReady=[False, False], owner=1, phase="WRITE", beats=0, pointer=1))
        self.assert_control_and_fault(req, "phase", "RESP")
        req["event"]["inputs"].update(wReady=True, wLast=False)
        result = evaluate_local(req)
        self.assertEqual(result["status"], "unknown")
        self.assertTrue(result["environmentViolations"])

    def test_mshr_merge_without_free_and_no_duplicate_on_full_waiters(self):
        entries = [dict(phase="WAIT_REFILL", line=n, waiters=[n]) for n in range(4)]
        req = request("l2_mshr", dict(entries=entries), dict(line=2), dict(requestDecision="merge"))
        self.assert_control_and_fault(req, "requestDecision", "stall")
        entries[2]["waiters"].append(9)
        entries[3] = dict(phase="FREE")
        req["event"]["observed"] = dict(requestDecision="stall")
        self.assertEqual(evaluate_local(req)["status"], "pass")
        entries[2]["phase"] = "RESPOND"
        self.assertEqual(evaluate_local(req)["status"], "pass")

    def test_noc_zero_credit_return_does_not_enable_same_edge(self):
        req = request("noc_credit", dict(credits=[0, 2], owner=None),
                      dict(reset=False, offer=dict(vc=0, sender=[0, 0], flit="single", ready=True),
                           returned=[1, 0]),
                      dict(credits=[1, 2], owner=None, sent=[False, False]))
        self.assert_control_and_fault(req, "sent", [True, False])
        req = request("noc_credit", dict(credits=[4, 2], owner=None),
                      dict(reset=False, sent=[False, False], returned=[True, False]),
                      dict(credits=[4, 2], owner=None))
        result = evaluate_local(req)
        self.assertEqual(result["status"], "unknown")
        self.assertTrue(result["environmentViolations"])

    def test_missing_observation_and_version_profile_mismatch_are_unknown(self):
        req = request("l2_mshr", dict(entries=[dict(phase="FREE")] * 4),
                      dict(line=3), {})
        self.assertEqual(evaluate_local(req)["results"][0]["status"], "unknown")
        for change in (dict(sourceDigest="old"), dict(profileId="other"), dict(oracleVersion="old")):
            self.assertEqual(evaluate_local(dict(req, **change))["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
