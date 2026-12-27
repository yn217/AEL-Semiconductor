"""Docs/100 product integration acceptance (REL-D01..D07, SYS-100-01..04).

Expectations come from docs/100 section 6/8.6 and the fixed oracles in
tests/contracts/system-integration-oracles.json, not from gate output.
Tests that the current release_gate cannot satisfy are left failing.
"""
import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_release_gate import ReleaseGateTest as _Base
from release_gate import scope_digest, mapping_digest

CONTRACTS = Path(__file__).resolve().parents[1] / "contracts"
ORACLE_FILE = json.loads((CONTRACTS / "system-integration-oracles.json").read_text("utf8"))
ORACLES = {c["id"]: c for c in ORACLE_FILE["cases"]}


class Fixture(unittest.TestCase):
    setUp = _Base.setUp
    refresh_review_scope = _Base.refresh_review_scope
    write_performance = _Base.write_performance
    run_gate = _Base.run_gate

    def ev(self, ident):
        return next(e for e in self.evidence if e["id"] == ident)

    def rescope(self):
        self.ev("scope-approval")["scopeDigest"] = scope_digest(self.scope)
        self.refresh_review_scope()

    def assertReady(self):
        result = self.run_gate()
        self.assertEqual((result["decision"], result["blockers"]), ("ready_for_review", []))

    def assertBlocked(self, *wanted):
        result = self.run_gate()
        expected = "unknown" if set(wanted) <= {"STAGE_POLICY_NOT_IMPLEMENTED"} else "not_ready"
        self.assertEqual(result["decision"], expected)
        self.assertTrue(set(wanted) <= {b["code"] for b in result["blockers"]}, result["blockers"])

    def add_requirement(self, status):
        self.scope["requirementIds"].append("PRD-002")
        self.scope["acceptanceIds"].append("AT-002")
        self.scope["devTaskIds"].append("DEV-006")
        self.requirement_gates.append(dict(requirementId="PRD-002", acceptanceId="AT-002",
                                           devTaskId="DEV-006", status=status, evidenceRefs=["must-2"]))
        self.scope["requirementMappingDigest"] = mapping_digest(self.requirement_gates)
        self.evidence.append(dict(self.ev("must"), id="must-2", requirementId="PRD-002",
                                  acceptanceId="AT-002", devTaskId="DEV-006"))
        next(g for g in self.gates if g["id"] == "must")["evidenceRefs"].append("must-2")
        self.rescope()


class ReleaseDetail(Fixture):
    def test_rel_d01_must_unimplemented_is_not_ready(self):
        statuses = ORACLES["REL-D01"]["input"]["mustStatuses"]
        self.add_requirement(statuses[0])
        self.assertReady()
        self.requirement_gates[-1]["status"] = statuses[1]
        self.assertBlocked("REQUIREMENT_GATE_NOT_PASS")
        self.assertEqual(self.run_gate()["decision"], ORACLES["REL-D01"]["expected"]["decision"])

    def test_rel_d01_must_scope_without_requirement_rows(self):
        self.assertReady()
        self.requirement_gates.clear()
        self.assertBlocked("SCOPE_ITEM_UNCOVERED")

    def test_rel_d02_unexecuted_contract_is_not_pass(self):
        self.assertReady()
        for gate_status in ("not_run", "incomplete", "stale", "fail"):
            with self.subTest(gate_status=gate_status):
                self.gates[0]["status"] = gate_status
                self.assertBlocked("GATE_" + gate_status.upper())
                self.gates[0]["status"] = "pass"
        for provenance in ("design-contract", "spec-derived", "not_run"):
            with self.subTest(provenance=provenance):
                self.evidence[0]["provenance"] = provenance
                self.assertBlocked("EVIDENCE_NOT_PASS")
                self.evidence[0]["provenance"] = "execution"
        self.evidence[0]["result"] = "not_run"
        self.assertBlocked("EVIDENCE_NOT_PASS")

    def test_rel_d03_stale_and_demo_evidence_excluded(self):
        self.assertReady()
        for field, value, code in (("provenance", "DEMO", "EVIDENCE_NOT_PASS"),
                                   ("snapshotId", "old", "EVIDENCE_IDENTITY_MISMATCH"),
                                   ("baselineCommit", "old", "EVIDENCE_IDENTITY_MISMATCH"),
                                   ("fixtureDigest", "old", "EVIDENCE_IDENTITY_MISMATCH")):
            with self.subTest(field=field):
                original = self.evidence[0][field]
                self.evidence[0][field] = value
                self.assertBlocked(code)
                self.evidence[0][field] = original
        self.assertReady()

    def test_rel_d03_oracle_flags_stale_and_synthetic_on_execution_evidence(self):
        for flags in ORACLES["REL-D03"]["input"]["evidence"]:
            with self.subTest(flags=flags):
                original = dict(self.evidence[0])
                self.evidence[0].update(flags)
                self.assertBlocked("EVIDENCE_NOT_PASS")
                self.evidence[0].clear()
                self.evidence[0].update(original)
        self.assertReady()

    def test_rel_d04_later_scope_not_mixed_into_mvp(self):
        self.assertReady()
        self.scope["excludedIds"] = ["POST-MVP"]
        self.rescope()
        self.assertReady()
        self.scope["excludedIds"] = ["PRD-001"]
        self.rescope()
        self.assertBlocked("SCOPE_EXCLUSIONS_INVALID")
        self.scope["excludedIds"] = []
        self.scope["stage"] = "M3"
        self.rescope()
        self.assertBlocked("STAGE_POLICY_NOT_IMPLEMENTED")

    def test_rel_d04_unreviewed_extra_scope_item_rejected(self):
        self.scope["devTaskIds"].append("DEV-900")
        self.rescope()
        self.assertNotEqual(self.run_gate()["decision"], "ready_for_review")

    def test_rel_d05_unapproved_na_blocks(self):
        self.scope["requiredGateIds"].append("optional")
        self.rescope()
        self.gates.append(dict(id="optional", status="NA", reason="outside scope", approvalRef="waiver"))
        self.assertBlocked("NA_UNAPPROVED")
        waiver = dict(self.evidence[0], id="waiver", gateId="optional", provenance="human_approval",
                      result="approved", reviewerId="human-1", scopeDigest=scope_digest(self.scope))
        self.evidence.append(waiver)
        self.assertReady()
        for field, value in (("reviewerType", "ai"), ("reviewerId", " "), ("scopeDigest", "old"), ("gateId", "other")):
            with self.subTest(field=field):
                original = waiver.get(field)
                waiver[field] = value
                self.assertBlocked("NA_UNAPPROVED")
                waiver[field] = original
        self.gates[-1]["reason"] = ""
        self.assertBlocked("NA_UNAPPROVED")

    def test_rel_d05_required_gate_cannot_be_na(self):
        self.gates[0].update(status="NA", reason="waived", approvalRef="scope-approval")
        self.assertBlocked("NA_UNAPPROVED")

    def test_rel_d06_performance_safety_e2e_evidence_required(self):
        self.assertReady()
        for gate in ("performance", "security", "browser_e2e"):
            with self.subTest(gate=gate):
                state = next(g for g in self.gates if g["id"] == gate)
                refs = state["evidenceRefs"]
                state["evidenceRefs"] = []
                self.assertBlocked("EVIDENCE_MISSING")
                state["evidenceRefs"] = refs
                state["status"] = "not_run"
                self.assertBlocked("GATE_NOT_RUN")
                state["status"] = "pass"
        self.scope["requiredGateIds"].remove("security")
        self.assertBlocked("REQUIRED_GATE_OMITTED")
        self.scope["requiredGateIds"].append("security")
        for trial in self.performance["metrics"]["B01"]["trials"][:5]:
            trial["elapsedMs"] = 5000
        self.write_performance()
        self.assertBlocked("BROWSER_PERFORMANCE_UNVERIFIED")

    def test_rel_d07_non_human_release_approval_rejected(self):
        self.assertReady()
        self.assertIs(ORACLES["REL-D07"]["expected"]["approved"], False)
        for actor in ("ai", "model", "system"):
            with self.subTest(actor=actor):
                approval = self.ev("scope-approval")
                approval["reviewerType"] = actor
                self.assertBlocked("SCOPE_APPROVAL_MISSING_OR_STALE")
                approval["reviewerType"] = "human"
                review = self.ev("review-1")
                review["reviewerType"] = actor
                self.assertBlocked("HUMAN_REVIEW_MISSING")
                review["reviewerType"] = "human"
        self.assertReady()
        self.assertNotEqual(self.run_gate()["decision"], "approved")


class SystemAcceptance(Fixture):
    def test_sys_100_01_release_blockers_and_human_approval(self):
        self.assertReady()
        self.ev("scope-approval")["reviewerId"] = ""
        self.assertBlocked("SCOPE_APPROVAL_MISSING_OR_STALE")
        self.ev("scope-approval")["reviewerId"] = "scope-reviewer"
        self.evidence.remove(self.ev("must"))
        self.assertBlocked("EVIDENCE_MISSING")

    def test_sys_100_01_reproduction_steps_required(self):
        self.assertReady()
        del self.ev("must")["command"]
        self.assertBlocked("REPRODUCTION_MISSING")

    def test_sys_100_02_mixed_snapshot_profile_rejected(self):
        self.assertReady()
        for field in ("snapshotId", "profileId"):
            with self.subTest(field=field):
                original = self.ev("security")[field]
                self.ev("security")[field] = "other"
                self.assertBlocked("EVIDENCE_IDENTITY_MISMATCH")
                self.ev("security")[field] = original
        self.assertReady()

    def test_sys_100_03_failures_are_explicit_and_canon_untouched(self):
        canon = self.root / "canon.md"
        canon.write_text("spec original", encoding="utf8")
        before = hashlib.sha256(canon.read_bytes()).hexdigest()
        snapshot = copy.deepcopy((self.scope, self.gates, self.evidence, self.requirement_gates))
        for status in ("fail", "incomplete", "stale"):
            with self.subTest(status=status):
                self.gates[0]["status"] = status
                self.assertBlocked("GATE_" + status.upper())
                self.gates[0]["status"] = "pass"
        self.gates[0]["status"] = "bogus"
        self.assertBlocked("INVALID_STATUS")
        self.gates[0]["status"] = "pass"
        self.scope["stage"] = "M1"
        self.rescope()
        self.assertBlocked("STAGE_POLICY_NOT_IMPLEMENTED")
        self.assertEqual(hashlib.sha256(canon.read_bytes()).hexdigest(), before)
        self.scope["stage"] = "M2"
        self.rescope()
        self.assertEqual(snapshot, (self.scope, self.gates, self.evidence, self.requirement_gates))

    def test_sys_100_04_independent_oracle_and_unrun_not_pass(self):
        self.assertReady()
        self.ev("must")["actual"] = None
        self.assertBlocked("REPRODUCTION_MISSING")
        self.ev("must")["actual"] = "actual result"
        self.ev("must")["result"] = "not_run"
        self.assertBlocked("EVIDENCE_NOT_PASS")
        self.ev("must")["result"] = "pass"
        (self.root / "result.txt").write_text("tampered", encoding="utf8")
        self.assertBlocked("ARTIFACT_DIGEST_MISMATCH")

    def test_sys_100_04_fixed_oracles_are_marked_not_executed(self):
        self.assertEqual(ORACLE_FILE["status"], "spec-derived-not-executed")
        self.assertTrue({"REL-D01", "REL-D03", "REL-D07"} <= set(ORACLES))


if __name__ == "__main__":
    unittest.main()
