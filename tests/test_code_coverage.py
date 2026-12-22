from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from code_coverage import evaluate


def reg(i, kind):
    return dict(id=i, metricKind=kind)


def meas(i, hits=None, status="measured", ex=None):
    return dict(regionRef=i, hitCount=hits, status=status, exclusionRef=ex)


class T(unittest.TestCase):
    def test_line_full_branch_short(self):
        r = evaluate([reg("L", "line"), reg("B1", "branch"), reg("B2", "branch")],
                     [meas("L", 3), meas("B1", 1), meas("B2", 0)])
        self.assertEqual(r["metrics"]["line"]["status"], "complete")
        self.assertEqual(r["metrics"]["branch"]["status"], "shortfall")
        self.assertEqual(r["metrics"]["statement"]["status"], "not_evaluated")
        self.assertEqual(r["specObligationSatisfaction"], "unknown")

    def test_unmeasured_vs_hit0(self):
        r = evaluate([reg("A", "toggle"), reg("B", "toggle"), reg("C", "toggle")],
                     [meas("A", 0), meas("C", None, "unmeasured")])
        c = r["metrics"]["toggle"]["counts"]
        self.assertEqual((c["hit0"], c["unmeasured"]), (1, 2))

    def test_unreachable_needs_evidence(self):
        regs = [reg("F", "fsm")]
        m = [meas("F", 0, "unreachable", "E1")]
        self.assertEqual(evaluate(regs, m)["regions"][0]["state"], "unknown")
        self.assertEqual(evaluate(regs, m, [dict(id="E1")])["regions"][0]["state"], "unknown")
        e = [dict(id="E1", formalEvidenceRef="F-1")]
        self.assertEqual(evaluate(regs, m, e)["regions"][0]["state"], "unreachable_candidate")
        e = [dict(id="E1", humanRationale="why", approval="approved")]
        r = evaluate(regs, m, e)
        self.assertEqual(r["regions"][0]["state"], "excluded")
        self.assertIsNone(r["metrics"]["fsm"]["percent"])

    def test_exclusion_unapproved_and_hits(self):
        m = [meas("X", 0, "excluded", "E1")]
        self.assertEqual(evaluate([reg("X", "line")], m, [dict(id="E1")])["regions"][0]["state"], "unknown")
        m = [meas("X", 2, "excluded", "E1")]
        e = [dict(id="E1", approval="approved")]
        self.assertEqual(evaluate([reg("X", "line")], m, e)["regions"][0]["state"], "unknown")

    def test_no_average_and_percent_per_metric(self):
        r = evaluate([reg("L", "line"), reg("C", "condition")], [meas("L", 1), meas("C", 0)])
        self.assertEqual(r["metrics"]["line"]["percent"], 100.0)
        self.assertEqual(r["metrics"]["condition"]["percent"], 0.0)
        self.assertNotIn("percent", r)

    def test_unsupported_kind_conflict_invalid_duplicates(self):
        r = evaluate([reg("U", "path"), reg("D", "line"), reg("D", "line"), reg("K", "line"), reg("N", "line")],
                     [meas("D", 1), meas("K", 1), meas("K", 0), meas("N", -1)])
        self.assertEqual(r["unsupportedRegions"], ["U"])
        self.assertEqual(r["metrics"]["line"]["total"], 3)
        states = {d["regionRef"]: d["state"] for d in r["regions"]}
        self.assertEqual((states["U"], states["K"], states["N"]), ("unknown",) * 3)

    def test_identical_duplicate_measurement_not_double_counted(self):
        r = evaluate([reg("D", "line")], [meas("D", 1), meas("D", 1)])
        self.assertEqual(r["metrics"]["line"]["counts"]["covered"], 1)


if __name__ == "__main__":
    unittest.main()
