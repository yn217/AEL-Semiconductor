"""#61 / PRD-010 (AT-014..016/030): an evidence run records revision (input digests), configuration (profile), start/end time, tool
and origin (provenance + the cited log artifact), and a run outside the current conditions is never treated as current. Real import
path and real model load on a copy of the sync_fifo fixture; nothing outside a temporary directory is written."""
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import evidence
import model_loader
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
        self.assertNotEqual(loaded.execution.get("REQ-FIFO-003-A"), "pass")
        self.assertEqual(CheckpointEvidence(loaded).page("VP-FIFO-003-01", "CP-01")["currentCount"], 0)

    def test_a_run_for_a_profile_the_project_does_not_define_is_never_current_and_blocks_the_rest(self):
        loaded = self.imported()
        self.assertEqual(loaded.runs["EV-01"], "current")
        other = dict(self.run, id="EV-OTHER", runId="run-other", profileId="other")                 # placed directly in the sidecar
        (self.root / ".sael" / "evidence" / "EV-OTHER.json").write_text(json.dumps(other), "utf8")
        loaded = model_loader.load(self.root)
        self.assertNotEqual(loaded.runs["EV-OTHER"], "current")
        self.assertTrue(any(d["entityId"] == "EV-OTHER" and d["message"] == "Unknown profile" for d in loaded.diagnostics))
        self.assertNotEqual(loaded.runs["EV-01"], "current")                                        # unknown conditions: nothing is promoted
        self.assertNotEqual(loaded.execution.get("REQ-FIFO-003-A"), "pass")

    def test_editing_the_rtl_after_the_run_makes_it_stale_not_current(self):
        loaded = self.imported()
        self.assertEqual(loaded.runs["EV-01"], "current")
        rtl = self.root / "rtl" / "sync_fifo.sv"
        rtl.write_text(rtl.read_text(encoding="utf-8") + "\n// changed after the run\n", encoding="utf-8")
        later = model_loader.load(self.root)
        self.assertEqual(later.runs["EV-01"], "stale")
        self.assertEqual(CheckpointEvidence(later).page("VP-FIFO-003-01", "CP-01")["state"], "stale")
        self.assertNotEqual(later.execution.get("REQ-FIFO-003-A"), "pass")


if __name__ == "__main__":
    unittest.main()
