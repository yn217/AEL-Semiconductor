"""#347 / docs/46 §9.3 and §9.5 RAS-D01..D05 on small fixtures. Candidate contract, provisional fixture."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ras_exploration as ras

SECDED = dict(dataBits=64, checkBits=8, guaranteedCorrection=1, guaranteedDetection=2)


def by_id(cands):
    return {c["id"]: c for c in cands}


class RasExploration(unittest.TestCase):
    def test_grouped_weight_cannot_exceed_declared_guarantee(self):
        wide = dict(SECDED, guaranteedCorrection=3, guaranteedDetection=4)
        self.assertEqual(ras.expectation(wide, '3+')['status'], 'unknown')
        exact = dict(dataBits=3, checkBits=0, guaranteedCorrection=3, guaranteedDetection=3)
        self.assertEqual(ras.expectation(exact, '3+')['expected'], 'corrected')
        unknown = dict(SECDED, guaranteedDetection='unknown', guaranteedCorrection='unknown')
        self.assertEqual(ras.expectation(unknown, '1')['status'], 'unknown')

    def test_d01_one_bit_corrected_d02_two_bit_detected(self):
        self.assertEqual(ras.expectation(SECDED, "1")["expected"], "corrected")
        self.assertEqual(ras.expectation(SECDED, "2")["expected"], "detected")
        self.assertEqual(ras.expectation(SECDED, "0")["expected"], "no_injection")

    def test_d03_three_or_more_is_unknown_not_guaranteed(self):
        out = ras.expectation(SECDED, "3+")
        self.assertEqual((out["status"], out["expected"]), ("unknown", None))
        parity = dict(dataBits=8, checkBits=1, guaranteedCorrection=0, guaranteedDetection=1)
        self.assertEqual(ras.expectation(parity, "1")["expected"], "detected")
        self.assertEqual(ras.expectation(parity, "2")["status"], "unknown")

    def test_three_plus_defined_only_when_guarantee_covers_codeword(self):
        narrow = dict(dataBits=8, checkBits=4, guaranteedCorrection=3, guaranteedDetection=3)
        self.assertEqual(ras.expectation(narrow, "3+")["status"], "unknown")
        full = dict(dataBits=8, checkBits=4, guaranteedCorrection=12, guaranteedDetection=12)
        self.assertEqual(ras.expectation(full, "3+")["expected"], "corrected")

    def test_write_operation_has_no_correction_expectation(self):
        cands = by_id(ras.enumerate_candidates(SECDED))
        self.assertEqual(cands["RAS-weight-1-data-read"]["expected"], "corrected")
        self.assertIsNone(cands["RAS-weight-1-data-write"]["expected"])
        self.assertEqual(cands["RAS-weight-1-data-write"]["definition"], "unknown")
        self.assertEqual(cands["RAS-weight-1-data-write"]["reason"], "write-side expectation not specified")
        self.assertEqual(cands["RAS-weight-0-data-write"]["expected"], "no_injection")

    def test_candidates_cover_all_axes(self):
        cands = by_id(ras.enumerate_candidates(SECDED))
        for weight in ras.WEIGHTS:
            for op in ras.OPS:
                self.assertIn(f"RAS-weight-{weight}-data-{op}", cands)
        for weight in ("1", "2", "3+"):
            self.assertIn(f"RAS-weight-{weight}-check-read", cands)
        self.assertNotIn("RAS-weight-0-check-read", cands)
        for key in ("RAS-scrub_write-same-line", "RAS-reset_power-reset", "RAS-reset_power-power_restore",
                    "RAS-notification_mask-masked", "RAS-notification_mask-unmasked"):
            self.assertIn(key, cands)

    def test_d04_scrub_write_priority_undefined_unless_declared(self):
        key = "RAS-scrub_write-same-line"
        self.assertEqual(by_id(ras.enumerate_candidates(SECDED))[key]["definition"], "unknown")
        declared = by_id(ras.enumerate_candidates(SECDED, scrub_write_priority="write"))[key]
        self.assertEqual((declared["definition"], declared["priority"]), ("defined", "write"))
        with self.assertRaises(ValueError):
            ras.enumerate_candidates(SECDED, scrub_write_priority="whoever")

    def test_undeclared_reset_and_notification_rules_are_unknown(self):
        cands = by_id(ras.enumerate_candidates(SECDED))
        self.assertEqual(cands["RAS-reset_power-reset"]["definition"], "unknown")
        self.assertEqual(cands["RAS-notification_mask-masked"]["definition"], "unknown")
        cands = by_id(ras.enumerate_candidates(SECDED, reset_rule="r", notification_rule="n"))
        self.assertEqual(cands["RAS-reset_power-reset"]["definition"], "defined")

    def test_mapping_distinguishes_unexplored_not_applicable_and_unknown(self):
        cands = ras.enumerate_candidates(SECDED)
        obligations = [dict(id="OBL-1", candidateRefs=["RAS-weight-1-data-read"])]
        exclusions = [dict(candidateRef="RAS-weight-2-check-write", reason="no check-bit write port", anchorRef="ANC-1")]
        mapping = ras.map_to_obligations(cands, obligations, exclusions)
        state = {m["candidateRef"]: m for m in mapping}
        self.assertEqual(state["RAS-weight-1-data-read"]["state"], "explored")
        self.assertEqual(state["RAS-weight-1-data-read"]["obligationRefs"], ["OBL-1"])
        self.assertEqual(state["RAS-weight-2-check-write"]["state"], "not_applicable")
        self.assertEqual(state["RAS-weight-1-data-write"]["state"], "unknown")
        self.assertEqual(state["RAS-weight-3+-data-read"]["state"], "unknown")
        self.assertEqual(state["RAS-scrub_write-same-line"]["state"], "unknown")
        counts = ras.summarize(mapping)
        self.assertEqual(sum(counts.values()), len(cands))
        self.assertEqual(counts["not_applicable"], 1)
        self.assertEqual(state["RAS-weight-2-check-write"]["axes"]["applicability"], "not_applicable")
        self.assertEqual(state["RAS-weight-1-data-read"]["axes"]["obligation"], "covered")
        self.assertEqual(state["RAS-weight-1-data-read"]["axes"]["reachability"], "unknown")
        self.assertEqual(state["RAS-weight-1-data-read"]["axes"]["execution"], "not_recorded")
        self.assertEqual(state["RAS-weight-1-data-write"]["axes"]["obligation"], "uncovered")

    def test_exclusion_without_basis_and_bad_refs_are_rejected(self):
        cands = ras.enumerate_candidates(SECDED)
        with self.assertRaises(ValueError):
            ras.map_to_obligations(cands, [], [dict(candidateRef="RAS-weight-1-data-read", reason="x")])
        with self.assertRaises(ValueError):
            ras.map_to_obligations(cands, [dict(id="O", candidateRefs=["RAS-nope"])])
        with self.assertRaises(ValueError):
            ras.map_to_obligations(cands, [dict(id="O")])

    def test_invalid_protection_and_weight(self):
        for bad in (dict(SECDED, dataBits=0), dict(SECDED, checkBits=-1), dict(SECDED, guaranteedCorrection=3),
                    dict(SECDED, guaranteedDetection=True), {}):
            with self.assertRaises(ValueError):
                ras.enumerate_candidates(bad)
        with self.assertRaises(ValueError):
            ras.expectation(SECDED, "4")
        with self.assertRaises(ValueError):
            ras.enumerate_candidates(SECDED, notification_masks=())

    def test_d05_obligation_for_nonexistent_point_is_rejected(self):
        cands = ras.enumerate_candidates(SECDED)
        with self.assertRaises(ValueError):
            ras.map_to_obligations(cands, [dict(id="O", candidateRefs=["RAS-weight-1-data-observe"])])


if __name__ == "__main__":
    unittest.main()
