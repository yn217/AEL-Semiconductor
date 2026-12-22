"""Issue #40: evidence audit records and requirement/commit/implementation/acceptance correspondence."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import evidence_audit_record as ea

EV = dict(evidenceId="E1", kind="coverage", inputSnapshotId="S1", inputDigest="d1", tool="sim", toolVersion="1.0",
          origin="real_tool", applicability="applicable", result="pass", signoff="not_requested")
ROW = dict(specFile="docs/55-uvm-environment.md", requirementId="REQ-1", targetCommit="abc123", implementation="present",
           evidenceRefs=["E1"], acceptance="done", implementedBy="dev", acceptedBy="rev")


def codes(f):
    return [x["code"] for x in f]


class Evidence(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(ea.validate_evidence(EV), [])
        self.assertEqual(ea.validate_evidence(dict(EV, signoff="approved", signoffRef="SG1")), [])

    def test_missing_unknown_and_bad(self):
        e = dict(EV, extra=1, origin="DEMO", toolVersion=" ")
        del e["inputDigest"]
        c = codes(ea.validate_evidence(e))
        for code in ("MISSING_FIELD", "UNKNOWN_FIELD", "UNKNOWN_VALUE", "BAD_STRING"):
            self.assertIn(code, c)
        self.assertEqual(codes(ea.validate_evidence([])), ["NOT_OBJECT"])

    def test_exclusion_reason(self):
        na = dict(EV, applicability="not_applicable", result="NA")
        self.assertIn("EXCLUSION_REASON_REQUIRED", codes(ea.validate_evidence(na)))
        self.assertEqual(ea.validate_evidence(dict(na, exclusionReason="no clock domain")), [])
        self.assertIn("EXCLUSION_REASON_ON_APPLICABLE", codes(ea.validate_evidence(dict(EV, exclusionReason="x"))))
        self.assertIn("NA_NOT_EXCLUDED", codes(ea.validate_evidence(dict(EV, result="NA"))))
        self.assertIn("EXCLUSION_REASON_REQUIRED", codes(ea.validate_evidence(dict(EV, applicability="unknown"))))

    def test_signoff_separate_from_result_and_demo(self):
        self.assertIn("SIGNOFF_REF_REQUIRED", codes(ea.validate_evidence(dict(EV, signoff="approved"))))
        self.assertIn("DEMO_SIGNOFF", codes(ea.validate_evidence(dict(EV, origin="demo", signoff="approved", signoffRef="S"))))
        self.assertIn("SIGNOFF_WITHOUT_PASS", codes(ea.validate_evidence(dict(EV, result="fail", signoff="approved", signoffRef="S"))))
        self.assertEqual(ea.validate_evidence(dict(EV, result="fail", signoff="rejected", signoffRef="S")), [])


class Trace(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(ea.validate_trace_row(ROW), [])
        self.assertEqual(ea.check_trace_against_evidence([ROW], [EV]), [])

    def test_independence(self):
        self.assertIn("ACCEPTANCE_NOT_INDEPENDENT", codes(ea.validate_trace_row(dict(ROW, acceptedBy="dev"))))
        r = dict(ROW)
        del r["acceptedBy"]
        self.assertIn("ACCEPTOR_REQUIRED", codes(ea.validate_trace_row(r)))

    def test_implementation_states(self):
        self.assertIn("IMPLEMENTATION_WITHOUT_EVIDENCE", codes(ea.validate_trace_row(dict(ROW, evidenceRefs=[]))))
        self.assertIn("EVIDENCE_FOR_ABSENT_IMPLEMENTATION", codes(ea.validate_trace_row(dict(ROW, implementation="absent", acceptance="not_done"))))
        self.assertIn("ACCEPTANCE_WITHOUT_IMPLEMENTATION", codes(ea.validate_trace_row(dict(ROW, implementation="unknown", evidenceRefs=[]))))
        self.assertEqual(ea.validate_trace_row(dict(ROW, implementation="absent", evidenceRefs=[], acceptance="not_done")), [])

    def test_bad_fields(self):
        c = codes(ea.validate_trace_row(dict(ROW, acceptance="yes", evidenceRefs=["E1", "E1"], x=1, targetCommit="")))
        for code in ("UNKNOWN_VALUE", "BAD_LIST", "UNKNOWN_FIELD", "BAD_STRING"):
            self.assertIn(code, c)

    def test_cross_check(self):
        self.assertIn("UNDEFINED_EVIDENCE", codes(ea.check_trace_against_evidence([dict(ROW, evidenceRefs=["E9"])], [EV])))
        self.assertIn("ACCEPTANCE_ON_NON_REAL_EVIDENCE", codes(ea.check_trace_against_evidence([ROW], [dict(EV, origin="demo")])))
        ex = dict(EV, applicability="not_applicable", exclusionReason="r")
        self.assertIn("ACCEPTANCE_ON_EXCLUDED_EVIDENCE", codes(ea.check_trace_against_evidence([ROW], [ex])))


if __name__ == "__main__":
    unittest.main()
