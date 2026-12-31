"""Fixed checker controls for wrong observation bits and cycles."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.analysis import checker_assessment as ca
from sael.analysis.checker_observation_preview import SIGNALS, assess_observations


def high_bits_only(rows, initial):
    # Deliberate checker mutation: ignore the low occupancy bit.
    reports = []
    for expected, row in zip(ca.fifo_oracle(rows, initial=initial), rows):
        if ((expected["occupancy"] & ~1) != (row["occupancy"] & ~1) or
                expected["wr_accept"] != row["wr_accept"] or expected["rd_accept"] != row["rd_accept"]):
            reports.append(dict(cycle=row["cycle"], checkpoint="CP-OCC"))
    return reports


def fixture(checker, bad=False):
    context = dict(snapshotId="S", profileId="P", instance="top.fifo", clock="clk",
                   reset="rst_n", enable="always", bounds="2 cycles")
    observations = {name: dict(signal="top.fifo." + name, lsb=0, width=4 if name == "occupancy" else 1,
                              phase="post" if name == "occupancy" else "sample",
                              clock="clk", instance="top.fifo") for name in SIGNALS}
    spec = dict(context, observations=observations, sourceAnchorRefs=["fifo.md#REQ-FIFO-004"],
                oracleRef="R", oracleDigest=ca.ORACLE_DIGEST, oracleApprovalRef="OA-1")
    binding = dict(context, observations={k: dict(v) for k, v in observations.items()},
                   checkerRef="K", checkerDigest=ca._digest(checker))
    row = dict(cycle=1, rst_n=1, wr_en=1, rd_en=1, wr_accept=0, rd_accept=1,
               occupancy=6 if bad else 7)
    case = dict(context, caseRef="C", kind="negative" if bad else "normal", rows=[row], initial=8,
                obligationRef="O", checkpointRef="CP-OCC", checkerRef="K", oracleRef="R",
                oracleApproved=True, oracleApprovalRef="OA-1", terminated=True,
                recordedCheckerDigest=ca._digest(checker), expected=dict(cycle=1, checkpoint="CP-OCC"))
    return case, spec, binding


class CheckerObservationPreviewTest(unittest.TestCase):
    def test_normal_and_negative_controls(self):
        case, spec, binding = fixture(ca.checker_full)
        self.assertEqual(assess_observations(case, ca.checker_full, spec, binding)["status"], "correct_accept")
        case, spec, binding = fixture(ca.checker_full, bad=True)
        self.assertEqual(assess_observations(case, ca.checker_full, spec, binding)["status"], "correct_reject")

    def test_declared_wrong_bit_and_phase(self):
        case, spec, binding = fixture(ca.checker_full)
        binding["observations"]["occupancy"]["lsb"] = 1
        binding["observations"]["occupancy"]["phase"] = "sample"
        result = assess_observations(case, ca.checker_full, spec, binding)
        self.assertEqual(result["status"], "inconclusive")
        self.assertIn("observation differs: occupancy.lsb", result["reasons"])
        self.assertIn("observation differs: occupancy.phase", result["reasons"])

    def test_matching_links_do_not_hide_wrong_bit_or_cycle(self):
        for checker in (high_bits_only, ca.checker_off_by_one_cycle):
            case, spec, binding = fixture(checker, bad=True)
            result = assess_observations(case, checker, spec, binding)
            self.assertEqual(result["status"], "false_negative", checker.__name__)
            self.assertFalse(result["approvable"])

    def test_stale_checker_and_missing_reset(self):
        case, spec, binding = fixture(ca.checker_full)
        binding["checkerDigest"] = "old"
        self.assertEqual(assess_observations(case, ca.checker_full, spec, binding)["status"], "inconclusive")
        case, spec, binding = fixture(ca.checker_full)
        del case["rows"][0]["rst_n"]
        self.assertEqual(assess_observations(case, ca.checker_full, spec, binding)["status"], "inconclusive")
        for field in ("terminated", "recordedCheckerDigest", "oracleApprovalRef"):
            case, spec, binding = fixture(ca.checker_full)
            del case[field]
            self.assertEqual(assess_observations(case, ca.checker_full, spec, binding)["status"], "inconclusive")


if __name__ == "__main__":
    unittest.main()
