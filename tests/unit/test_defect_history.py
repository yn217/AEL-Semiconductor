from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import defect_history as dh

CUR = dict(snapshotId="S2", profileId="P", ipReleaseRef="fifo@2", instanceRef="top.f")
FAIL = dict(runId="R1", status="fail", manifestRef="M1", logRef="L1", **CUR)
PASS = dict(FAIL, runId="R2", status="pass", manifestRef="M2", logRef="L2")


class DefectHistoryTest(unittest.TestCase):
    def test_before_and_after_pin_distinct_versions_and_logs(self):
        old = dict(CUR, snapshotId="S1", ipReleaseRef="fifo@1")
        failure = dict(FAIL, **old)
        r = dh.link_regression("D1", failure, PASS, CUR, "rtl_fix", ["EV"], baseline=old)
        self.assertEqual(r["state"], "reproduced_and_fixed")
        self.assertEqual((r["before"]["logRef"], r["after"]["logRef"]), ("L1", "L2"))
        self.assertEqual(dh.link_regression("D1", failure, dict(PASS, logRef="L1"), CUR,
                                            "rtl_fix", ["EV"], baseline=old)["state"], "unjudged")
        self.assertEqual(dh.link_regression("D1", dict(failure, logRef=None), PASS, CUR,
                                            "rtl_fix", ["EV"], baseline=old)["state"], "unjudged")
    def test_log_digest_retained_and_shared_digest_unjudged(self):
        r = dh.link_regression("D1", dict(FAIL, logDigest="sha256:a"), dict(PASS, logDigest="sha256:b"),
                               CUR, "rtl_fix", ["EV"])
        self.assertEqual((r["before"]["logDigest"], r["after"]["logDigest"]), ("sha256:a", "sha256:b"))
        r = dh.link_regression("D1", dict(FAIL, logDigest="sha256:a"), dict(PASS, logDigest="sha256:a"),
                               CUR, "rtl_fix", ["EV"])
        self.assertEqual((r["state"], r["reason"]), ("unjudged", "same_log_for_before_and_after"))
    def test_fail_then_pass_separate_runs(self):
        r = dh.link_regression("D1", FAIL, PASS, CUR, "rtl_fix", ["EV-1"], "python run.py")
        self.assertEqual(r["state"], "reproduced_and_fixed")
        self.assertEqual((r["before"]["runRef"], r["after"]["runRef"]), ("R1", "R2"))
        self.assertFalse(r["independentlyAccepted"])

    def test_not_run_is_unjudged(self):
        for p in (None, dict(PASS, status="timeout"), dict(PASS, status="not_run")):
            self.assertEqual(dh.link_regression("D1", FAIL, p, CUR, "k", ["E"])["state"], "unjudged")

    def test_stale_same_run_no_basis(self):
        self.assertEqual(dh.link_regression("D", FAIL, dict(PASS, snapshotId="S1"), CUR, "k", ["E"])["state"], "stale")
        self.assertEqual(dh.link_regression("D", FAIL, FAIL, CUR, "k", ["E"])["state"], "unjudged")
        self.assertEqual(dh.link_regression("D", FAIL, PASS, CUR, "k")["state"], "unjudged")

    def test_abnormal_outcomes(self):
        self.assertEqual(dh.link_regression("D", dict(PASS, runId="R0", logRef="L0"), PASS, CUR, "k", ["E"])["state"], "not_reproduced")
        self.assertEqual(dh.link_regression("D", FAIL, dict(FAIL, runId="R3", logRef="L3"), CUR, "k", ["E"])["state"], "fix_not_confirmed")
        self.assertEqual(dh.judge_run(dict(PASS, provenance="synthetic"), CUR)["result"], "unjudged")

    def test_occurrence_synthetic_not_verified(self):
        base = dict(runRef="R", manifestRef="M", snapshotId="S", failureSignatureRef="F")
        self.assertEqual(dh.register_occurrence("D", dict(base, origin="synthetic"))["reproduction"], "unverified")
        self.assertEqual(dh.register_occurrence("D", dict(base, origin="simulation"))["reproduction"], "verified")
        with self.assertRaises(ValueError):
            dh.register_occurrence("D", dict(origin="x"))

    def test_controls(self):
        r = dh.evaluate_controls([dict(id="N", role="normal", run=PASS), dict(id="A", role="abnormal", run=FAIL),
                                  dict(id="U", role="unsupported", run=dict(status="unsupported")),
                                  dict(id="N2", role="normal", run=None)], CUR)
        self.assertEqual([c["id"] for c in r["confirmed"]], ["N", "A", "U"])
        self.assertEqual([c["id"] for c in r["remaining"]], ["N2"])
        with self.assertRaises(ValueError):
            dh.evaluate_controls([dict(role="x")], CUR)


if __name__ == "__main__":
    unittest.main()

class UnknownScopeTest(unittest.TestCase):
    def test_unknown_origin_and_scope_cannot_verify(self):
        occurrence = dict(runRef="R", manifestRef="M", snapshotId="S", failureSignatureRef="F")
        self.assertEqual(dh.register_occurrence("D", occurrence)["reproduction"], "unverified")
        self.assertEqual(dh.judge_run(PASS, {})["result"], "unjudged")
