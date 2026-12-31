from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import checker_assessment as ca


def row(cycle, wr, rd, wa, ra, occ):
    return dict(cycle=cycle, wr_en=wr, rd_en=rd, wr_accept=wa, rd_accept=ra, occupancy=occ)


def full_normal():
    # Full (8) + simultaneous wr/rd: write 0, read 1, occupancy 8->7
    return [row(0, 1, 1, 0, 1, 7)]


CONTRACT = dict(snapshotId="S", obligationRef="O", checkpointRef="CP", checkerRef="K",
                oracleRef="R", clock="clk", reset="rst_n", bounds="8 cycles")


def reset_aware(rows, initial=0):
    if all(r.get("rst_n", 1) == 0 for r in rows):
        return [dict(cycle=r["cycle"], checkpoint="CP-RST") for r in rows
                if (r["occupancy"], r["wr_accept"], r["rd_accept"]) != (0, 0, 0)]
    return ca.checker_full(rows, initial)


class CheckerAssessmentTest(unittest.TestCase):
    def case(self, kind, rows, initial=8, **extra):
        return dict(dict(caseRef="C", kind=kind, rows=rows, initial=initial, oracleApproved=True,
                         **CONTRACT), **extra)

    def test_reset_clears_occupancy_and_wrong_checkpoint_is_not_detection(self):
        reset = [dict(row(0, 0, 0, 0, 0, 0), rst_n=0)]
        self.assertEqual(ca.assess(self.case("normal", reset), ca.checker_full)["status"], "correct_accept")
        bad = [row(0, 1, 1, 1, 1, 7)]
        case = self.case("negative", bad, expected=dict(cycle=0, checkpoint="CP-OCC"))
        def wrong_checkpoint(rows, initial):
            return [dict(cycle=0, checkpoint="CP-OCC")]
        self.assertEqual(ca.assess(case, wrong_checkpoint)["status"], "false_negative")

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

    def test_unsupported_signal_or_bad_type_is_unknown(self):
        extra = [dict(row(0, 0, 0, 0, 0, 8), foo=1)]
        r = ca.assess(self.case("normal", extra), ca.checker_full)
        self.assertEqual((r["oracleVerdict"], r["status"]), ("unknown", "inconclusive"))
        xbit = [row(0, 'x', 0, 0, 0, 8)]
        r = ca.assess(self.case("normal", xbit), ca.checker_full)
        self.assertEqual((r["oracleVerdict"], r["status"]), ("unknown", "inconclusive"))

    def test_reset_row_is_modelled_by_oracle(self):
        rst = [dict(row(0, 0, 0, 0, 0, 0), rst_n=0)]
        init4 = self.case("normal", rst, initial=4)
        self.assertEqual(ca.assess(init4, reset_aware)["status"], "correct_accept")
        self.assertEqual(ca.assess(init4, ca.checker_full)["status"], "correct_accept")
        bad = [dict(row(0, 0, 0, 0, 0, 3), rst_n=0)]
        self.assertEqual(ca.assess(self.case("negative", bad, initial=4,
                                             expected=dict(cycle=0, checkpoint="CP-RST")), reset_aware)["status"],
                         "correct_reject")

    def test_unapproved_oracle_or_missing_contract_is_unknown(self):
        ok = full_normal()
        unapproved = self.case("normal", ok, oracleApproved=False)
        self.assertEqual(ca.assess(unapproved, ca.checker_full)["status"], "inconclusive")
        no_contract = self.case("normal", ok, clock=None)
        r = ca.assess(no_contract, ca.checker_full)
        self.assertEqual((r["oracleVerdict"], r["status"]), ("unknown", "inconclusive"))

    def test_not_applicable_case_is_not_scored_as_detection(self):
        r = ca.assess(self.case("negative", full_normal(), applicable=False), ca.checker_suppressed)
        self.assertEqual((r["oracleVerdict"], r["status"]), ("not_applicable", "not_applicable"))
        r = ca.assess(self.case("negative", [row(0, 1, 1, 1, 1, 7)], applicable=False), ca.checker_full)
        self.assertEqual(r["status"], "not_applicable")
        self.assertIn("report outside applicability; separate judgement required", r["limitations"])

    def test_stale_result_after_checker_change(self):
        r = ca.assess(self.case("normal", full_normal(), recordedCheckerDigest="old"), ca.checker_full)
        self.assertEqual(r["status"], "stale")
        self.assertEqual(ca.summarize([r])["unresolved"], 1)

    def test_assessment_ref_is_stable_and_input_bound(self):
        a = ca.assess(self.case("normal", full_normal()), ca.checker_full)["assessmentRef"]
        b = ca.assess(self.case("normal", full_normal()), ca.checker_full)["assessmentRef"]
        c = ca.assess(self.case("normal", [row(0, 0, 0, 0, 0, 8)]), ca.checker_full)["assessmentRef"]
        self.assertEqual((a, a != c), (b, True))


if __name__ == "__main__":
    unittest.main()

class MissingCycleAssessmentTest(unittest.TestCase):
    def test_gap_in_trace_is_not_a_checker_verdict(self):
        from checker_assessment import _complete
        rows = [dict(cycle=i, rst_n=1, wr_en=0, rd_en=0, wr_accept=0, rd_accept=0, occupancy=0)
                for i in (0, 2)]
        self.assertFalse(_complete(rows))
