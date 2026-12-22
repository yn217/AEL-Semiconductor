"""#349 / docs/46 §7 46-AT-01..05 and §9.5 RAS-D01..D05. Provisional SECDED fixture, not a product result.

The oracle is an independent extended-Hamming(8,4) codec written here; expectations come from actually decoding
flipped codewords, not from ras_contract output. AT-04 (GUI navigation) has no implementation and fails on purpose.
"""
import importlib
import itertools
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ras_contract as ras
import ras_exploration as rexp
import model_loader as ml

# contract layout: bits 0..3 data, bits 4..7 check
PROT = dict(id="PRT-A", protectedRefs=["mem.line"], codeKind="SECDED", dataBits=4, checkBits=4,
            guaranteedDetection=2, guaranteedCorrection=1, anchorRef="ANC-RAS")
SHAPE = dict(dataBits=4, checkBits=4, guaranteedCorrection=1, guaranteedDetection=2)
HAM_POS = [3, 5, 6, 7]  # d0..d3 at Hamming positions 3,5,6,7


def encode(data):
    h = [0] * 8
    for i, p in enumerate(HAM_POS):
        h[p] = (data >> i) & 1
    for p in (1, 2, 4):
        h[p] = sum(h[q] for q in range(1, 8) if q & p and q != p) % 2
    overall = sum(h[1:]) % 2
    return [(data >> i) & 1 for i in range(4)] + [h[1], h[2], h[4], overall]


def decode(word):
    h = [0] * 8
    for i, p in enumerate(HAM_POS):
        h[p] = word[i]
    h[1], h[2], h[4] = word[4], word[5], word[6]
    syn = 0
    for p in (1, 2, 4):
        if sum(h[q] for q in range(1, 8) if q & p) % 2:
            syn |= p
    parity = (sum(h[1:]) + word[7]) % 2
    if syn == 0 and parity == 0:
        return "no_error", sum(h[p] << i for i, p in enumerate(HAM_POS))
    if parity == 0:
        return "detected_uncorrectable", None
    if syn:
        h[syn] ^= 1
    return "corrected", sum(h[p] << i for i, p in enumerate(HAM_POS))


def oracle(data, positions):
    word = encode(data)
    for p in positions:
        word[p] ^= 1
    return decode(word)


def inj(positions, point="after_store"):
    return dict(id="INJ", targetRef="mem.line", bitPositions=positions, point=point)


def codes(findings):
    return [f["code"] for f in findings]


class Acceptance(unittest.TestCase):
    def test_at01_boundary_weights_match_oracle(self):
        for data in range(16):
            self.assertEqual(oracle(data, []), ("no_error", data))
            for pos in range(8):
                self.assertEqual(oracle(data, [pos]), ("corrected", data))
                self.assertEqual(ras.evaluate_case(PROT, inj([pos]))["guarantee"], "corrected")
            for pair in itertools.combinations(range(8), 2):
                self.assertEqual(oracle(data, pair)[0], "detected_uncorrectable")
                self.assertEqual(ras.evaluate_case(PROT, inj(list(pair)))["guarantee"], "detected_uncorrectable")
        self.assertEqual(ras.evaluate_case(PROT, inj([]))["guarantee"], "no_error")

    def test_at01_fault_overstated_guarantee_is_caught_by_oracle(self):
        claimed = ras.evaluate_case(dict(PROT, guaranteedCorrection=2), inj([0, 5]))["guarantee"]
        self.assertEqual(claimed, "corrected")
        self.assertNotEqual(claimed, oracle(0b1010, [0, 5])[0])

    def test_at02_fault_injection_findings_with_evidence(self):
        r = ras.evaluate_case(PROT, dict(inj([1]), id="INJ-7", targetRef="other.mem"))
        f = [x for x in r["findings"] if x["code"] == "TARGET_NOT_PROTECTED"]
        self.assertEqual((r["verdict"], len(f), f[0]["id"]), ("fail", 1, "INJ-7"))
        r = ras.evaluate_case(PROT, inj([1]), expectations=dict(correction="corrected"), observed=dict(correction="none"))
        self.assertEqual((r["verdict"], r["aspects"]["correction"]["expected"], r["aspects"]["correction"]["actual"]),
                         ("fail", "corrected", "none"))
        ok = ras.evaluate_case(PROT, inj([1]), expectations=dict(correction="corrected"), observed=dict(correction="corrected"))
        self.assertEqual(codes(ok["findings"]), [])
        self.assertEqual(ok["aspects"]["correction"]["status"], "match")
        self.assertIn("DUPLICATE_BIT_POSITION", codes(ras.evaluate_case(PROT, inj([1, 1]))["findings"]))

    def test_at03_unknown_undefined_not_applicable_are_distinct(self):
        r = ras.evaluate_case(PROT, inj([1]))
        self.assertEqual(r["aspects"]["notification"]["status"], "unknown")
        self.assertNotEqual(r["verdict"], "pass")
        self.assertEqual(ras.evaluate_case(dict(PROT, guaranteedCorrection=0), inj([1]))["guarantee"],
                         "detected_uncorrectable")
        unspecified = dict(PROT, guaranteedCorrection=None, guaranteedDetection=None)
        self.assertEqual(ras.evaluate_case(unspecified, inj([1]))["guarantee"], "unknown")
        self.assertEqual(ras.scrub_write_priority(None)["status"], "undefined")
        self.assertEqual(rexp.expectation(SHAPE, "3+")["status"], "unknown")
        cands = rexp.enumerate_candidates(SHAPE)
        excl = [dict(candidateRef="RAS-weight-2-check-write", reason="no port", anchorRef="A")]
        states = {m["candidateRef"]: m["state"] for m in rexp.map_to_obligations(cands, [], excl)}
        self.assertEqual(states["RAS-weight-2-check-write"], "not_applicable")
        self.assertEqual(states["RAS-weight-1-data-read"], "not_explored")
        self.assertEqual(states["RAS-weight-3+-data-read"], "unknown")

    @unittest.expectedFailure
    def test_at04_gui_navigation_between_source_and_rtl_pattern(self):
        try:
            view = importlib.import_module("ras_view")
        except ImportError:
            self.fail("ras_view not implemented: no GUI/API path from RAS records to source/RTL/pattern anchors")
        self.assertTrue(hasattr(view, "navigate"))

    def test_at05_old_snapshot_or_profile_is_stale_not_current(self):
        common = dict(snapshotId="S1", profileId="p", instancePath=["top"], sourceAnchorRefs=["A"], approval="draft")
        prot = dict(common, id="PROT-1", kind="Protection", protectedRefs=["SIG"], codeKind="SECDED", dataBits=4,
                    checkBits=4, guaranteedDetection=2, guaranteedCorrection=1, layoutRef="unknown")
        fault = dict(common, id="FI-1", kind="FaultInjection", targetRef="PROT-1", bitPositions=[1], eventRef="E",
                     injectionKind="flip", seed=1)

        def check(snapshot="S1", profile="p"):
            return [f["code"] for f in ml.check_ras_records([prot, fault], snapshot, profile)]

        self.assertEqual(check(), [])
        self.assertIn("RAS-STALE", check(snapshot="S2"))
        self.assertIn("RAS-STALE", check(profile="other"))

    def test_d01_one_bit_corrected_vs_fault(self):
        self.assertEqual(oracle(0b0110, [2]), ("corrected", 0b0110))
        self.assertEqual(ras.evaluate_case(PROT, inj([2]))["guarantee"], "corrected")
        self.assertNotEqual(ras.evaluate_case(dict(PROT, guaranteedCorrection=0), inj([2]))["guarantee"], "corrected")

    def test_d02_two_bit_detected_vs_fault(self):
        self.assertEqual(oracle(0b0110, [1, 6])[0], "detected_uncorrectable")
        self.assertEqual(ras.evaluate_case(PROT, inj([1, 6]))["guarantee"], "detected_uncorrectable")
        self.assertNotEqual(ras.evaluate_case(dict(PROT, guaranteedDetection=1), inj([1, 6]))["guarantee"],
                            "detected_uncorrectable")

    def test_d03_three_bits_not_guaranteed_and_oracle_miscorrects(self):
        wrong = [t for t in itertools.combinations(range(8), 3)
                 if oracle(0b0110, t)[0] == "corrected" and oracle(0b0110, t)[1] != 0b0110]
        self.assertTrue(wrong)
        for t in itertools.combinations(range(8), 3):
            r = ras.evaluate_case(PROT, inj(list(t)))
            self.assertEqual((r["guarantee"], r["scope"], r["verdict"]), ("outside_guarantee", "outside_guarantee", "unknown"))

    def test_d04_scrub_write_priority_undefined_vs_declared(self):
        self.assertEqual(ras.scrub_write_priority(None), dict(status="undefined", winner=None))
        self.assertEqual(ras.scrub_write_priority("scrub"), dict(status="defined", winner="scrub"))
        with self.assertRaises(ValueError):
            ras.scrub_write_priority("either")

    def test_d05_injection_observation_point_mismatch_vs_match(self):
        bad = ras.evaluate_case(PROT, inj([1], "after_store"), observe_point="before_store")
        self.assertIn("INJECTION_OBSERVATION_MISMATCH", codes(bad["findings"]))
        self.assertEqual(bad["verdict"], "fail")
        good = ras.evaluate_case(PROT, inj([1], "after_store"), observe_point="after_store")
        self.assertNotIn("INJECTION_OBSERVATION_MISMATCH", codes(good["findings"]))


if __name__ == "__main__":
    unittest.main()
