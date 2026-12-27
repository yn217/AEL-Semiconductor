"""AXI write arbiter independent oracle (REM-037): hand-written gold trace and fault controls.

The gold trace is authored edge by edge from specs/axi_write_arbiter.md (VP-AWA-01..09),
not generated from RTL or from the oracle. It is a typed-vector check of the oracle itself;
it is NOT an RTL run (no simulator is available here) and has no independent reviewer yet.
Normal and fault logs are kept separate: each fault is the gold trace with one edge altered.
"""
import copy
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "awa_oracle", ROOT / "examples/axi_write_arbiter/verif/axi_write_arbiter_oracle.py")
awa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(awa)
edge = awa.edge

A0 = {"id": 1, "addr": 0x100, "len": 1}
A1 = {"id": 2, "addr": 0x200, "len": 0}
W = lambda d, last: {"data": d, "last": last}

GOLD = [
    edge(rst_n=0),                                                              # 0 reset
    edge(s_awvalid=[1, 1], s_aw=[A0, A1], s_awready=[1, 0]),                    # 1 VP-01 ptr=0
    edge(s_awvalid=[0, 1], s_aw=[None, A1], m_awvalid=1, m_aw=A0,
         s_wvalid=[1, 0], s_w=[W(0xA, 0), None]),                               # 2 VP-02/03 stall, early W
    edge(m_awvalid=1, m_aw=A0, m_awready=1, s_awvalid=[0, 1], s_aw=[None, A1]), # 3 AW to target
    edge(s_wvalid=[1, 1], s_w=[W(0xA, 0), W(0x9, 1)], m_wvalid=1,
         m_w=W(0xA, 0), m_wready=0),                                            # 4 VP-04 W stall
    edge(s_wvalid=[1, 1], s_w=[W(0xA, 0), W(0x9, 1)], m_wvalid=1,
         m_w=W(0xA, 0), m_wready=1, s_wready=[1, 0]),                           # 5 beat 0
    edge(s_wvalid=[1, 0], s_w=[W(0xB, 1), None], m_wvalid=1, m_w=W(0xB, 1)),    # 6 VP-05 LAST, no READY
    edge(s_wvalid=[1, 0], s_w=[W(0xB, 1), None], m_wvalid=1, m_w=W(0xB, 1),
         m_wready=1, s_wready=[1, 0]),                                          # 7 final beat
    edge(m_bvalid=1, m_bid=1, s_bid=1, m_bresp=2, s_bresp=2, s_bvalid=[1, 0], s_awvalid=[0, 1], s_aw=[None, A1]),  # 8 VP-06 B stall
    edge(m_bvalid=1, m_bid=1, s_bid=1, m_bresp=2, s_bresp=2, s_bvalid=[1, 0], s_bready=[1, 0], m_bready=1,
         s_awvalid=[0, 1], s_aw=[None, A1]),                                    # 9 B accepted
    edge(s_awvalid=[1, 1], s_aw=[A0, A1], s_awready=[0, 1]),                    # 10 VP-07 ptr=1
    edge(m_awvalid=1, m_aw=A1, m_awready=1),                                    # 11
    edge(s_wvalid=[0, 1], s_w=[None, W(0x5, 1)], m_wvalid=1, m_w=W(0x5, 1),
         m_wready=1, s_wready=[0, 1]),                                          # 12 1 beat (len 0)
    edge(m_bvalid=1, m_bid=2, s_bid=2, s_bvalid=[0, 1], s_bready=[0, 1], m_bready=1),    # 13 B to initiator 1
    edge(s_awvalid=[1, 0], s_aw=[A0, None], s_awready=[1, 0]),                  # 14 accepted
    edge(rst_n=0),                                                              # 15 VP-08 reset in AW
    edge(s_awvalid=[1, 1], s_aw=[A0, A1], s_awready=[1, 0]),                    # 16 pointer back to 0
]


def run(trace):
    o = awa.Oracle()
    o.run(trace)
    return o


def mutate(index, **changes):
    t = copy.deepcopy(GOLD)
    t[index].update(changes)
    return t


FAULTS = {
    "dual AW accept": (mutate(1, s_awready=[1, 1]), 1, "aw-grant-round-robin"),
    "round robin not updated": (mutate(10, s_awready=[1, 0]), 10, "aw-grant-round-robin"),
    "AW payload from wrong initiator": (mutate(3, m_aw=A1), 3, "aw-held-to-target"),
    "payload switched during AW stall": (mutate(2, m_aw=A1), 2, "aw-held-to-target"),
    "early W accepted": (mutate(2, s_wready=[1, 0]), 2, "no-w-before-target-aw"),
    "W ready to non-owner": (mutate(5, s_wready=[1, 1]), 5, "w-ready-owner-only"),
    "released on WLAST presented": (mutate(6, s_wready=[1, 0]), 6, "w-ready-owner-only"),
    "B released before final beat accepted": (mutate(6, s_bvalid=[1, 0]), 6, "w-phase-no-b-or-aw"),
    "B routed to wrong initiator": (mutate(8, s_bvalid=[0, 1]), 8, "b-routed-to-owner"),
    "next AW accepted during B stall": (mutate(8, s_awready=[0, 1]), 8, "next-aw-refused-until-b"),
    "handshake during reset": (mutate(15, m_awvalid=1), 15, "reset-handshakes-held-off"),
    "WLAST beat dropped during W stall": (mutate(7, m_wvalid=0), 7, "w-stall-hold"),
    "B response dropped during B stall": (mutate(9, s_bvalid=[0, 0]), 9, "b-stall-hold"),
}


class AxiWriteArbiterOracleTest(unittest.TestCase):
    def test_max_awlen_counts_256_accepted_beats(self):
        aw = {"id": 3, "addr": 0x1000, "len": 255}
        trace = [edge(s_awvalid=[1, 0], s_aw=[aw, None], s_awready=[1, 0]),
                 edge(m_awvalid=1, m_aw=aw, m_awready=1)]
        for beat in range(256):
            w = W(beat, int(beat == 255))
            if beat == 255:
                trace.append(edge(s_wvalid=[1, 0], s_w=[w, None], m_wvalid=1, m_w=w))
            trace.append(edge(s_wvalid=[1, 0], s_w=[w, None], m_wvalid=1, m_w=w,
                              m_wready=1, s_wready=[1, 0]))
        trace.append(edge(m_bvalid=1, m_bid=3, s_bid=3, s_bvalid=[1, 0], s_bready=[1, 0], m_bready=1))
        oracle = run(trace)
        self.assertEqual(oracle.violations, [])
        self.assertEqual([r for r in oracle.results if r["status"] != "pass"], [])
        self.assertEqual(oracle.phase, "IDLE")
        bad = copy.deepcopy(trace)
        bad[2]["s_w"][0]["last"] = 1
        bad[2]["m_w"]["last"] = 1
        self.assertEqual(run(bad).violations[0]["reason"], "WLAST inconsistent with AWLEN")

    def test_gold_passes_with_all_requirements_checked(self):
        o = run(GOLD)
        self.assertEqual([r for r in o.results if r["status"] != "pass"], [])
        self.assertEqual(o.violations, [])
        refs = {x for r in o.results for x in r["requirementRefs"]}
        self.assertEqual(refs, {f"REQ-AWA-00{i}" for i in (1, 2, 3, 4, 5, 7)})

    def test_each_fault_is_detected_at_its_checkpoint(self):
        for name, (trace, cycle, checkpoint) in FAULTS.items():
            with self.subTest(name):
                fails = [r for r in run(trace).results if r["status"] == "fail"]
                self.assertIn((cycle, checkpoint), [(r["cycle"], r["checkpointId"]) for r in fails])

    def test_observed_accept_does_not_steer_the_ledger(self):
        # A DUT that grants input 1 wrongly must not make the oracle treat input 1 as owner.
        o = run(mutate(1, s_awready=[0, 1]))
        fails = [r for r in o.results if r["status"] == "fail"]
        self.assertEqual(fails[0]["cycle"], 1)

    def test_env_violation_is_separate_from_failure(self):
        bad_last = mutate(5, s_w=[W(0xA, 1), W(0x9, 1)], m_w=W(0xA, 1))  # LAST on beat 0 of LEN=1
        o = run(bad_last)
        self.assertEqual([v["reason"] for v in o.violations], ["WLAST inconsistent with AWLEN"])
        self.assertTrue(all(r["status"] == "pass" for r in o.results if r["cycle"] <= 5))
        bad_bid = mutate(9, m_bid=7)
        o = run(bad_bid)
        self.assertEqual([v["reason"] for v in o.violations], ["BID differs from accepted AWID"])

    def test_gold_trace_edited_baseline_unchanged(self):
        self.assertEqual(run(copy.deepcopy(GOLD)).results, run(GOLD).results)


if __name__ == "__main__":
    unittest.main()
