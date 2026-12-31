"""DEV-016 / VP-AT-03,05,06. No EDA execution. All writes in a temporary copy."""
import json
import hashlib
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import evidence
import coverage_report
from checkpoint_evidence import CheckpointEvidence
import model_loader
import sael


class EvidenceTests(unittest.TestCase):
    def test_cli_evidence_import_respects_publication_lock(self):
        from sael.project.project_write_lock import publication_lock, WriteBusy
        with publication_lock(self.m.root):
            with self.assertRaises(WriteBusy):
                evidence.import_manifest_serialized(self.m, self.path, False)

    def test_project_blockers_are_scanned_once_per_evaluation(self):
        self.m.by_kind['EvidenceRun'] = [self.run, dict(self.run, id='RUN-OTHER', runId='OTHER')]
        with patch.object(evidence, 'project_inputs_blocked', wraps=evidence.project_inputs_blocked) as scan, \
             patch.object(evidence, 'validate_run', return_value=('blocked', [])) as validate:
            evidence.evaluate(self.m)
        self.assertEqual(scan.call_count, 1)
        self.assertEqual(validate.call_count, 2)
        self.assertTrue(all('project_blocked' in call.kwargs for call in validate.call_args_list))

    def test_changed_evidence_source_blocks_run(self):
        run = dict(self.run, results=[dict(self.result,
            span=dict(startLine=1, startColumn=1, endLine=1, endColumn=2))])
        with patch.object(evidence, 'ValidationReader', side_effect=evidence.Changed):
            state, errors = evidence.validate_run(self.m, run, evidence.input_digests(self.m))
        self.assertEqual(state, 'blocked')
        self.assertTrue(any('source unavailable or changed' in message for _, message in errors))

    def test_blank_tool_identity_blocks_current_evidence(self):
        run = dict(self.run, provenance='imported', tool=dict(name='simulator', version='  '))
        state, errors = evidence.validate_run(self.m, run, evidence.input_digests(self.m))
        self.assertEqual(state, 'blocked')
        self.assertIn(('EV-003', 'Missing tool name or version'), errors)

    def test_recorded_pass_does_not_certify_checkpoint_evidence(self):
        self.run['provenance'] = 'tool'
        self.result['status'] = 'pass'
        self.m.by_kind['EvidenceRun'] = [self.run]
        with patch.object(evidence, 'validate_run', return_value=('current', [])):
            evidence.evaluate(self.m)
        audit = self.m.execution_audit['REQ-FIFO-003-A']
        self.assertGreater(audit['counts'].get('SUSPECT', 0), 0)
        self.assertNotIn('VERIFIED', audit['counts'])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(ROOT / "examples/sync_fifo", Path(temp.name) / "project")
        self.path = Path(temp.name) / "manifest.json"
        content = b"CP-01: test fixture only\n"
        (self.root / "verif/result.log").write_bytes(content)
        log = dict(schemaVersion=1, kind="Artifact", id="ART-LOG", title="Fixture log", revision=1,
                   lifecycle="draft", owner="fixture", artifactKind="log", path="verif/result.log",
                   contentHash=hashlib.sha256(content).hexdigest(), profiles=["default"])
        (self.root / ".sael/artifacts/ART-LOG.json").write_text(json.dumps(log), "utf8")
        self.m = model_loader.load(self.root)
        self.result = dict(patternId="VP-FIFO-003-01", checkpointId="CP-01",
                           artifactId="ART-LOG", reason="Temporary fixture", status="fail")
        self.run = dict(kind="EvidenceRun", schemaVersion=1, id="EV-01", revision=1,
                        runId="run-001", title="Test", owner="fixture", lifecycle="draft",
                        profileId="default", tool=dict(name="fixture", version="1.0"),
                        seed=1, startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:01:00Z",
                        provenance="synthetic", artifacts=["ART-LOG"], results=[self.result],
                        inputs=dict(evidence.input_digests(self.m), commandDigest="0"*64))

    def test_publish(self):
        self.path.write_text(json.dumps(self.run), "utf8")
        args = sael.parse(["--project", str(self.root), "evidence", "import", str(self.path), "--dry-run"])
        reply, code = sael.execute(args)
        self.assertEqual(code, 0)
        self.assertFalse(reply["written"])
        self.assertFalse((self.root / ".sael/evidence").exists())
        result = evidence.import_manifest(self.m, self.path, False)
        self.assertTrue(result["written"])
        current = model_loader.load(self.root)
        self.assertEqual(current.runs["EV-01"], "demo")
        self.assertEqual(current.execution["REQ-FIFO-003-A"], "not_run")
        self.assertTrue(evidence.import_manifest(current, self.path, False)["existing"])
        self.path.write_text(json.dumps(dict(self.run, seed=2)), "utf8")
        with self.assertRaisesRegex(ValueError, "EV-003"):
            evidence.import_manifest(current, self.path, False)

    def test_command_artifact_digest_is_optional_and_checked(self):
        commands = [['simulator', '--version'], ['make', 'test']]
        raw = json.dumps(commands, separators=(',', ':')).encode()
        (self.root / 'verif/commands.json').write_bytes(raw)
        artifact = dict(schemaVersion=1, kind='Artifact', id='ART-COMMANDS', title='Commands',
                        revision=1, lifecycle='draft', owner='fixture', artifactKind='log',
                        path='verif/commands.json', contentHash=hashlib.sha256(raw).hexdigest(), profiles=['default'])
        (self.root / '.sael/artifacts/ART-COMMANDS.json').write_text(json.dumps(artifact), 'utf8')
        model = model_loader.load(self.root)
        self.run['artifacts'].append('ART-COMMANDS')
        self.run['inputs']['commandDigest'] = hashlib.sha256(raw).hexdigest()
        self.path.write_text(json.dumps(self.run), 'utf8')
        args = sael.parse(['--project', str(self.root), 'evidence', 'import', str(self.path),
                           '--dry-run', '--command-artifact', 'ART-COMMANDS'])
        result, code = sael.execute(args)
        self.assertEqual(code, 0)
        self.assertTrue(result['commandDigestVerified'])
        self.assertFalse(evidence.import_manifest(model, self.path, True)['commandDigestVerified'])
        self.assertTrue(evidence.import_manifest(model, self.path, False, command_artifact='ART-COMMANDS')['written'])
        reloaded = model_loader.load(self.root)
        self.assertEqual(reloaded.records['EV-01']['commandArtifactId'], 'ART-COMMANDS')
        self.assertEqual(reloaded.command_checks['EV-01'], 'matched')
        self.assertTrue(evidence.import_manifest(reloaded, self.path, False, command_artifact='ART-COMMANDS')['existing'])
        model = reloaded
        self.run['commandArtifactId'] = 'ART-COMMANDS'
        self.path.write_text(json.dumps(self.run), 'utf8')
        self.assertTrue(evidence.import_manifest(model, self.path, True)['commandDigestVerified'])
        self.assertTrue(evidence.import_manifest(reloaded, self.path, False)['existing'])
        reloaded = model_loader.load(self.root)
        self.assertEqual(reloaded.runs['EV-01'], 'demo')
        self.assertEqual(reloaded.command_checks['EV-01'], 'matched')
        with self.assertRaisesRegex(ValueError, 'differs from manifest'):
            evidence.import_manifest(model, self.path, True, command_artifact='ART-LOG')
        self.run['inputs']['commandDigest'] = '0' * 64
        self.path.write_text(json.dumps(self.run), 'utf8')
        with self.assertRaisesRegex(ValueError, 'Command digest mismatch'):
            evidence.import_manifest(model, self.path, True, command_artifact='ART-COMMANDS')
        state, errors = evidence.validate_run(model, self.run, evidence.input_digests(model))
        self.assertEqual(state, 'blocked')
        self.assertTrue(any(rule == 'EV-003' for rule, _ in errors))
        checks = {}
        evidence.validate_run(model, self.run, evidence.input_digests(model), checks)
        self.assertEqual(checks['EV-01'], 'invalid')
        del self.run['commandArtifactId']
        self.path.write_text(json.dumps(self.run), 'utf8')
        with self.assertRaisesRegex(ValueError, 'Invalid command artifact'):
            evidence.import_manifest(model, self.path, True, command_artifact='ART-MISSING')
        with self.assertRaisesRegex(ValueError, 'Invalid command list'):
            evidence.import_manifest(model, self.path, True, command_artifact='ART-LOG')

    def test_checkpoint_states(self):
        self.run["provenance"] = "imported"
        self.m.by_kind["EvidenceRun"].append(self.run)

        def state():
            evidence.evaluate(self.m)
            return self.m.execution["REQ-FIFO-003-A"]

        self.assertEqual(state(), "fail")
        self.result["status"] = "pass"
        self.assertEqual(state(), "incomplete")
        self.run["inputs"]["rtlDigest"] = "1"*64
        self.assertEqual(state(), "stale")
        self.run["results"] = []
        self.assertEqual(state(), "not_run")
        self.run["results"] = [self.result, self.result]
        self.assertNotEqual(state(), "pass")
        self.assertEqual(self.m.runs["EV-01"], "blocked")

    def test_unregistered_acceptance_prevents_requirement_pass(self):
        self.run["provenance"] = "imported"
        self.run["results"] = [dict(self.result, patternId=pid, checkpointId="CP-01", status="pass")
                               for pid in ("VP-FIFO-003-01", "VP-FIFO-003-02", "VP-FIFO-003-03")]
        self.m.by_kind["EvidenceRun"] = [self.run]
        evidence.evaluate(self.m)
        self.assertEqual(self.m.execution["REQ-FIFO-003-A"], "pass")
        self.m.records["REQ-FIFO-003-A"]["acceptance"].append(
            dict(self.m.records["REQ-FIFO-003-A"]["acceptance"][0], id="AC-MISSING"))
        self.run["inputs"].update(evidence.input_digests(self.m))
        evidence.evaluate(self.m)
        self.assertEqual(self.m.execution["REQ-FIFO-003-A"], "incomplete")

    def test_mixed_runs_keep_checkpoint_freshness_and_outcomes_separate(self):
        def run(name, provenance, results, stale=False):
            inputs = dict(self.run["inputs"])
            if stale:
                inputs["rtlDigest"] = "f" * 64
            return dict(self.run, id=name, runId=name, provenance=provenance, inputs=inputs,
                results=[dict(self.result, checkpointId=cp, status=status) for cp, status in results])

        self.m.by_kind["EvidenceRun"] = [
            run("RUN-CURRENT", "imported", [("CP-01", "pass"), ("CP-02", "fail"), ("CP-03", "not_run")]),
            run("RUN-OLD", "imported", [("CP-03", "pass")], stale=True),
            run("RUN-DEMO", "synthetic", [("CP-03", "pass")]),
        ]
        evidence.evaluate(self.m)
        self.assertEqual(self.m.runs["RUN-CURRENT"], "current", self.m.diagnostics[-5:])
        index = CheckpointEvidence(self.m)
        self.assertEqual([index.page("VP-FIFO-003-01", cp)["state"] for cp in ("CP-01", "CP-02", "CP-03")],
                         ["pass", "fail", "not_run"])
        self.assertEqual(self.m.execution["REQ-FIFO-003-B"], "fail")
        self.m.by_kind["EvidenceRun"][0]["results"][1]["status"] = "pass"
        evidence.evaluate(self.m)
        self.assertNotEqual(self.m.execution["REQ-FIFO-003-B"], "pass")
        self.assertEqual(CheckpointEvidence(self.m).page("VP-FIFO-003-01", "CP-03")["currentCount"], 1)

    def test_successful_run_without_pattern_verdict_stays_not_run(self):
        """AT-030: a current, successfully imported run says nothing about patterns it has no result for."""
        def execution(results):
            self.m.by_kind["EvidenceRun"] = [dict(self.run, provenance="imported", results=results)]
            evidence.evaluate(self.m)
            self.assertEqual(self.m.runs["EV-01"], "current", self.m.diagnostics[-5:])
            return CheckpointEvidence(self.m)

        index = execution([])
        for cp in ("CP-01", "CP-02", "CP-03"):
            self.assertEqual(index.page("VP-FIFO-003-01", cp)["state"], "not_run")
        self.assertNotEqual(self.m.execution["REQ-FIFO-003-A"], "pass")
        index = execution([dict(self.result, status="pass")])
        self.assertEqual(index.page("VP-FIFO-003-01", "CP-01")["state"], "pass")
        for cp in ("CP-02", "CP-03"):
            self.assertEqual(index.page("VP-FIFO-003-01", cp)["state"], "not_run")
        self.assertNotEqual(self.m.execution["REQ-FIFO-003-A"], "pass")

    def test_invalid(self):
        for change in (dict(results=[dict(self.result, artifactId=None)]),
                       dict(results=[self.result, self.result]), dict(endedAt="invalid"),
                       dict(endedAt="2025-12-31T23:59:59Z"), dict(artifacts=["ART-MISSING"])):
            self.path.write_text(json.dumps(dict(self.run, **change)), "utf8")
            with self.assertRaises(ValueError):
                evidence.import_manifest(self.m, self.path, False)

    def test_evidence_span_on_very_long_unicode_log_line(self):
        content = ("あ" * 400000 + "😀Z\n").encode("utf8")
        (self.root / "verif/result.log").write_bytes(content)
        artifact_path = self.root / ".sael/artifacts/ART-LOG.json"
        artifact = json.loads(artifact_path.read_text("utf8"))
        artifact["contentHash"] = hashlib.sha256(content).hexdigest()
        artifact_path.write_text(json.dumps(artifact), "utf8")
        model = model_loader.load(self.root)
        run = dict(self.run, provenance="imported", results=[dict(self.result,
            span=dict(startLine=1, startColumn=400001, endLine=1, endColumn=400003))])
        state, errors = evidence.validate_run(model, run, evidence.input_digests(model))
        self.assertEqual((state, errors), ("current", []))
        run["results"][0]["span"]["endColumn"] = 400004
        state, errors = evidence.validate_run(model, run, evidence.input_digests(model))
        self.assertEqual(state, "blocked")
        self.assertTrue(any("Invalid evidence span" in message for _, message in errors))

    def test_functional_measurements_are_separate_and_current(self):
        content = b"bins covered=3 total=4\n"
        (self.root / "verif/coverage.txt").write_bytes(content)
        artifact = dict(schemaVersion=1, kind="Artifact", id="ART-COV", title="Coverage", revision=1,
                        lifecycle="draft", owner="fixture", artifactKind="coverage",
                        path="verif/coverage.txt", contentHash=hashlib.sha256(content).hexdigest(),
                        profiles=["default"])
        (self.root / ".sael/artifacts/ART-COV.json").write_text(json.dumps(artifact), "utf8")
        model = model_loader.load(self.root)
        run = dict(self.run, provenance="imported", artifacts=["ART-LOG", "ART-COV"],
                   inputs=dict(evidence.input_digests(model), commandDigest="0"*64),
                   coverageMeasurements=[dict(id="COV-01", requirementId="REQ-FIFO-003-A",
                       artifactId="ART-COV", contentHash=artifact["contentHash"],
                       metric="fifo_cg", covered=3, total=4)])
        model_loader.validate(run)
        model.by_kind["EvidenceRun"].append(run)
        evidence.evaluate(model)
        measured = list(coverage_report.measurements(model))
        self.assertEqual(measured[0]["percent"], 75)
        self.assertEqual(model.execution["REQ-FIFO-003-A"], "fail")
        run["coverageMeasurements"][0]["contentHash"] = "f" * 64
        evidence.evaluate(model)
        self.assertEqual(model.runs[run["id"]], "blocked")
        run["coverageMeasurements"][0]["contentHash"] = artifact["contentHash"]
        run["coverageMeasurements"][0]["covered"] = 5
        evidence.evaluate(model)
        self.assertEqual(model.runs[run["id"]], "blocked")
        self.assertEqual(list(coverage_report.measurements(model)), [])
        run["coverageMeasurements"][0].update(covered=0, total=0)
        evidence.evaluate(model)
        self.assertIsNone(list(coverage_report.measurements(model))[0]["percent"])
        run["provenance"] = "synthetic"
        evidence.evaluate(model)
        self.assertEqual(list(coverage_report.measurements(model)), [])
        run["provenance"] = "imported"
        run["lifecycle"] = "deprecated"
        evidence.evaluate(model)
        self.assertEqual(model.runs[run["id"]], "deprecated")
        self.assertNotEqual(model.execution.get("REQ-FIFO-003-A"), "fail")
        self.assertEqual(list(coverage_report.measurements(model)), [])


if __name__ == "__main__":
    unittest.main()
