"""Fault injection for the detailed obligation overlay; no product acceptance."""
import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"tools"))
import validate_readiness_detail as checker


class DetailOverlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=checker.read_json(ROOT/checker.OVERLAY)
    def fresh(self):
        return copy.deepcopy(self.data)
    def find(self,data,uid):
        return next(row for row in data["obligations"] if row["id"]==uid)
    def rejects(self,data,expected):
        report=checker.validate(ROOT,data)
        self.assertEqual("FAIL",report["structuralStatus"])
        self.assertEqual("NOT_READY",report["formalReadiness"])
        self.assertTrue(any(expected in e for e in report["errors"]),report["errors"])

    def test_structure_not_readiness(self):
        report=checker.validate(ROOT)
        self.assertEqual("PASS",report["structuralStatus"],report["errors"])
        self.assertEqual("NOT_READY",report["formalReadiness"])
        self.assertEqual(66,report["detailedAcceptanceLinked"])
        self.assertEqual(52,report["previouslyMissingNowProposed"])
        self.assertEqual([],report["stillMissingCandidateBacklinks"])

    def test_missing_obligation(self):
        d=self.fresh()
        d["obligations"].remove(self.find(d,"CAND-EXP-013"))
        self.rejects(d,"missing detailed acceptance backlinks")
    def test_duplicate_candidate(self):
        d=self.fresh()
        d["obligations"].append(copy.deepcopy(d["obligations"][0]))
        self.rejects(d,"duplicate candidate")
    def test_candidate_collision(self):
        d=self.fresh()
        d["obligations"][0]["id"]="PRD-001"
        self.rejects(d,"invalid candidate family/id")
    def test_cross_family(self):
        d=self.fresh()
        self.find(d,"CAND-DT-001")["acceptanceLinks"][0]["id"]="GREV-D01"
        self.rejects(d,"cross-family acceptance")
    def test_missing_link(self):
        d=self.fresh()
        self.find(d,"CAND-DT-001")["acceptanceLinks"]=[]
        self.rejects(d,"no acceptance linkage")
    def test_duplicate_link(self):
        d=self.fresh()
        row=self.find(d,"CAND-DT-001")
        row["acceptanceLinks"].append(copy.deepcopy(row["acceptanceLinks"][0]))
        self.rejects(d,"duplicate acceptance link")
    def test_later_promoted(self):
        d=self.fresh()
        self.find(d,"CAND-OPC-003")["scope"]="MVP"
        self.rejects(d,"candidate scope differs")
    def test_partial_promoted_in_link(self):
        d=self.fresh()
        row=self.find(d,"CAND-OPC-008")
        row["acceptanceLinks"][0]["scope"]="MVP"
        self.rejects(d,"changes baseline scope")
    def test_changed_stage(self):
        d=self.fresh()
        self.find(d,"CAND-OPC-004")["targetStages"]=["M3"]
        self.rejects(d,"targetStages differs")
    def test_no_fabricated_dev(self):
        d=self.fresh()
        self.find(d,"CAND-EXP-001")["devRefs"]=["DEV-019"]
        self.rejects(d,"devRefs differs")
    def test_no_rem_drift(self):
        d=self.fresh()
        self.find(d,"CAND-DT-001")["remRefs"]=[]
        self.rejects(d,"remRefs differs")
    def test_false_pass(self):
        d=self.fresh()
        self.find(d,"CAND-DT-001")["verdict"]="PASS"
        self.rejects(d,"evidence verdict must be not_run")
    def test_false_approval(self):
        d=self.fresh()
        self.find(d,"CAND-DT-001")["reviewState"]="approved"
        self.rejects(d,"candidate must be unreviewed")
    def test_stale_pin(self):
        d=self.fresh()
        d["sourceBlobs"]["docs/33-decision-table-workbench.md"]="0"*40
        self.rejects(d,"source blob drift")
    def test_stale_excerpt(self):
        d=self.fresh()
        self.find(d,"CAND-DT-001")["sources"][0]["excerptSha256"]="0"*64
        self.rejects(d,"source excerpt digest mismatch")
    def test_circular_acceptance_anchor(self):
        d=self.fresh()
        anchor=self.find(d,"CAND-DT-001")["sources"][0]
        anchor.update(startLine=72,endLine=72,
                      excerptSha256=checker.excerpt_hash(ROOT,anchor["path"],72,72))
        self.rejects(d,"acceptance-only/circular anchor")
    def test_primary_anchor_wrong_family(self):
        d=self.fresh()
        anchor=self.find(d,"CAND-DT-001")["sources"][0]
        anchor.update(path="docs/34-operation-combination-workbench.md",startLine=23,endLine=31)
        anchor["excerptSha256"]=checker.excerpt_hash(ROOT,anchor["path"],23,31)
        self.rejects(d,"primary anchor must come from")
    def test_primary_absent(self):
        d=self.fresh()
        self.find(d,"CAND-DT-001")["sources"]=[]
        self.rejects(d,"missing primary normative-body anchor")
    def test_no_negative_evidence_plan(self):
        d=self.fresh()
        self.find(d,"CAND-DT-001")["proposedEvidence"]["negative"]=""
        self.rejects(d,"missing positive or negative evidence plan")
    def test_strict_exit(self):
        result=subprocess.run([sys.executable,str(ROOT/"tools/validate_readiness_detail.py"),"--strict-readiness"],
                              capture_output=True,text=True,encoding="utf-8")
        self.assertEqual(2,result.returncode)
        self.assertEqual("NOT_READY",json.loads(result.stdout)["formalReadiness"])


if __name__=="__main__":
    unittest.main()
