from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification_pattern_detail import (validate_oracle_input, sync_fifo_expected_accept,
                                         judge_checkpoint, aggregate_results, is_gold_approved)

OI = {"fixtureId": "f", "sourceDigest": "d", "profileId": "p", "initialState": {}, "events": [
    {"domain": "clk", "edge": 1, "phase": "pre", "inputs": {}, "observedHandshake": {}}],
    "assumptions": [], "oracleVersion": "1"}


class T(unittest.TestCase):
    def test_input_ok_and_errors(self):
        self.assertEqual(validate_oracle_input(OI, "p", "d"), [])
        bad = dict(OI, profileId="q", sourceDigest="x")
        codes = {d["code"] for d in validate_oracle_input(bad, "p", "d")}
        self.assertEqual(codes, {"profile-mismatch", "digest-mismatch"})
        self.assertTrue(validate_oracle_input({}))
        ev = dict(OI, events=[{"phase": "mid"}])
        self.assertIn("bad-phase", {d["code"] for d in validate_oracle_input(ev)})

    def test_fifo_accept(self):
        self.assertEqual(sync_fifo_expected_accept(32, 32, True, True), {"wr": False, "rd": True})
        self.assertEqual(sync_fifo_expected_accept(0, 32, True, True), {"wr": True, "rd": False})
        self.assertEqual(sync_fifo_expected_accept(5, 32, True, True), {"wr": True, "rd": True})
        self.assertEqual(sync_fifo_expected_accept(5, 32, True, True, reset=True), {"wr": False, "rd": False})

    def test_judge(self):
        def j(e, a, **k):
            return judge_checkpoint("c", "k", ["R"], e, a, **k)["status"]
        self.assertEqual(j(1, 1), "pass")
        self.assertEqual(j(1, 0), "fail")
        self.assertEqual(j(1, None), "unknown")
        self.assertEqual(j("TBD", 1), "unknown")
        r = judge_checkpoint("c", "k", [], 1, 1, environment_violation="LEN")
        self.assertEqual((r["status"], r["environmentViolation"]), ("pass", "LEN"))

    def test_aggregate(self):
        rs = [{"checkpointId": "a", "status": "pass"}, {"checkpointId": "b", "status": "unknown"}]
        self.assertEqual(aggregate_results(rs, ["a", "b"]), "unknown")
        self.assertEqual(aggregate_results(rs, ["a"]), "pass")
        self.assertEqual(aggregate_results(rs, ["a", "c"]), "not_run")
        self.assertEqual(aggregate_results([], []), "unknown")
        rs.append({"checkpointId": "c", "status": "fail"})
        self.assertEqual(aggregate_results(rs, ["a", "c"]), "fail")

    def test_gold(self):
        self.assertFalse(is_gold_approved({"author": "a"}))
        self.assertFalse(is_gold_approved({"author": "a", "goldApproval": {"reviewer": "a"}}))
        self.assertTrue(is_gold_approved({"author": "a", "goldApproval": {"reviewer": "b"}}))


import verification_pattern_detail as V


def st(rs):
    return {r["checkpointId"]: r["status"] for r in rs}


class IpOracles(unittest.TestCase):
    def test_sync_fifo_ledger(self):
        o = V.SyncFifoOracle(depth=2)
        r = st(o.step(1, False, True, 7, False, dict(wr_accept=1, rd_accept=0, wptr=1, rptr=0, rd_valid=0)))
        self.assertTrue(all(v == "pass" for v in r.values()))
        r = st(o.step(2, False, True, 8, True, dict(wr_accept=1, rd_accept=1, wptr=0, rptr=1, rd_valid=1, rd_data=7)))
        self.assertTrue(all(v == "pass" for v in r.values()), r)
        # full: DUT wrongly accepts write; ledger keeps expected state
        r = st(o.step(3, False, True, 9, False, dict(wr_accept=1, rd_accept=0, wptr=1, rptr=1, rd_valid=0)))
        self.assertEqual(o.step(4, False, True, 9, False, dict(wr_accept=1))[0]["status"], "fail")
        self.assertEqual(len(o.queue), 2)
        self.assertEqual(r["wr_accept"], "pass")

    def test_sync_fifo_reset_and_unobserved(self):
        o = V.SyncFifoOracle()
        o.queue = [1, 2]
        r = o.step(1, True, True, 1, True, dict(wptr=0, rptr=0, rd_valid=0, rd_data=5))
        self.assertEqual(o.queue, [])
        self.assertEqual(st(r)["rd_data"], "fail")
        self.assertEqual(st(o.step(2, False, False, 0, False, {}))["wptr"], "unknown")

    def test_async_fifo(self):
        self.assertEqual([V.gray(i) for i in range(4)], [0, 1, 3, 2])
        self.assertTrue(V.AsyncFifoOracle.gray_step_ok(V.gray(3), V.gray(4)))
        self.assertFalse(V.AsyncFifoOracle.gray_step_ok(0, 3))
        o = V.AsyncFifoOracle()
        o.write(1, True, 5)
        o.write(2, False, 6)
        self.assertEqual(o.read(3, True, 5)[0]["status"], "pass")
        o.write(4, True, 1)
        o.reset()
        self.assertEqual(o.read(5, True, 1)[0]["status"], "unknown")
        self.assertEqual(o.gray_sent(6, 3, 2)[0]["status"], "pass")
        self.assertEqual(o.gray_sent(6, 3, 3)[0]["status"], "fail")
        self.assertEqual(o.flag_release(7, 3)[0]["status"], "unknown")

    def test_axi(self):
        o = V.AxiWriteArbiterOracle()
        self.assertEqual(o.select(1, [True, True], 0)[0]["status"], "unknown")  # no prior grant
        self.assertTrue(o.accept_aw(1, 0, {"len": 1, "id": 3}))
        self.assertFalse(o.accept_aw(2, 1, {"len": 0}))  # 1 outstanding
        self.assertFalse(o.expected_w_ready(0))  # target AW not yet done
        o.target_aw_handshake()
        self.assertTrue(o.expected_w_ready(0))
        self.assertFalse(o.expected_w_ready(1))
        self.assertEqual(o.accept_w(3, 0, False), [])
        self.assertEqual(o.accept_w(4, 0, True), [])
        self.assertEqual(o.owner, 0)  # WLAST does not release
        self.assertEqual(o.b_handshake(3)[0]["status"], "pass")
        self.assertIsNone(o.owner)
        self.assertEqual(o.select(5, [True, True], 0)[0]["expected"], 1)
        self.assertEqual(o.fairness(5, 1)[0]["status"], "unknown")

    def test_axi_len_violation(self):
        o = V.AxiWriteArbiterOracle()
        o.accept_aw(1, 0, {"len": 1, "id": 0})
        o.target_aw_handshake()
        r = o.accept_w(2, 0, True)
        self.assertEqual((r[0]["status"], r[0]["environmentViolation"]), ("unknown", "LEN/LAST"))

    def test_mshr(self):
        o = V.MshrOracle()
        self.assertEqual(o.edge(1, cmd=(10, "a"))[1], ("allocate", 0))
        self.assertEqual(o.edge(2, cmd=(10, "b"))[1], ("merge", 0))
        self.assertEqual(o.edge(3, cmd=(10, "c"))[1], ("stall", 0))  # waiters full
        o.edge(4, cmd=(11, "d"), refill_line=10)
        self.assertEqual(o.entries[0]["state"], "RESPOND")
        self.assertEqual(o.classify(10)[0], "stall")  # same line RESPOND
        o.edge(5, response_done=0)
        self.assertEqual(o.classify(12), ("allocate", 0))
        o.entries = [{"line": i, "waiters": ["x"], "state": "WAIT"} for i in range(4)]
        self.assertEqual(o.classify(99), ("stall", None))
        r, _ = o.edge(6, refill_line=77)
        self.assertEqual(r[0]["environmentViolation"], "unknown refill")
        self.assertEqual(o.fairness(7, 1)["status"], "unknown")

    def test_mshr_response_and_new_same_edge_uses_pre(self):
        o = V.MshrOracle()
        o.entries = [{"line": i, "waiters": ["x"], "state": "RESPOND" if i == 0 else "WAIT"} for i in range(4)]
        _, act = o.edge(1, cmd=(50, "n"), response_done=0)
        self.assertEqual(act, ("stall", None))

    def test_noc_credit(self):
        o = V.NocCreditOracle()
        for i in range(4):
            self.assertTrue(o.can_send(0))
            o.edge(i, sends={0: True})
        self.assertFalse(o.can_send(0))
        self.assertTrue(o.can_send(1))  # VC-separate
        r = o.edge(5, sends={0: True}, returns={0: True})  # return does not rescue
        self.assertEqual(r[0]["status"], "fail")
        self.assertEqual(o.credit, [1, 4])
        r = o.edge(6, returns={1: True})
        self.assertEqual(r[0]["environmentViolation"], "credit overflow")
        self.assertEqual(o.credit[1], 5)  # not hidden by saturation
        self.assertTrue(V.NocCreditOracle.releases_credit("tail", True))
        self.assertFalse(V.NocCreditOracle.releases_credit("head", True))
        self.assertFalse(V.NocCreditOracle.releases_credit("tail", False))


if __name__ == "__main__":
    unittest.main()
