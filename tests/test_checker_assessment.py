from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import checker_assessment as ca


def row(cycle, wr, rd, wa, ra, occ):
    return dict(cycle=cycle, wr_en=wr, rd_en=rd, wr_accept=wa, rd_accept=ra, occupancy=occ)


def full_normal():
    # Full (8) + simultaneous wr/rd: write 0, read 1, occupancy 8->7
    return [row(0, 1, 1, 0, 1, 7)]


class CheckerAssessmentTest(unittest.TestCase):
    def case(self, kind, rows, initial=8, **extra):
        return dict(caseRef="C", kind=kind, rows=rows, initial=initial, **extra)

    def test_earlier_unrelated_report_does_not_count_as_detection(self):
        case = self.case('negative', [row(0, 0, 0, 0, 0, 8), row(1, 1, 1, 1, 1, 7)],
                         expected=dict(cycle=1, checkpoint='CP-ACCEPT'))
        def early(rows, initial):
            return [dict(cycle=1, checkpoint='CP-ACCEPT'), dict(cycle=0, checkpoint='OTHER')]
        self.assertEqual(ca.assess(case, early)['status'], 'false_negative')

    def test_unknown_bit_or_duplicate_cycle_is_inconclusive(self):
        for rows in ([row(0, 'X', 0, 0, 0, 8)], [row(0, 0, 0, 0, 0, 8)] * 2):
            self.assertEqual(ca.assess(self.case('normal', rows), ca.checker_full)['status'], 'inconclusive')

    def test_normal_control_accepts(self):
        for chk in (ca.checker_full, ca.checker_occupancy_only):
            self.assertEqual(ca.assess(self.case("normal", full_normal()), chk)["status"], "correct_accept")

    def test_wrong_bit_missed_by_occupancy_only_checker(self):
        bad = [row(0, 1, 1, 1, 1, 7)]  # both accepted at Full, occupancy value still 7
        case = self.case("negative", bad, expected=dict(cycle=0, checkpoint="CP-ACCEPT"))
        self.assertEqual(ca.assess(case, ca.checker_occupancy_only)["status"], "false_negative")
        self.assertEqual(ca.assess(case, ca.checker_full)["status"], "correct_reject")

    def test_wrong_cycle_and_wrong_checkpoint_not_detection(self):
        bad = [row(0, 1, 1, 1, 1, 7)]
        case = self.case("negative", bad, expected=dict(cycle=0, checkpoint="CP-ACCEPT"))
        r = ca.assess(case, ca.checker_off_by_one_cycle)
        self.assertEqual((r["status"], r["checkerVerdict"]), ("false_negative", "fail"))
        occ_bad = [row(0, 1, 1, 0, 1, 8)]
        case = self.case("negative", occ_bad, expected=dict(cycle=0, checkpoint="CP-ACCEPT"))
        self.assertEqual(ca.assess(case, ca.checker_full)["status"], "false_negative")

    def test_suppressed_report_and_false_positive(self):
        bad = [row(0, 1, 1, 1, 1, 7)]
        self.assertEqual(ca.assess(self.case("negative", bad), ca.checker_suppressed)["status"], "false_negative")
        wrong = lambda r, i: [dict(cycle=0, checkpoint="X")]
        self.assertEqual(ca.assess(self.case("normal", full_normal()), wrong)["status"], "false_positive")

    def test_missing_observation_unterminated_error_not_run(self):
        missing = [dict(cycle=0, wr_en=1, rd_en=1, wr_accept=1)]
        r = ca.assess(self.case("negative", missing), ca.checker_suppressed)
        self.assertEqual((r["oracleVerdict"], r["checkerVerdict"], r["status"]),
                         ("unknown", "unobserved", "inconclusive"))
        bad = [row(0, 1, 1, 1, 1, 7)]
        self.assertEqual(ca.assess(self.case("negative", bad, terminated=False),
                                   ca.checker_suppressed)["status"], "inconclusive")

        def boom(r, i):
            raise RuntimeError
        self.assertEqual(ca.assess(self.case("normal", full_normal()), boom)["status"], "error")
        self.assertEqual(ca.assess(self.case("normal", full_normal()), ca.checker_full, ran=False)["status"], "not_run")

    def test_wrong_occupancy_bit_and_wrong_cycle_position(self):
        # occupancy 6 instead of 7 (one-bit-pattern error) must be caught at the exact cycle
        rows = [row(0, 0, 0, 0, 0, 8), row(1, 1, 1, 0, 1, 6)]
        r = ca.assess(self.case("negative", rows, expected=dict(cycle=1, checkpoint="CP-OCC")), ca.checker_full)
        self.assertEqual((r["status"], r["firstMismatchRef"]), ("correct_reject", "occupancy@1"))
        r = ca.assess(self.case("negative", rows, expected=dict(cycle=0, checkpoint="CP-OCC")), ca.checker_full)
        self.assertEqual(r["status"], "false_negative")

    def test_link_or_matching_pass_alone_never_approves(self):
        res = [ca.assess(self.case("normal", full_normal(), traceRef="TR-1"), ca.checker_full),
               ca.assess(self.case("negative", [row(0, 1, 1, 1, 1, 7)], traceRef="TR-2",
                                   expected=dict(cycle=0, checkpoint="CP-ACCEPT")), ca.checker_full)]
        self.assertEqual([r["status"] for r in res], ["correct_accept", "correct_reject"])
        self.assertFalse(ca.summarize(res)["approvable"])

    def test_empty_simultaneous_oracle(self):
        ok = [row(0, 1, 1, 1, 0, 1)]
        self.assertEqual(ca.assess(self.case("normal", ok, initial=0), ca.checker_full)["status"], "correct_accept")

    def test_summary_separates_and_never_approves(self):
        bad = [row(0, 1, 1, 1, 1, 7)]
        exp = dict(cycle=0, checkpoint="CP-ACCEPT")
        res = [ca.assess(self.case("normal", full_normal()), ca.checker_full),
               ca.assess(self.case("negative", bad, expected=exp), ca.checker_full),
               ca.assess(self.case("negative", bad, expected=exp), ca.checker_occupancy_only)]
        s = ca.summarize(res)
        self.assertEqual((s["normal"]["candidates"], s["negative"]["candidates"]), (1, 2))
        self.assertEqual(s["unresolved"], 1)
        self.assertFalse(s["approvable"])
        self.assertIsNone(s["detectionRate"])


if __name__ == "__main__":
    unittest.main()
