"""Independent NoC credit oracle (L38, REM-050): oracle rules and RTL fault controls."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import noc_credit_oracle as oracle

QUIET = dict(rst=1, in_valid="00", in_ready="11", in_vc="00", in_type0=0, in_type1=0,
             in_data0="0", in_data1="0", out_valid=0, out_ready=0, out_vc=0, out_type=0, out_data="0",
             credit_return="00", credit_violation="00")
HEAD, BODY, TAIL, SINGLE = 0, 1, 2, 3


def push(i, vc, kind, data):
    """Input i presents one accepted flit."""
    valid = "01" if i == 0 else "10"
    return {"in_valid": valid, "in_vc": ("0%d" % vc) if i == 0 else ("%d0" % vc),
            "in_type%d" % i: kind, "in_data%d" % i: data}


def out(vc, kind, data, ready=1):
    return dict(out_valid=1, out_ready=ready, out_vc=vc, out_type=kind, out_data=data)


def judged(*rows, drained=False):
    text = "\n".join("E %d " % n + " ".join(str(dict(QUIET, **r)[f]) for f in oracle.FIELDS[1:])
                     for n, r in enumerate(rows))
    failures, violations, _ = oracle.judge("unit", oracle.parse(text))
    names = sorted({f["checkpointId"] for f in failures if drained or f["checkpointId"] != "drained"})
    return names, sorted({v["kind"] for v in violations})


class OracleRuleTest(unittest.TestCase):
    """Hand-written port traces, no simulator: the rules themselves."""

    def test_packet_passes_and_credits_follow_the_table(self):
        rows = [push(0, 0, HEAD, "a0"), dict(push(0, 0, TAIL, "a1"), **out(0, HEAD, "a0")),
                out(0, TAIL, "a1"), dict(credit_return="01"), dict(credit_return="01")]
        self.assertEqual(judged(*rows, drained=True), ([], []))

    def test_credit_zero_blocks_and_same_edge_return_is_not_used(self):
        singles = [push(0, 0, SINGLE, "s%d" % k) for k in range(5)]
        sends = [out(0, SINGLE, "s%d" % k) for k in range(4)]
        rows = singles[:1] + [dict(singles[k + 1], **sends[k]) for k in range(4)]
        self.assertEqual(judged(*rows), ([], []))                                     # credit now 0
        self.assertEqual(judged(*rows, dict(out(0, SINGLE, "s4"), credit_return="01")),
                         (["credit_gate"], []))
        self.assertEqual(judged(*rows, dict(credit_return="01"), out(0, SINGLE, "s4")), ([], []))
        self.assertEqual(judged(*rows, dict(credit_return="01"), dict()), (["progress"], []))

    def test_returns_stay_on_their_vc(self):
        # VC0 has a flit outstanding; a return on VC1 (still at C) is a violation the DUT must flag.
        rows = [push(0, 0, SINGLE, "x"), out(0, SINGLE, "x")]
        self.assertEqual(judged(*rows, dict(credit_return="01")), ([], []))
        self.assertEqual(judged(*rows, dict(credit_return="10")), (["violation_flag"], ["return_at_full_credit"]))
        flagged = dict(credit_return="10", credit_violation="10")
        self.assertEqual(judged(*rows, flagged), ([], ["return_at_full_credit"]))

    def test_packet_lock_and_order(self):
        head = [push(0, 0, HEAD, "a0"), dict(push(1, 1, SINGLE, "b0"), **out(0, HEAD, "a0"))]
        self.assertEqual(judged(*head, out(1, SINGLE, "b0")), (["packet_lock"], []))
        self.assertEqual(judged(*head, dict(push(0, 0, TAIL, "a1")), out(0, TAIL, "a1"),
                                out(1, SINGLE, "b0")), ([], []))
        self.assertEqual(judged(push(0, 0, HEAD, "a0"), dict(push(0, 0, TAIL, "a1"), **out(0, TAIL, "a1"))),
                         (["flit_order", "start_with_head"], []))

    def test_output_hold_and_round_robin(self):
        two = [dict(in_valid="11", in_vc="10", in_type0=SINGLE, in_type1=SINGLE, in_data0="a", in_data1="b")]
        self.assertEqual(judged(*two, out(0, SINGLE, "a", ready=0), out(1, SINGLE, "b")),
                         (["output_hold"], []))
        both = dict(in_valid="11", in_vc="10", in_type0=SINGLE, in_type1=SINGLE, in_data0="c", in_data1="b")
        again = [push(0, 0, SINGLE, "a"), dict(both, **out(0, SINGLE, "a"))]
        self.assertEqual(judged(*again, out(0, SINGLE, "c")), (["round_robin"], []))
        self.assertEqual(judged(*again, out(1, SINGLE, "b")), ([], []))

    def test_reset_restores_credit_and_discards_packets(self):
        rows = [push(0, 0, SINGLE, "a"), out(0, SINGLE, "a"),
                dict(QUIET, rst=0, in_ready="00"), dict(credit_return="01", credit_violation="01")]
        self.assertEqual(judged(*rows), ([], ["return_at_full_credit"]))
        self.assertEqual(judged(push(0, 0, HEAD, "a"), dict(QUIET, rst=0, in_ready="00"), drained=True),
                         ([], []))


@unittest.skipUnless(shutil.which("verilator"), "Verilator is required for the RTL run")
class OracleAgainstRtlTest(unittest.TestCase):
    """The real bench entry: normal control first, then RTL faults, in separate logs."""

    @classmethod
    def setUpClass(cls):
        cls.out = Path(tempfile.mkdtemp(prefix="sael-noc-oracle-out-"))
        cls.code = oracle.main(["--out", str(cls.out)])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out, ignore_errors=True)

    def records(self, name):
        return [json.loads(line) for line in (self.out / name).read_text(encoding="utf8").splitlines()]

    def test_normal_control_passes_and_covers_the_patterns(self):
        self.assertEqual(self.code, 0)
        head, *cases = self.records("normal.jsonl")
        self.assertEqual(head["kind"], "normal_control")
        normal = [c for c in cases if c["scenario"] != oracle.VIOLATION_SCENARIO]
        violation = [c for c in cases if c["scenario"] == oracle.VIOLATION_SCENARIO]
        self.assertEqual(len(normal), 2 * len(oracle.SCENARIOS))
        self.assertTrue(all(c["status"] == "pass" for c in normal),
                        [(c["caseId"], c["failures"][:2], c["svaFailures"]) for c in normal])
        # VP-NOC-11: recorded as an environment violation, never pass, and flagged by the DUT.
        self.assertTrue(violation and all(c["status"] == "environment_violation" and not c["failures"]
                                          for c in violation))
        facts = [c["facts"] for c in normal]
        total = {k: sum(f["checkpoints"][k] for f in facts) for k in oracle.CHECKPOINT_REFS}
        self.assertTrue(all(total.values()), total)
        for name in ("credit_zero_stalls", "zero_with_return", "same_vc_send_return",
                     "cross_vc_send_return", "contention_stalls", "owner_waits_with_others",
                     "tail_stalls", "singles", "resets_with_traffic"):
            self.assertGreater(sum(f[name] for f in facts), 0, name)

    def test_every_fault_is_killed_at_an_intended_checkpoint(self):
        faults = self.records("faults.jsonl")
        self.assertEqual([f["fault"] for f in faults], list(oracle.FAULTS))
        for fault in faults:
            with self.subTest(fault["fault"]):
                self.assertTrue(fault["killed"], fault)
        self.assertNotIn('"record": "fault"', (self.out / "normal.jsonl").read_text(encoding="utf8"))


if __name__ == "__main__":
    unittest.main()
