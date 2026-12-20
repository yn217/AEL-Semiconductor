"""Independent AXI write arbiter oracle (L32, REM-037): oracle rules and RTL fault controls."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import axi_write_arbiter_oracle as oracle

IDLE = dict(rst=1, awv="00", awr="00", awid0="1", awid1="2", awaddr0="00000100", awaddr1="00000200",
            awlen0="01", awlen1="00", awsize0="2", awsize1="2", awburst0="1", awburst1="1",
            wv="00", wr="00", wdata0="0000aaaa", wdata1="0000bbbb", wstrb0="f", wstrb1="f", wlast="00",
            bv="00", br="00", sbid="0", sbresp="0", mawv=0, mawr=0, mawid="0", mawaddr="00000000",
            mawlen="00", mawsize="0", mawburst="0", mwv=0, mwr=0, mwdata="00000000", mwstrb="0",
            mwlast=0, mbv=0, mbr=0, mbid="0", mbresp="0")


def trace(*changes):
    lines = []
    for cycle, change in enumerate(changes):
        row = dict(IDLE, **change)
        lines.append("E %d " % cycle + " ".join(str(row[f]) for f in oracle.FIELDS[1:]))
    return oracle.parse("\n".join(lines))


def judged(*changes):
    failures, violations, _ = oracle.judge("unit", trace(*changes))
    return sorted({f["checkpointId"] for f in failures}), sorted({v["kind"] for v in violations})


PENDING = dict(mawv=1, mawid="1", mawaddr="00000100", mawlen="01", mawsize="2", mawburst="1")


def one_transaction(w_beats, b):
    """Initiator 0: AW (LEN=1) accepted, target AW, then the given W rows and B rows."""
    return [dict(awv="01", awr="01"), PENDING, dict(PENDING, mawr=1), *w_beats, *b]


W0 = dict(wv="01", wr="01", wlast="00", mwv=1, mwr=1, mwdata="0000aaaa", mwstrb="f", mwlast=0)
W1 = dict(W0, wlast="01", mwlast=1)
B = dict(bv="01", br="01", mbv=1, mbr=1, sbid="1", mbid="1")


class OracleRuleTest(unittest.TestCase):
    """Hand-written port traces, no simulator: the rules themselves."""

    def test_legal_transaction_passes(self):
        self.assertEqual(judged(*one_transaction([W0, W1], [B])), ([], []))

    def test_round_robin_follows_completion(self):
        both = dict(awv="11", awr="01")
        after = dict(awv="11", awr="10")  # initiator 0 completed, so 1 is next
        rows = [both, PENDING, dict(PENDING, mawr=1), W0, W1, B, after]
        self.assertEqual(judged(*rows), ([], []))
        self.assertEqual(judged(*rows[:-1], dict(awv="11", awr="01")), (["aw_arbitration"], []))

    def test_other_initiator_never_gets_w_or_b(self):
        bad_w = dict(W0, wr="11")
        self.assertEqual(judged(*one_transaction([bad_w, W1], [B]))[0], ["w_owner_only"])
        bad_b = dict(B, bv="11")
        self.assertEqual(judged(*one_transaction([W0, W1], [bad_b]))[0], ["b_routing"])

    def test_w_is_held_until_target_aw(self):
        rows = [dict(awv="01", awr="01"), dict(PENDING, wv="01", wr="01", mwv=1, mwr=1)]
        self.assertIn("no_w_before_aw", judged(*rows)[0])

    def test_wlast_presented_does_not_release(self):
        stalled_last = dict(W1, wr="00", mwr=0)
        closed = dict(stalled_last, mwv=0)
        self.assertEqual(judged(*one_transaction([W0, stalled_last, W1], [B])), ([], []))
        self.assertIn("beat_release", judged(*one_transaction([W0, closed], []))[0])

    def test_no_new_aw_until_b(self):
        stalled_b = dict(bv="01", br="00", mbv=1, mbr=0, sbid="1", mbid="1", awv="10", awr="10")
        self.assertIn("aw_only_when_idle", judged(*one_transaction([W0, W1], [stalled_b]))[0])

    def test_environment_violations_are_not_success(self):
        early_last = dict(W0, wlast="01", mwlast=1)
        self.assertEqual(judged(*one_transaction([early_last, W1], [B])), ([], ["bad_last"]))
        wrong_id = dict(B, sbid="7", mbid="7")
        self.assertEqual(judged(*one_transaction([W0, W1], [wrong_id])), ([], ["bad_bid"]))

    def test_reset_holds_everything_off(self):
        self.assertEqual(judged(dict(rst=0)), ([], []))
        self.assertEqual(judged(dict(rst=0, awv="01", awr="01")), (["reset_holds_off"], []))


@unittest.skipUnless(shutil.which("verilator"), "Verilator is required for the RTL run")
class OracleAgainstRtlTest(unittest.TestCase):
    """The real bench entry: normal control first, then RTL faults, in separate logs."""

    @classmethod
    def setUpClass(cls):
        cls.out = Path(tempfile.mkdtemp(prefix="sael-axi-oracle-out-"))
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
        # VP-AWA-10: violations are recorded, never reported as pass.
        self.assertTrue(violation and all(c["status"] == "environment_violation" for c in violation))
        kinds = {v["kind"] for c in violation for v in c["environmentViolations"]}
        self.assertEqual(kinds, {"bad_last", "bad_bid"})
        facts = {c["caseId"]: c["facts"] for c in normal}
        total = {k: sum(f["checkpoints"][k] for f in facts.values()) for k in oracle.CHECKPOINT_REFS}
        self.assertTrue(all(total.values()), total)
        self.assertGreater(facts["both-s1"]["both_requesting_grants"], 10)        # VP-AWA-01/07
        self.assertLessEqual(abs(facts["both-s1"]["grants"][0] - facts["both-s1"]["grants"][1]), 1)
        self.assertGreater(facts["stall-s1"]["aw_stall_cycles"], 50)              # VP-AWA-02
        self.assertGreater(facts["early-s1"]["early_w_cycles"], 50)               # VP-AWA-03
        self.assertGreater(facts["wlast-s1"]["other_w_during_write"], 0)          # VP-AWA-04
        self.assertGreater(facts["wlast-s1"]["wlast_stall_cycles"], 20)           # VP-AWA-05
        self.assertGreater(facts["bstall-s1"]["b_stall_cycles"], 50)              # VP-AWA-06
        self.assertEqual(facts["maxlen-s1"]["max_len"], 255)                      # VP-AWA-09
        phases = set(facts["reset-s1"]["reset_in_phase"]) | set(facts["reset-s7"]["reset_in_phase"])
        self.assertTrue({"aw_pending", "write", "resp"} <= phases, phases)        # VP-AWA-08

    def test_every_fault_is_killed_at_an_intended_checkpoint(self):
        faults = self.records("faults.jsonl")
        self.assertEqual([f["fault"] for f in faults], list(oracle.FAULTS))
        for fault in faults:
            with self.subTest(fault["fault"]):
                self.assertTrue(fault["killed"], fault)
        self.assertNotIn('"record": "fault"', (self.out / "normal.jsonl").read_text(encoding="utf8"))


if __name__ == "__main__":
    unittest.main()
