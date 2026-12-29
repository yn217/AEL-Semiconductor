import unittest
from copy import deepcopy

from ip_oracle_runner import run_oracle, source_digest, assess_trace_pair, VERSION
from pattern_reduction import greedy_reduce, reduction_gate, compare_pattern_signatures


def request(ip, events):
    return dict(fixtureId=ip, profileId="default", sourceDigest=source_digest(ip),
                oracleVersion=VERSION, initialState={"kind": "reset"}, events=events)


class OracleIntegrationTest(unittest.TestCase):
    def test_fifo_trace_control_and_stale_source(self):
        reset = dict(reset=True, wr_req=False, rd_req=False, wr_data=0,
                     observed=dict(wptr=0, rptr=0, rd_valid=0, rd_data=0))
        write = dict(reset=False, wr_req=True, rd_req=False, wr_data=7,
                     observed=dict(wr_accept=1, rd_accept=0, wptr=1, rptr=0, rd_valid=0))
        normal = request("sync_fifo", [reset, write])
        fault = request("sync_fifo", [reset, dict(write, observed=dict(write["observed"], wptr=0))])
        self.assertEqual(run_oracle(normal)["status"], "pass")
        pair = assess_trace_pair(normal, fault, ["wptr"])
        self.assertEqual(pair["status"], "detected")
        self.assertEqual(pair["rtlMutationResult"], "not_run")
        self.assertEqual(run_oracle(dict(normal, sourceDigest="old"))["status"], "unknown")
        self.assertEqual(run_oracle(dict(normal, profileId="other"))["status"], "unknown")
        changed_stimulus = deepcopy(fault)
        changed_stimulus["events"][1]["wr_data"] = 8
        with self.assertRaisesRegex(ValueError, "stimulus differs"):
            assess_trace_pair(normal, changed_stimulus, ["wptr"])
        with self.assertRaisesRegex(ValueError, "stimulus differs"):
            assess_trace_pair(normal, dict(fault, events=fault["events"][:1]), ["wptr"])

    def test_other_ip_reset_and_missing_checks(self):
        # Reset alone does not establish either direction of data transfer.
        self.assertEqual(run_oracle(request("async_fifo", [dict(t=0, d="x", level=0)]))["status"], "unknown")
        axi_reset = dict(rst_n=0, s_awready=[0, 0], m_awvalid=0, s_wready=[0, 0],
                         m_wvalid=0, s_bvalid=[0, 0], m_bready=0)
        self.assertEqual(run_oracle(request("axi_write_arbiter", [axi_reset]))["status"], "pass")
        noc_reset = dict(rst_n=0, accept=None, post_credit=[4, 4], post_violation=[0, 0])
        self.assertEqual(run_oracle(request("noc_credit", [noc_reset]))["status"], "pass")
        self.assertEqual(run_oracle(request("l2_mshr", [dict(rst_n=0)]))["status"], "unknown")
        self.assertEqual(run_oracle(request("l2_mshr", [dict(rst_n=0),
            dict(rst_n=1, req=[1, 0], req_ready=True)]))["status"], "pass")

    def test_reduction_requires_comparable_mutation_evidence(self):
        prop = dict(status="ok", approvable=True)
        self.assertFalse(reduction_gate(prop, {}, {})["approvable"])
        self.assertFalse(reduction_gate(prop, {"m": "killed"}, {"m": "timeout"})["approvable"])
        self.assertTrue(reduction_gate(prop, {"m": "killed"}, {"m": "killed"})["approvable"])
        with self.assertRaises(ValueError):
            greedy_reduce(["x"], [dict(id="p", cost=0, covers=["x"])], ["p"])

    def test_same_stimulus_different_expected_is_not_equivalent(self):
        scope = dict(snapshotId="s", profileId="p", scopeDigest="d", signatureVersion="1",
                     assumptionDigest="a", checkerSemanticsVersion="1")
        cp = dict(observable="x", domain="clk", edge="rise", phase="post", type="bit",
                  expected=0, condition="always", obligationId="O", quantifier="all")
        left = dict(id="L", scope=scope, resetAssumption="r", transactionId="t",
                    resourceCoordinate="c", terminationCondition="end", stimulusSet=[1], expectedChecks=[cp])
        right = dict(left, id="R", expectedChecks=[dict(cp, expected=1)])
        query = dict(scope, leftRef="L", rightRef="R")
        self.assertEqual(compare_pattern_signatures(left, right, query)["classification"], "partial_overlap")
        self.assertEqual(compare_pattern_signatures(left, dict(right, scope=dict(scope, profileId="q")), query)
                         ["classification"], "unknown")
