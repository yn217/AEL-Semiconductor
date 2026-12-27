"""#61 / PRD-010 (AT-014..016/030): an evidence run records revision (input digests), configuration (profile), start/end time, tool
and origin (provenance + the cited log artifact), and a run outside the current conditions is never treated as current. Real import
path and real model load on a copy of the sync_fifo fixture; nothing outside a temporary directory is written."""
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from threading import Thread
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import evidence
import model_loader
import serve
from checkpoint_evidence import CheckpointEvidence

REQUIRED = ("runId", "profileId", "tool", "seed", "startedAt", "endedAt", "provenance", "artifacts", "results", "inputs")


class RecordedFields(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.root = shutil.copytree(ROOT / "examples" / "sync_fifo", self.tmp / "project", ignore=shutil.ignore_patterns(".sael-cache"))
        self.log = b"CP-01: test fixture only\n"
        (self.root / "verif" / "result.log").write_bytes(self.log)
        artifact = dict(schemaVersion=1, kind="Artifact", id="ART-LOG", title="Fixture log", revision=1, lifecycle="draft", owner="fixture",
                        artifactKind="log", path="verif/result.log", contentHash=hashlib.sha256(self.log).hexdigest(), profiles=["default"])
        (self.root / ".sael" / "artifacts" / "ART-LOG.json").write_text(json.dumps(artifact), "utf8")
        self.model = model_loader.load(self.root)
        self.result = dict(patternId="VP-FIFO-003-01", checkpointId="CP-01", artifactId="ART-LOG", reason="fixture", status="pass")
        self.run = dict(kind="EvidenceRun", schemaVersion=1, id="EV-01", revision=1, runId="run-001", title="Fixture", owner="fixture",
                        lifecycle="draft", profileId="default", tool=dict(name="fixture-sim", version="9.9"), seed=7,
                        startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:01:00Z", provenance="imported", artifacts=["ART-LOG"],
                        results=[self.result], inputs=dict(evidence.input_digests(self.model), commandDigest="0" * 64))
        self.manifest = self.tmp / "manifest.json"

    def write_manifest(self, run):
        self.manifest.write_text(json.dumps(run), "utf8")

    def imported(self, run=None):
        self.write_manifest(run or self.run)
        evidence.import_manifest(self.model, self.manifest, False)
        return model_loader.load(self.root)

    def test_revision_configuration_time_tool_and_origin_are_all_recorded_and_the_run_is_current(self):
        loaded = self.imported()
        self.assertEqual(loaded.runs["EV-01"], "current")
        stored = loaded.records["EV-01"]
        self.assertEqual((stored["tool"]["name"], stored["tool"]["version"]), ("fixture-sim", "9.9"))
        self.assertEqual((stored["startedAt"], stored["endedAt"]), ("2026-01-01T00:00:00Z", "2026-01-01T00:01:00Z"))
        self.assertEqual((stored["profileId"], stored["provenance"], stored["seed"]), ("default", "imported", 7))
        current = evidence.input_digests(loaded)
        for key in ("specDigest", "rtlDigest", "testDigest", "traceDigest", "profileDigest"):    # revision and configuration
            self.assertEqual(stored["inputs"][key], current[key], key)
        self.assertEqual(loaded.records["ART-LOG"]["contentHash"], hashlib.sha256(self.log).hexdigest())   # the original log
        page = CheckpointEvidence(loaded).page("VP-FIFO-003-01", "CP-01")
        self.assertEqual((page["state"], page["currentCount"]), ("pass", 1))

    def test_a_run_missing_any_recorded_field_is_refused_and_writes_nothing(self):
        for field in REQUIRED:
            with self.subTest(missing=field):
                run = dict(self.run)
                del run[field]
                self.write_manifest(run)
                with self.assertRaises(ValueError):
                    evidence.import_manifest(self.model, self.manifest, False)
                self.assertFalse((self.root / ".sael" / "evidence").exists())
        for change in (dict(provenance="unknown"), dict(provenance=""), dict(profileId="other")):
            with self.subTest(change=change):
                self.write_manifest(dict(self.run, **change))
                with self.assertRaises(ValueError):
                    evidence.import_manifest(self.model, self.manifest, False)
                self.assertFalse((self.root / ".sael" / "evidence").exists())

    def test_two_records_with_the_same_run_id_are_ambiguous_and_neither_is_current(self):
        loaded = self.imported()
        self.assertEqual(loaded.runs["EV-01"], "current")
        twin = dict(self.run, id="EV-TWIN", revision=2, seed=8)                                     # same runId, another revision
        (self.root / ".sael" / "evidence" / "EV-TWIN.json").write_text(json.dumps(twin), "utf8")
        loaded = model_loader.load(self.root)
        self.assertEqual((loaded.runs["EV-01"], loaded.runs["EV-TWIN"]), ("blocked", "blocked"))
        self.assertTrue(any(d["ruleId"] == "EV-003" and d["message"] == "Duplicate run ID" for d in loaded.diagnostics))
        self.assertEqual(CheckpointEvidence(loaded).page("VP-FIFO-003-01", "CP-01")["currentCount"], 0)

    def test_a_run_for_a_profile_the_project_does_not_define_is_never_current_and_blocks_the_rest(self):
        loaded = self.imported()
        self.assertEqual(loaded.runs["EV-01"], "current")
        other = dict(self.run, id="EV-OTHER", runId="run-other", profileId="other")                 # placed directly in the sidecar
        (self.root / ".sael" / "evidence" / "EV-OTHER.json").write_text(json.dumps(other), "utf8")
        loaded = model_loader.load(self.root)
        self.assertNotEqual(loaded.runs["EV-OTHER"], "current")
        self.assertTrue(any(d["entityId"] == "EV-OTHER" and d["ruleId"] == "EV-001" and d["message"] == "Unknown profile" for d in loaded.diagnostics))
        self.assertTrue(any(d["entityId"] == "EV-01" and d["ruleId"] == "EV-002" and d["message"] == "Invalid project inputs" for d in loaded.diagnostics))
        self.assertNotEqual(loaded.runs["EV-01"], "current")                                        # unknown conditions: nothing is promoted

    def test_a_run_for_another_defined_profile_is_kept_apart_and_is_not_current(self):
        config = self.root / "sael.project.yaml"
        project = json.loads(config.read_text(encoding="utf-8"))
        project["profiles"].append(dict(project["profiles"][0], id="wide", parameterOverrides={"WIDTH": "64", "DEPTH": "8"}))
        config.write_text(json.dumps(project), "utf8")
        self.model = model_loader.load(self.root)
        self.run["inputs"] = dict(evidence.input_digests(self.model), commandDigest="0" * 64)
        self.imported()
        other = dict(self.run, id="EV-WIDE", runId="run-wide", profileId="wide")
        (self.root / ".sael" / "evidence" / "EV-WIDE.json").write_text(json.dumps(other), "utf8")
        loaded = model_loader.load(self.root)
        self.assertEqual((loaded.runs["EV-01"], loaded.runs["EV-WIDE"]), ("current", "other_profile"))
        self.assertEqual(CheckpointEvidence(loaded).page("VP-FIFO-003-01", "CP-01")["currentCount"], 1)

    def test_mixed_evidence_is_visible_through_snapshot_http(self):
        config = self.root / "sael.project.yaml"
        project = json.loads(config.read_text(encoding="utf8"))
        project["profiles"].append(dict(project["profiles"][0], id="wide",
                                        parameterOverrides={"WIDTH": "64", "DEPTH": "8"}))
        config.write_text(json.dumps(project), "utf8")
        self.model = model_loader.load(self.root)
        self.run["inputs"] = dict(evidence.input_digests(self.model), commandDigest="0" * 64)
        self.run["results"] = [dict(self.result, checkpointId=cp, status=status)
                               for cp, status in (("CP-01", "pass"), ("CP-02", "fail"), ("CP-03", "not_run"))]
        self.imported()
        folder = self.root / ".sael" / "evidence"
        old = dict(self.run, id="EV-OLD", runId="run-old", inputs=dict(self.run["inputs"], rtlDigest="f" * 64),
                   results=[dict(self.result, checkpointId="CP-03")])
        demo = dict(self.run, id="EV-DEMO", runId="run-demo", provenance="synthetic",
                    results=[dict(self.result, checkpointId="CP-03")])
        other = dict(self.run, id="EV-WIDE", runId="run-wide", profileId="wide", results=[self.result])
        for run in (old, demo, other):
            (folder / (run["id"] + ".json")).write_text(json.dumps(run), "utf8")
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = self.root
            server.state = state = serve.State(server)
            with patch.object(serve, "EAGER_LIMIT", 0):
                model = state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}/api/browse/{model.snapshot_id}"

            def get(path):
                with urlopen(Request(base + path, headers={"X-SAEL-Session": state.token}), timeout=15) as response:
                    return json.load(response)

            try:
                def checkpoint(cp):
                    return get("/checkpoint-evidence/VP-FIFO-003-01?" + urlencode({"checkpoint": cp}))
                first, second, third = [checkpoint(cp) for cp in ("CP-01", "CP-02", "CP-03")]
                self.assertEqual([p["state"] for p in (first, second, third)], ["pass", "fail", "not_run"])
                self.assertEqual(first["currentCount"], 1)
                self.assertEqual({r["freshness"] for r in first["items"]}, {"current", "other_profile"})
                self.assertEqual({r["freshness"] for r in third["items"]}, {"current", "stale", "demo"})
                self.assertNotEqual(model.execution.get("REQ-FIFO-003-B"), "pass")
                matrix = get("/matrix?" + urlencode({"term": "REQ-FIFO-003-A", "size": 100}))
                entries = [run for row in matrix["items"] for cp in row["executionEvidence"]
                           if cp["patternId"] == "VP-FIFO-003-01" and cp["checkpointId"] == "CP-01"
                           for run in cp["runs"]]
                self.assertTrue(any(r["profileId"] == "wide" and r["freshness"] == "other_profile" for r in entries))
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def test_a_result_artifact_for_another_profile_cannot_prove_a_current_pass(self):
        config = self.root / "sael.project.yaml"
        project = json.loads(config.read_text(encoding="utf-8"))
        project["profiles"].append(dict(project["profiles"][0], id="wide"))
        config.write_text(json.dumps(project), "utf8")
        artifact_path = self.root / ".sael" / "artifacts" / "ART-LOG.json"
        artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
        artifact["profiles"] = ["wide"]
        artifact_path.write_text(json.dumps(artifact), "utf8")
        self.model = model_loader.load(self.root)
        self.run["inputs"] = dict(evidence.input_digests(self.model), commandDigest="0" * 64)
        self.write_manifest(self.run)
        with self.assertRaisesRegex(ValueError, "EV-002: Result artifact outside run profile"):
            evidence.import_manifest(self.model, self.manifest, False)
        self.assertFalse((self.root / ".sael" / "evidence").exists())

        # A manifest already stored on disk must be classified the same way.
        folder = self.root / ".sael" / "evidence"
        folder.mkdir()
        (folder / "run.json").write_text(json.dumps(self.run), "utf8")
        loaded = model_loader.load(self.root)
        self.assertEqual(loaded.runs["EV-01"], "blocked")
        self.assertEqual(CheckpointEvidence(loaded).page("VP-FIFO-003-01", "CP-01")["currentCount"], 0)
        self.assertNotEqual(loaded.execution["REQ-FIFO-003-A"], "pass")

    def test_changing_the_original_log_or_a_bad_time_order_or_deprecation_removes_current_status(self):
        self.assertEqual(self.imported().runs["EV-01"], "current")
        log = self.root / "verif" / "result.log"
        log.write_bytes(self.log + b"tampered")
        tampered = model_loader.load(self.root)
        self.assertNotEqual(tampered.runs["EV-01"], "current")
        self.assertEqual(CheckpointEvidence(tampered).page("VP-FIFO-003-01", "CP-01")["currentCount"], 0)
        log.write_bytes(self.log)
        stored, = list((self.root / ".sael" / "evidence").glob("*.json"))
        record = json.loads(stored.read_text(encoding="utf-8"))
        stored.write_text(json.dumps(dict(record, endedAt="2025-12-31T23:59:59Z")), "utf8")
        reversed_time = model_loader.load(self.root)
        self.assertEqual(reversed_time.runs["EV-01"], "blocked")
        self.assertTrue(any(d["ruleId"] == "EV-003" and d["message"] == "Run ends before start" for d in reversed_time.diagnostics))
        stored.write_text(json.dumps(dict(record, lifecycle="deprecated")), "utf8")
        self.assertEqual(model_loader.load(self.root).runs["EV-01"], "deprecated")

    def test_another_version_of_an_imported_record_id_is_refused_and_a_stored_duplicate_is_never_current(self):
        self.assertEqual(self.imported().runs["EV-01"], "current")
        stored, = list((self.root / ".sael" / "evidence").glob("*.json"))
        before = stored.read_bytes()
        model = model_loader.load(self.root)
        for label, change, pattern in (("same runId, new revision", dict(revision=2, seed=8), "EV-003: manifest conflicts"),
                                       ("same id, new runId", dict(revision=2, runId="run-002"), "ID-001: duplicate record ID")):
            with self.subTest(label):
                self.write_manifest(dict(self.run, **change))
                with self.assertRaisesRegex(ValueError, pattern):
                    evidence.import_manifest(model, self.manifest, False)
                self.assertEqual([p.read_bytes() for p in stored.parent.glob("*.json")], [before])
        # Same ID placed directly on disk under another file name: the ID is ambiguous.
        (stored.parent / "copy.json").write_text(json.dumps(dict(self.run, revision=2, runId="run-002")), "utf8")
        loaded = model_loader.load(self.root)
        self.assertTrue(any(d["ruleId"] == "ID-001" for d in loaded.diagnostics))
        self.assertEqual(CheckpointEvidence(loaded).page("VP-FIFO-003-01", "CP-01")["currentCount"], 0)

    def test_editing_the_rtl_after_the_run_makes_it_stale_not_current(self):
        loaded = self.imported()
        self.assertEqual(loaded.runs["EV-01"], "current")
        rtl = self.root / "rtl" / "sync_fifo.sv"
        rtl.write_text(rtl.read_text(encoding="utf-8") + "\n// changed after the run\n", encoding="utf-8")
        later = model_loader.load(self.root)
        self.assertEqual(later.runs["EV-01"], "stale")
        self.assertEqual(CheckpointEvidence(later).page("VP-FIFO-003-01", "CP-01")["state"], "stale")


if __name__ == "__main__":
    unittest.main()
