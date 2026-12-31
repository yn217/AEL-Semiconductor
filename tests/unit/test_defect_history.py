from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import defect_history as dh

CUR = dict(snapshotId="S2", profileId="P", ipReleaseRef="fifo@2", instanceRef="top.f")
OLD = dict(CUR, snapshotId="S1", ipReleaseRef="fifo@1")
FAIL = dict(runId="R1", status="fail", manifestRef="M1", logRef="L1", logDigest="L1hash", manifestDigest="M1hash", provenance="simulation", terminated=True, caseRef="C", caseRevision=1, stimulusDigest="stim", expectationDigest="exp", failureSignatureRef="sig", rootCauseRef="root", rootCauseEvidenceRef="cause-log", fixRef="FIX", **OLD)
PASS = dict(FAIL, runId="R2", status="pass", manifestRef="M2", logRef="L2", logDigest="L2hash", manifestDigest="M2hash", **CUR)


def link(*args, **kwargs):
    if len(args) > 5 and args[5]:
        args = (*args[:5], [*args[5], "FIX"], *args[6:])
    kwargs.setdefault("baseline", OLD)
    return dh.link_regression(*args, **kwargs)

class DefectHistoryTest(unittest.TestCase):
    def test_missing_version_change_and_unverified_run_evidence(self):
        self.assertEqual(dh.link_regression("D", FAIL, PASS, CUR, "fix", ["E"])["reason"], "baseline_missing")
        self.assertEqual(dh.link_regression("D", dict(FAIL, **CUR), PASS, CUR, "fix", ["E"],
                                            baseline=CUR)["reason"], "no_fix_version_change")
        for field in ("provenance", "terminated", "manifestDigest", "logDigest"):
            run = dict(PASS)
            del run[field]
            self.assertEqual(dh.judge_run(run, CUR)["result"], "unjudged")
        self.assertEqual(link("D", FAIL, dict(PASS, stimulusDigest="other"), CUR, "fix", ["E"])["state"], "unjudged")

    def test_before_and_after_pin_distinct_versions_and_logs(self):
        old = dict(CUR, snapshotId="S1", ipReleaseRef="fifo@1")
        failure = dict(FAIL, **old)
        r = link("D1", failure, PASS, CUR, "rtl_fix", ["EV"], baseline=old)
        self.assertEqual(r["state"], "reproduced_and_fixed")
        self.assertEqual((r["before"]["logRef"], r["after"]["logRef"]), ("L1", "L2"))
        self.assertEqual(link("D1", failure, dict(PASS, logRef="L1"), CUR,
                                            "rtl_fix", ["EV"], baseline=old)["state"], "unjudged")
        self.assertEqual(link("D1", dict(failure, logRef=None), PASS, CUR,
                                            "rtl_fix", ["EV"], baseline=old)["state"], "unjudged")
    def test_log_digest_retained_and_shared_digest_unjudged(self):
        r = link("D1", dict(FAIL, logDigest="sha256:a"), dict(PASS, logDigest="sha256:b"),
                               CUR, "rtl_fix", ["EV"])
        self.assertEqual((r["before"]["logDigest"], r["after"]["logDigest"]), ("sha256:a", "sha256:b"))
        r = link("D1", dict(FAIL, logDigest="sha256:a"), dict(PASS, logDigest="sha256:a"),
                               CUR, "rtl_fix", ["EV"])
        self.assertEqual((r["state"], r["reason"]), ("unjudged", "same_log_for_before_and_after"))
    def test_fail_then_pass_separate_runs(self):
        r = link("D1", FAIL, PASS, CUR, "rtl_fix", ["EV-1"], "python run.py")
        self.assertEqual(r["state"], "reproduced_and_fixed")
        self.assertEqual((r["before"]["runRef"], r["after"]["runRef"]), ("R1", "R2"))
        self.assertFalse(r["independentlyAccepted"])

    def test_not_run_is_unjudged(self):
        for p in (None, dict(PASS, status="timeout"), dict(PASS, status="not_run")):
            self.assertEqual(link("D1", FAIL, p, CUR, "k", ["E"])["state"], "unjudged")

    def test_stale_same_run_no_basis(self):
        self.assertEqual(link("D", FAIL, dict(PASS, snapshotId="S1"), CUR, "k", ["E"])["state"], "stale")
        self.assertEqual(link("D", FAIL, FAIL, CUR, "k", ["E"])["state"], "unjudged")
        self.assertEqual(link("D", FAIL, PASS, CUR, "k")["state"], "unjudged")

    def test_abnormal_outcomes(self):
        self.assertEqual(link("D", dict(PASS, runId="R0", logRef="L0", logDigest="L0hash", **OLD), PASS, CUR, "k", ["E"])["state"], "not_reproduced")
        self.assertEqual(link("D", FAIL, dict(FAIL, runId="R3", logRef="L3", logDigest="L3hash", **CUR), CUR, "k", ["E"])["state"], "fix_not_confirmed")
        self.assertEqual(dh.judge_run(dict(PASS, provenance="synthetic"), CUR)["result"], "unjudged")

    def test_occurrence_synthetic_not_verified(self):
        base = dict(runRef="R", manifestRef="M", snapshotId="S", profileId="P", ipReleaseRef="fifo@2",
                    failureSignatureRef="F", instanceRef="top.f")
        self.assertEqual(dh.register_occurrence("D", dict(base, origin="synthetic"))["reproduction"], "unverified")
        self.assertEqual(dh.register_occurrence("D", dict(base, origin="simulation"))["reproduction"], "verified")
        with self.assertRaises(ValueError):
            dh.register_occurrence("D", dict(origin="x"))

    def test_occurrence_requires_profile_and_ip_release(self):
        base = dict(runRef="R", manifestRef="M", snapshotId="S", profileId="P", ipReleaseRef="fifo@2",
                    failureSignatureRef="F", instanceRef="top.f", origin="simulation")
        for k in ("profileId", "ipReleaseRef"):
            self.assertEqual(dh.register_occurrence("D", {x: v for x, v in base.items() if x != k})["reproduction"],
                             "unverified")

    def test_version_keys_required_for_current_and_run(self):
        for k in dh.VERSION_KEYS:
            partial = {x: v for x, v in CUR.items() if x != k}
            self.assertEqual(dh.judge_run(PASS, partial), dict(result="unjudged", reason="current_scope_missing"))
            self.assertEqual(dh.judge_run(dict(PASS, **{k: "other"}), CUR)["result"], "stale")

    def test_run_identity_required(self):
        self.assertEqual(link("D", dict(FAIL, runId=None), PASS, CUR, "k", ["E"])["state"], "unjudged")
        self.assertEqual(dh.judge_run(dict(PASS, runId=None), CUR)["reason"], "run_identity_missing")

    def test_defect_cause_escape_records_are_separate_and_validated(self):
        d = dh.register_defect(dict(id="D", revision=1, projectRef="P", title="t", lifecycle="open"))
        self.assertEqual((d["lifecycle"], d["occurrenceRefs"]), ("open", []))
        c = dh.register_cause(dict(id="C", defectRef="D", layer="unknown"))
        self.assertEqual(c["layer"], "unknown")
        e = dh.register_escape(dict(id="E", defectRef="D", cause="missing_stimulus"))
        self.assertEqual(e["cause"], "missing_stimulus")
        with self.assertRaises(ValueError):
            dh.register_defect(dict(id="D", revision=1, projectRef="P", title="t", lifecycle="done"))
        with self.assertRaises(ValueError):
            dh.register_cause(dict(id="C", defectRef="D", layer="guess"))
        with self.assertRaises(ValueError):
            dh.register_escape(dict(id="E", defectRef="D"))

    def test_duplicate_proposal_is_never_approved_and_rejects_self_reference(self):
        p = dh.register_duplicate(dict(leftRef="D1", rightRef="D2", relation="same_defect_candidate"))
        self.assertFalse(p["approved"])
        with self.assertRaises(ValueError):
            dh.register_duplicate(dict(leftRef="D1", rightRef="D1", relation="same_defect_candidate"))
        with self.assertRaises(ValueError):
            dh.register_duplicate(dict(leftRef="D1", rightRef="D2", relation="same"))

    def test_controls(self):
        r = dh.evaluate_controls([dict(id="N", role="normal", run=PASS), dict(id="A", role="abnormal", run=dict(FAIL, **CUR)),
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
        occurrence = dict(runRef="R", manifestRef="M", snapshotId="S", failureSignatureRef="F", instanceRef="top.f")
        self.assertEqual(dh.register_occurrence("D", occurrence)["reproduction"], "unverified")
        self.assertEqual(dh.judge_run(PASS, {})["result"], "unjudged")
