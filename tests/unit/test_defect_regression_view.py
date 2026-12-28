import unittest

from sael.review.defect_regression_view import build_regression_review


class DefectRegressionViewTest(unittest.TestCase):
    def test_version_case_signature_and_fix_are_linked(self):
        base = dict(snapshotId="S1", profileId="P", ipReleaseRef="fifo@1", instanceRef="top.f")
        current = dict(base, snapshotId="S2", ipReleaseRef="fifo@2")
        occurrence = dict(base, id="O", defectRef="D", origin="simulation", runRef="R1", manifestRef="M1",
                          checkpointRef="CP", failureSignatureRef="F")
        case, fix = dict(id="C", revision=1), dict(id="FIX", sourceRefs=["commit"])
        before = dict(base, runId="R1", status="fail", manifestRef="M1", logRef="L1",
                      caseRef="C", caseRevision=1, checkpointRef="CP", failureSignatureRef="F")
        after = dict(current, runId="R2", status="pass", manifestRef="M2", logRef="L2",
                     caseRef="C", caseRevision=1, checkpointRef="CP", fixRef="FIX")
        def review(o=occurrence, b=before, a=after):
            return build_regression_review(dict(id="D"), o, b, a, base, current, case, fix)
        self.assertEqual(review()["state"], "reproduced_and_fixed")
        self.assertEqual(review(a=dict(after, status="not_run"))["state"], "unjudged")
        self.assertEqual(review(b=dict(before, failureSignatureRef="other"))["state"], "unjudged")
        self.assertEqual(review(o=dict(occurrence, origin="synthetic"))["state"], "unjudged")
        self.assertEqual(review(o=dict(occurrence, runRef="R9"))["state"], "unjudged")
        self.assertFalse(review()["independentlyAccepted"])
