import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from release_gate import REQUIRED_GATES, M2_ACCEPTANCE, M2_REQUIREMENTS, M2_DEV_TASKS, evaluate, scope_digest, m2_policy_digest, mapping_digest


class ReleaseGateTest(unittest.TestCase):
    def test_report_rejects_declared_pass_without_matching_evidence(self):
        from release_gate import collect_report, reproducible_execution
        record = next(e for e in self.evidence if e["id"] == "security")
        record.update(expected=1, actual=True)
        self.assertFalse(reproducible_execution(record))
        self.gates = [g for g in self.gates if g["id"] != "browser_e2e"]
        result = self.run_gate()
        report = collect_report(self.scope, self.gates, self.evidence, self.requirement_gates, result["blockers"])
        gates = {g["id"]: g for g in report["unaccepted"]["gates"]}
        self.assertIn("REPRODUCTION_MISSING", gates["security"]["reasons"])
        self.assertIn("GATE_MISSING", gates["browser_e2e"]["reasons"])

    def test_result_is_bound_to_evaluated_scope(self):
        result = self.run_gate()
        self.assertEqual(result["scopeDigest"], scope_digest(self.scope))

    def setUp(self):
        # Small reviewed policy for generic gate behavior. Policy tests below
        # restore the production constants before checking the real scope.
        self.policy = patch.multiple('release_gate', M2_REQUIREMENTS=frozenset({'PRD-001'}),
                                     M2_ACCEPTANCE=frozenset({'AT-001'}), M2_DEV_TASKS=frozenset({'DEV-005'}))
        self.policy.start()
        self.addCleanup(self.policy.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "result.txt").write_text("recorded result", encoding="utf8")
        identity = dict(baselineCommit="commit", snapshotId="snap", profileId="fifo",
                        fixtureDigest="fixture")
        self.scope = dict(identity, implementationAuthorIds=["implementer"], requiredGateIds=sorted(REQUIRED_GATES),
                          requirementIds=["PRD-001"], acceptanceIds=["AT-001"], devTaskIds=["DEV-005"],
                          stage="M2", policyDigest=m2_policy_digest(), approvalRef="scope-approval")
        self.requirement_gates = [dict(requirementId="PRD-001", acceptanceId="AT-001",
                                       devTaskId="DEV-005", status="pass", evidenceRefs=["must"])]
        self.scope['requirementMappingDigest'] = mapping_digest(self.requirement_gates)
        self.gates, self.evidence, self.findings = [], [], []
        for gate in sorted(REQUIRED_GATES):
            self.gates.append(dict(id=gate, status="pass", evidenceRefs=[gate]))
            self.evidence.append(dict(identity, id=gate, gateId=gate, provenance="execution",
                result="pass", testId="test-" + gate, expected="expected result", actual="expected result",
                command="recorded command", environment="recorded environment",
                artifact="result.txt", sha256=hashlib.sha256(b"recorded result").hexdigest(),
                reviewerType="human", reviewRef="review-1"))
        next(e for e in self.evidence if e["id"] == "must").update(
            requirementId="PRD-001", acceptanceId="AT-001", devTaskId="DEV-005")
        self.performance = dict(identity, browser="fixture browser", viewport=[1920, 1080], frameIntervals=[16.7]*8,
            smoke=False, snapshotMatches=True, expectedSnapshotId=identity["snapshotId"],
            hostViewport=[1920, 1080], frameFullyVisible=True, devicePixelRatio=1,
            fixture=dict(requirements=10000, traces=50000, rtlLines=1000000),
            metrics={key: dict(marker=marker, cache=cache,
                trials=[dict(state="success", elapsedMs=limit - 1, correctness=True) for _ in range(30)])
                for key, (limit, marker, cache) in {
                    "B01": (1500, "navigation_to_interactive", "published_index"),
                    "B02": (150, "selection_to_both_panes_paint", "warm"),
                    "B03": (500, "open_to_target_line_paint", "uncached_source")}.items()})
        for index, trial in enumerate(self.performance["metrics"]["B03"]["trials"]):
            trial.update(artifactId=f"ART-SCALE-OPEN-{index + 1:02d}",
                         applicationWarm=True, targetPreviouslyOpened=False)
        self.write_performance()
        self.evidence.append(dict(self.evidence[0], id="scope-approval", provenance="human_approval",
                                  result="approved", reviewerId="scope-reviewer", scopeDigest=scope_digest(self.scope)))
        review = next(e for e in self.evidence if e["id"] == "independent_review")
        self.evidence.append(dict(review, id="review-1", provenance="human_approval", result="approved",
                                  reviewerId="reviewer", scopeDigest=scope_digest(self.scope),
                                  reviewedEvidenceId=review["id"], reviewedEvidenceSha256=review["sha256"]))

    def refresh_review_scope(self):
        next(e for e in self.evidence if e["id"] == "review-1")["scopeDigest"] = scope_digest(self.scope)

    def write_performance(self):
        data = json.dumps(self.performance).encode("utf8")
        (self.root / "performance.json").write_bytes(data)
        next(e for e in self.evidence if e["id"] == "performance").update(
            artifact="performance.json", sha256=hashlib.sha256(data).hexdigest())

    def run_gate(self):
        return evaluate(self.scope, self.gates, self.evidence, self.root, self.requirement_gates, self.findings)

    def test_ready_requires_all_current_evidence_and_never_approves(self):
        result = self.run_gate()
        self.assertEqual((result["decision"], result["blockers"]), ("ready_for_review", []))
        self.assertRegex(result["evidenceDigest"], r"^[a-f0-9]{64}$")
        for field, value, code in (("snapshotId", "old", "EVIDENCE_IDENTITY_MISMATCH"),
                                   ("profileId", "other", "EVIDENCE_IDENTITY_MISMATCH"),
                                   ("provenance", "DEMO", "EVIDENCE_NOT_PASS"),
                                   ("result", "not_run", "EVIDENCE_NOT_PASS")):
            with self.subTest(field=field):
                original = self.evidence[0][field]
                self.evidence[0][field] = value
                self.assertIn(code, {b["code"] for b in self.run_gate()["blockers"]})
                self.evidence[0][field] = original

    def test_missing_gates_human_review_and_changed_artifact_block(self):
        self.scope["requiredGateIds"].remove("performance")
        review = next(e for e in self.evidence if e["gateId"] == "independent_review")
        review["reviewerType"] = "model"
        (self.root / "result.txt").write_text("changed", encoding="utf8")
        codes = {b["code"] for b in self.run_gate()["blockers"]}
        self.assertTrue({"REQUIRED_GATE_OMITTED", "HUMAN_REVIEW_MISSING",
                         "ARTIFACT_DIGEST_MISMATCH"} <= codes)

    def test_passing_evidence_change_invalidates_human_decision(self):
        from product_integration import gate_digest, record_human_decision, recompute
        original = self.run_gate()
        stamp = "2026-12-22T00:00:00Z"
        review = dict(provenance="human_approval", reviewerType="human", reviewerId="reviewer",
                      result="approved", scopeDigest=scope_digest(self.scope), gateDigest=gate_digest(original))
        history = record_human_decision([], self.scope, original, "approved", review, stamp)
        self.evidence[0]["command"] = "different command"
        changed = self.run_gate()
        self.assertEqual(changed["decision"], "ready_for_review")
        self.assertNotEqual(gate_digest(original), gate_digest(changed))
        self.assertEqual(recompute(history, self.scope, changed, stamp)[-1]["decision"], "ready_for_review")

    def test_na_requires_current_human_approval_and_file(self):
        self.scope["requiredGateIds"].append("optional")
        next(e for e in self.evidence if e["id"] == "scope-approval")["scopeDigest"] = scope_digest(self.scope)
        self.refresh_review_scope()
        self.gates.append(dict(id="optional", status="NA", reason="outside scope", approvalRef="waiver"))
        self.assertIn("NA_UNAPPROVED", {b["code"] for b in self.run_gate()["blockers"]})
        approval = copy.deepcopy(self.evidence[0])
        approval.update(id="waiver", gateId="optional", provenance="human_approval", result="approved",
                        reviewerId="waiver-reviewer", scopeDigest=scope_digest(self.scope))
        self.evidence.append(approval)
        self.assertEqual(self.run_gate()["decision"], "ready_for_review")
        self.scope["excludedIds"] = ["POST-MVP"]
        next(e for e in self.evidence if e["id"] == "scope-approval")["scopeDigest"] = scope_digest(self.scope)
        self.assertIn("NA_UNAPPROVED", {b["code"] for b in self.run_gate()["blockers"]})
        approval["scopeDigest"] = scope_digest(self.scope)
        self.refresh_review_scope()
        self.assertEqual(self.run_gate()["decision"], "ready_for_review")
        approval["artifact"] = "../outside.txt"
        self.assertEqual(self.run_gate()["decision"], "not_ready")

    def test_unrun_and_missing_evidence_block(self):
        self.gates[0]["status"] = "not_run"
        self.gates[1]["evidenceRefs"] = []
        codes = {b["code"] for b in self.run_gate()["blockers"]}
        self.assertTrue({"GATE_NOT_RUN", "EVIDENCE_MISSING"} <= codes)

    def test_execution_requires_reproduction_and_oracle_details(self):
        for gate in ("performance", "must"):
            record = next(e for e in self.evidence if e["id"] == gate)
            for field in ("testId", "command", "environment", "expected", "actual"):
                with self.subTest(gate=gate, field=field):
                    original = record.pop(field)
                    codes = {b["code"] for b in self.run_gate()["blockers"]}
                    self.assertIn("REPRODUCTION_MISSING", codes)
                    if gate == "must":
                        self.assertIn("REQUIREMENT_EVIDENCE_MISMATCH", codes)
                    record[field] = original
        record = next(e for e in self.evidence if e["id"] == "performance")
        record["actual"] = 0
        record["expected"] = []
        self.assertEqual(self.run_gate()["decision"], "not_ready")
        record["expected"] = 0
        self.assertEqual(self.run_gate()["decision"], "ready_for_review")
        record["command"] = "  "
        self.assertIn("REPRODUCTION_MISSING", {b["code"] for b in self.run_gate()["blockers"]})

    def test_browser_performance_rejects_missing_stale_and_failed_trials(self):
        original = copy.deepcopy(self.performance)
        mutations = (
            lambda p: p.update(smoke=True),
            lambda p: p.update(error="interrupted"),
            lambda p: p.update(snapshotMatches=False),
            lambda p: p.pop("snapshotMatches"),
            lambda p: p.pop("smoke"),
            lambda p: p.update(expectedSnapshotId="old"),
            lambda p: p.update(frameIntervals=[1000]*8),
            lambda p: p.update(snapshotId="old"),
            lambda p: p.update(viewport=[1280, 720]),
            lambda p: p.update(hostViewport=[1280, 720]),
            lambda p: p.update(frameFullyVisible=False),
            lambda p: p.update(devicePixelRatio=2),
            lambda p: p["fixture"].update(rtlLines=999),
            lambda p: p["metrics"].pop("B03"),
            lambda p: p["metrics"]["B02"].update(marker="api_response"),
            lambda p: p["metrics"]["B01"]["trials"].pop(),
            lambda p: p["metrics"]["B02"]["trials"][0].update(state="timeout"),
            lambda p: p["metrics"]["B03"]["trials"][0].update(correctness=False),
            lambda p: p["metrics"]["B03"]["trials"][0].update(targetPreviouslyOpened=True),
            lambda p: p["metrics"]["B03"]["trials"][0].update(applicationWarm=False),
            lambda p: p["metrics"]["B03"]["trials"][0].update(artifactId="ART-SCALE-OPEN-02"),
            lambda p: [t.update(elapsedMs=151) for t in p["metrics"]["B02"]["trials"]],
        )
        for mutate in mutations:
            self.performance = copy.deepcopy(original)
            mutate(self.performance)
            self.write_performance()
            self.assertIn("BROWSER_PERFORMANCE_UNVERIFIED", {b["code"] for b in self.run_gate()["blockers"]})

    def test_aggregate_pass_cannot_hide_uncovered_or_mismatched_requirements(self):
        self.scope["requirementIds"].append("PRD-002")
        self.assertIn("SCOPE_ITEM_UNCOVERED", {b["code"] for b in self.run_gate()["blockers"]})
        self.requirement_gates.append(dict(self.requirement_gates[0], requirementId="PRD-002"))
        self.assertIn("REQUIREMENT_EVIDENCE_MISMATCH", {b["code"] for b in self.run_gate()["blockers"]})
        self.requirement_gates[0]["status"] = "not_run"
        self.assertIn("REQUIREMENT_GATE_NOT_PASS", {b["code"] for b in self.run_gate()["blockers"]})

    def test_anonymous_human_approvals_cannot_authorize_release_or_waiver(self):
        approval = next(e for e in self.evidence if e["id"] == "scope-approval")
        approval["reviewerId"] = "  "
        self.assertIn("SCOPE_APPROVAL_MISSING_OR_STALE", {b["code"] for b in self.run_gate()["blockers"]})
        approval["reviewerId"] = "scope-reviewer"
        self.scope["requiredGateIds"].append("optional")
        approval["scopeDigest"] = scope_digest(self.scope)
        self.evidence.append(dict(approval, id="waiver", gateId="optional", reviewerId=None))
        self.gates.append(dict(id="optional", status="NA", reason="outside scope", approvalRef="waiver"))
        self.assertIn("NA_UNAPPROVED", {b["code"] for b in self.run_gate()["blockers"]})

    def test_scope_change_invalidates_human_approval(self):
        self.scope["requirementIds"].clear()
        self.assertIn("SCOPE_APPROVAL_MISSING_OR_STALE", {b["code"] for b in self.run_gate()["blockers"]})

    def test_independent_review_must_resolve_and_bind_to_evidence(self):
        review = next(e for e in self.evidence if e["id"] == "review-1")
        for field, value in (("reviewedEvidenceId", "other"), ("reviewedEvidenceSha256", "b" * 64),
                             ("scopeDigest", "b" * 64), ("reviewerId", "")):
            with self.subTest(field=field):
                original = review[field]
                review[field] = value
                self.assertIn("HUMAN_REVIEW_MISSING", {b["code"] for b in self.run_gate()["blockers"]})
                review[field] = original
        self.evidence.remove(review)
        self.assertIn("HUMAN_REVIEW_MISSING", {b["code"] for b in self.run_gate()["blockers"]})

    def test_implementation_author_cannot_approve_independent_review(self):
        review = next(e for e in self.evidence if e["id"] == "review-1")
        review["reviewerId"] = "implementer"
        self.assertIn("HUMAN_REVIEW_MISSING", {b["code"] for b in self.run_gate()["blockers"]})
        review["reviewerId"] = "reviewer"
        self.scope.pop("implementationAuthorIds")
        self.assertIn("HUMAN_REVIEW_MISSING", {b["code"] for b in self.run_gate()["blockers"]})

    def test_m2_cannot_omit_mandatory_scope_even_with_approval(self):
        self.policy.stop()
        self.scope.update(stage="M2", policyDigest=m2_policy_digest())
        next(e for e in self.evidence if e["id"] == "scope-approval")["scopeDigest"] = scope_digest(self.scope)
        blockers = self.run_gate()["blockers"]
        self.assertTrue(any(b == {"code": "M2_SCOPE_ITEM_OMITTED", "target": "PRD-002"} for b in blockers))
        self.scope.update(requirementIds=sorted(M2_REQUIREMENTS), devTaskIds=sorted(M2_DEV_TASKS),
                          acceptanceIds=sorted(M2_ACCEPTANCE))
        next(e for e in self.evidence if e["id"] == "scope-approval")["scopeDigest"] = scope_digest(self.scope)
        self.assertNotIn("M2_SCOPE_ITEM_OMITTED", {b["code"] for b in self.run_gate()["blockers"]})
        self.scope["policyDigest"] = "b" * 64
        self.assertIn("M2_POLICY_MISMATCH", {b["code"] for b in self.run_gate()["blockers"]})

    def test_m2_policy_covers_combination_contract(self):
        path = Path(__file__).resolve().parents[1] / "contracts/m2-combination-acceptance-map.json"
        entries = json.loads(path.read_text(encoding="utf8"))["entries"]
        self.assertTrue({row["id"] for row in entries if row["stage"] == "M2"} <= M2_ACCEPTANCE)

    def test_m2_policy_requires_every_browser_acceptance(self):
        import re
        doc = (Path(__file__).resolve().parents[2] / 'docs/27-browser-workbench-runtime.md').read_text(encoding='utf8')
        browser_ids = set(re.findall(r'^\s*(WEB-AT-\d{2}):', doc, re.MULTILINE))
        self.assertEqual(len(browser_ids), 10)
        self.assertTrue(browser_ids <= M2_ACCEPTANCE)
        self.policy.stop()
        self.scope.update(requirementIds=sorted(M2_REQUIREMENTS), devTaskIds=sorted(M2_DEV_TASKS),
                          acceptanceIds=sorted(M2_ACCEPTANCE - {'WEB-AT-05'}), policyDigest=m2_policy_digest())
        self.assertIn({'code': 'M2_SCOPE_ITEM_OMITTED', 'target': 'WEB-AT-05'}, self.run_gate()['blockers'])

    def test_later_stages_cannot_drop_mvp_obligations(self):
        self.policy.stop()
        for stage in ("M3", "M4", "M5"):
            with self.subTest(stage=stage):
                self.scope["stage"] = stage
                next(e for e in self.evidence if e["id"] == "scope-approval")["scopeDigest"] = scope_digest(self.scope)
                self.refresh_review_scope()
                self.assertIn({"code": "M2_SCOPE_ITEM_OMITTED", "target": "PRD-002"},
                              self.run_gate()["blockers"])

    def test_later_stage_cannot_use_m2_policy_as_release_proof(self):
        self.policy.stop()
        self.scope.update(requirementIds=sorted(M2_REQUIREMENTS), devTaskIds=sorted(M2_DEV_TASKS),
                          acceptanceIds=sorted(M2_ACCEPTANCE), policyDigest=m2_policy_digest())
        for stage in ("M3", "M4", "M5"):
            with self.subTest(stage=stage):
                self.scope["stage"] = stage
                self.assertIn({"code": "STAGE_POLICY_NOT_IMPLEMENTED", "target": stage},
                              self.run_gate()["blockers"])

    def test_unimplemented_early_stage_cannot_claim_readiness(self):
        for stage in ('M0', 'M1'):
            with self.subTest(stage=stage):
                self.scope['stage'] = stage
                next(e for e in self.evidence if e['id'] == 'scope-approval')['scopeDigest'] = scope_digest(self.scope)
                self.refresh_review_scope()
                self.assertIn({'code': 'STAGE_POLICY_NOT_IMPLEMENTED', 'target': stage}, self.run_gate()['blockers'])

    def test_mapping_is_bound_to_scope_approval(self):
        self.scope.update(stage="M2", policyDigest=m2_policy_digest(),
                          requirementMappingDigest=mapping_digest(self.requirement_gates))
        next(e for e in self.evidence if e["id"] == "scope-approval")["scopeDigest"] = scope_digest(self.scope)
        self.refresh_review_scope()
        self.assertNotIn("REQUIREMENT_MAPPING_UNAPPROVED", {b["code"] for b in self.run_gate()["blockers"]})
        self.requirement_gates[0]["devTaskId"] = "DEV-006"
        self.assertIn("REQUIREMENT_MAPPING_UNAPPROVED", {b["code"] for b in self.run_gate()["blockers"]})
        self.scope["requirementMappingDigest"] = mapping_digest(self.requirement_gates)
        self.assertIn("SCOPE_APPROVAL_MISSING_OR_STALE", {b["code"] for b in self.run_gate()["blockers"]})

    def test_report_lists_unaccepted_items_and_reproduction_records(self):
        from release_gate import collect_report
        ready = self.run_gate()
        report = collect_report(self.scope, self.gates, self.evidence, self.requirement_gates, ready["blockers"])
        self.assertEqual(report["unaccepted"], {"gates": [], "requirements": [], "acceptance": [], "devTasks": []})
        self.assertEqual(len(report["reproduction"]), len(REQUIRED_GATES))
        self.assertTrue(all(r["reproducible"] for r in report["reproduction"]))
        next(g for g in self.gates if g["id"] == "browser_e2e")["status"] = "not_run"
        self.requirement_gates[0]["status"] = "fail"
        del self.evidence[0]["command"]
        result = self.run_gate()
        report = collect_report(self.scope, self.gates, self.evidence, self.requirement_gates, result["blockers"])
        self.assertEqual(result["decision"], "not_ready")
        self.assertIn({"id": "browser_e2e", "status": "not_run"}, report["unaccepted"]["gates"])
        self.assertEqual(report["unaccepted"]["requirements"], ["PRD-001"])
        self.assertIn(self.requirement_gates[0]["acceptanceId"], report["unaccepted"]["acceptance"])
        self.assertIn(self.requirement_gates[0]["devTaskId"], report["unaccepted"]["devTasks"])
        self.assertFalse(next(r for r in report["reproduction"] if r["id"] == self.evidence[0]["id"])["reproducible"])

    def test_distribution_check_detects_wheel_and_lock_mismatch(self):
        from release_gate import verify_distribution
        import release_bundle
        dist = self.root / "dist"
        (dist / "wheels").mkdir(parents=True)
        wheel = dist / "wheels" / "a-1-py3-none-any.whl"
        from zipfile import ZipFile
        with ZipFile(wheel, 'w') as archive:
            archive.writestr('a-1.dist-info/METADATA', 'Name: a\nVersion: 1\n')
        sha = release_bundle.digest(wheel)
        (dist / "requirements.lock").write_text(f"a==1 --hash=sha256:{sha}\n", encoding="utf8")
        (dist / "sbom.json").write_text(json.dumps({"packages": [{"sha256": sha, "name": "a", "version": "1", "file": wheel.name}]}), encoding="utf8")

        def seal():
            files = {p.relative_to(dist).as_posix(): release_bundle.digest(p)
                     for p in dist.rglob("*") if p.is_file() and p.name != "manifest.json"}
            (dist / "manifest.json").write_text(json.dumps(files), encoding="utf8")
        seal()
        verify_distribution(dist)
        (dist / 'requirements.lock').write_text(f'a==2 --hash=sha256:{sha}\n', encoding='utf8')
        seal()
        with self.assertRaisesRegex(ValueError, 'metadata'):
            verify_distribution(dist)
        (dist / "requirements.lock").write_text("a==1 --hash=sha256:" + "0" * 64 + "\n", encoding="utf8")
        seal()
        with self.assertRaises(ValueError):
            verify_distribution(dist)
        wheel.write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            verify_distribution(dist)


class FindingsTest(ReleaseGateTest):
    def codes(self):
        return {b["code"] for b in self.run_gate()["blockers"]}

    def test_open_findings_block_even_with_risk_approval(self):
        for kind in ("must_unmet", "p0_defect", "version_mix", "false_pass",
                     "unauthorized_transmission", "destructive_write", "known_fail"):
            with self.subTest(kind=kind):
                self.findings = [dict(id="F1", kind=kind, status="open", riskApprovalRef="scope-approval")]
                self.assertIn("FINDING_BLOCKING", self.codes())

    def test_unknown_findings_and_invalid_records_block(self):
        self.findings = None
        self.assertIn("FINDINGS_UNKNOWN", self.codes())
        for bad in (dict(id="F1", kind="other", status="open"), dict(id="F1", kind="p0_defect", status="waived"),
                    dict(kind="p0_defect", status="open")):
            self.findings = [bad]
            self.assertIn("FINDING_INVALID", self.codes())

    def test_missing_findings_alone_is_unknown_not_a_verdict(self):
        self.findings = None
        result = self.run_gate()
        self.assertEqual(result["decision"], "unknown")
        self.assertEqual([b["code"] for b in result["blockers"]], ["FINDINGS_UNKNOWN"])

    def test_unknown_does_not_mask_a_definite_failure(self):
        self.findings = None
        self.gates[0]["status"] = "fail"
        self.assertEqual(self.run_gate()["decision"], "not_ready")

    def test_unimplemented_stage_alone_is_unknown(self):
        self.scope["stage"] = "M1"
        next(e for e in self.evidence if e["id"] == "scope-approval")["scopeDigest"] = scope_digest(self.scope)
        self.refresh_review_scope()
        result = self.run_gate()
        self.assertEqual(result["decision"], "unknown")
        self.assertEqual({b["code"] for b in result["blockers"]}, {"STAGE_POLICY_NOT_IMPLEMENTED"})

    def test_resolved_needs_current_passing_execution(self):
        self.findings = [dict(id="F1", kind="p0_defect", status="resolved", resolutionRef="must")]
        self.assertIn("FINDING_RESOLUTION_UNVERIFIED", self.codes())
        next(e for e in self.evidence if e["id"] == "must")["resolvedFindingIds"] = ["F1"]
        self.assertEqual(self.run_gate()["blockers"], [])
        next(e for e in self.evidence if e["id"] == "must")["synthetic"] = True
        self.assertIn("FINDING_RESOLUTION_UNVERIFIED", self.codes())
        next(e for e in self.evidence if e["id"] == "must").pop("synthetic")
        self.findings[0]["resolutionRef"] = "missing"
        self.assertIn("FINDING_RESOLUTION_UNVERIFIED", self.codes())
        self.findings[0]["resolutionRef"] = "must"
        next(e for e in self.evidence if e["id"] == "must")["snapshotId"] = "old"
        self.assertIn("FINDING_RESOLUTION_UNVERIFIED", self.codes())
