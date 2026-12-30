import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import plan_coverage as pc


class PlanCoverageTests(unittest.TestCase):
    def test_incomplete_stimulus_or_observation_does_not_plan_obligation(self):
        pattern = dict(requirements=["R"], viewpoints=["V"],
                       stimulus=[dict(id="S", event="clock edge", action="read", repeat=1)],
                       expected=[dict(stimulusRef="S", timing="next edge", expected="pointer holds",
                                      observables=["rd_ptr"], obligationRefs=["O"])])
        obligations = {"O": dict(requirementId="R", viewpoint="V")}
        self.assertEqual(pc.planned_obligation_refs(pattern, obligations), {"O"})
        pattern["expected"][0]["observables"].append("TBC")
        self.assertEqual(pc.planned_obligation_refs(pattern, obligations), set())
        pattern["expected"][0]["observables"].pop()
        pattern["stimulus"][0]["action"] = "TBD"
        self.assertEqual(pc.planned_obligation_refs(pattern, obligations), set())
        pattern["stimulus"][0]["action"] = "read"
        pattern["preconditions"] = [dict(id="PRE", text="未確定")]
        self.assertEqual(pc.planned_obligation_refs(pattern, obligations), set())
        pattern["preconditions"][0]["text"] = "FIFO is empty"
        self.assertEqual(pc.planned_obligation_refs(pattern, obligations), {"O"})

    def test_issue_example_1000_800_650_50(self):
        E = {f"O{i}" for i in range(1000)}
        P = {f"O{i}" for i in range(800)}
        A = {f"O{i}" for i in range(650)}
        X = {f"O{i}" for i in range(950, 1000)}
        r = pc.compute(E, P, A, X)
        self.assertEqual((r["plannedRatio"], r["approvedRatio"]), (0.8, 0.65))
        self.assertEqual(len(r["remaining"]), 300)
        self.assertEqual(len(r["unplanned"]), 200)
        self.assertEqual(r["denominator"], 1000)

    def test_pattern_count_is_not_coverage(self):
        pats = [dict(status="approved", obligations=["O1"]) for _ in range(1200)]
        P, A = pc.obligations_by_status(pats)
        r = pc.compute({"O1", "O2"}, P, A, ())
        self.assertEqual(r["approvedRatio"], 0.5)
        self.assertEqual(r["remaining"], ["O2"])

    def test_nm_and_status_filtering(self):
        pats = [dict(status="approved", obligations=["O1", "O2"]),
                dict(status="draft", obligations=["O2", "O3"]),
                dict(status="rejected", obligations=["O4"])]
        P, A = pc.obligations_by_status(pats)
        self.assertEqual((P, A), ({"O1", "O2", "O3"}, {"O1", "O2"}))

    def test_zero_denominator_has_no_ratio(self):
        r = pc.compute((), {"X"}, {"X"}, ())
        self.assertIsNone(r["plannedRatio"])
        self.assertIsNone(r["approvedRatio"])
        self.assertTrue(r["warnings"])

    def test_unknown_and_provisional_denominator(self):
        r = pc.compute({"O1"}, {"O1"}, {"O1"}, (), "UNKNOWN")
        self.assertIsNone(r["plannedRatio"])
        self.assertIsNone(r["denominator"])
        r = pc.compute({"O1"}, {"O1"}, {"O1"}, (), "PROVISIONAL")
        self.assertEqual(r["plannedRatio"], 1.0)
        self.assertIn("denominator is provisional", r["warnings"])
        with self.assertRaises(ValueError):
            pc.compute({"O1"}, (), (), (), "BAD")

    def test_exclusion_keeps_original_denominator_and_flags_overlap(self):
        r = pc.compute({"O1", "O2"}, (), (), {"O2", "OUT"})
        self.assertEqual((r["denominator"], r["excluded"], r["remaining"]), (2, 1, ["O1"]))
        self.assertEqual(r["plannedRatio"], 0.0)
        r = pc.compute({"O1"}, {"O1"}, {"O1"}, {"O1"})
        self.assertEqual(r["exclusionOverlap"], ["O1"])
        self.assertEqual(r["excluded"], 0)

    def test_row_aggregate_is_union(self):
        exp = {"R1": ["O1", "O2"], "R2": ["O2", "O3"]}
        pats = [dict(status="approved", obligations=["O2"])]
        agg = pc.aggregate(exp, pats, ["R1", "R2"])
        self.assertEqual((agg["denominator"], agg["approved"]), (3, 1))
        self.assertEqual(pc.matrix(exp, pats)["R1"]["approved"], 1)


if __name__ == "__main__":
    unittest.main()
